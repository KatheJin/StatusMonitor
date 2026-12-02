"""Acceptance subprocess for the verified clone. Started by scripts.ml_rehearsal."""
from collections import Counter
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
import sys
from threading import Event, Thread
import time
from unittest.mock import patch

import httpx
import psycopg

from app.config import settings
from app.database import SessionLocal
from app.main import check_monitor, create_monitor, update_monitor
from app.schemas import MonitorCreate, MonitorUpdate
from app.worker import run_cycle, run_worker
from ml import profile_db as sql
from ml.features import replay
from ml.replay import observations
from scripts.ml_rehearsal import FIXTURE_DB, IDENTITY, require


def negative_constraints(db, monitor):
    """Use real PostgreSQL constraints. All probe rows roll back together."""
    def rejected(statement, params, expected):
        try:
            with db.transaction():
                db.execute(statement, params)
        except psycopg.IntegrityError as exc:
            require(exc.sqlstate == expected, "Unexpected integrity constraint.")
        else:
            raise RuntimeError("Expected a PostgreSQL constraint violation.")

    with db.transaction(force_rollback=True):
        rejected("INSERT INTO monitors(name,url) VALUES(NULL,'fixture')", (), "23502")
        rejected("INSERT INTO check_results(monitor_id,is_up) SELECT max(id)+1,true FROM monitors", (), "23503")
        incident = """INSERT INTO incidents(monitor_id,config_revision,state,trigger_check_ids,opened_at)
                      VALUES(%s,1,%s,'[]',now()) RETURNING id"""
        pk = db.execute(incident, (monitor, "open")).fetchone()[0]
        rejected(incident, (monitor, "recovering"), "23505")
        decision = """INSERT INTO recovery_decisions(incident_id,outcome,reason,policy_snapshot,created_at)
                      VALUES(%s,'denied','fixture','{}',now())"""
        db.execute(decision, (pk,))
        rejected(decision, (pk,), "23505")
        db.execute("UPDATE incidents SET state='resolved' WHERE id=%s", (pk,))
        db.execute(incident, (monitor, "open"))


def main():
    cluster = os.environ.get("REHEARSAL_CLUSTER")
    require(cluster and settings.postgres_db == settings.postgres_user == FIXTURE_DB
            and settings.postgres_host == "127.0.0.1" and settings.postgres_port != 5432,
            "Fixture requires verified loopback clone settings.")
    with psycopg.connect(host=settings.postgres_host, port=settings.postgres_port, user=FIXTURE_DB,
                         dbname=FIXTURE_DB, password=settings.postgres_password, autocommit=True) as db:
        require(db.execute(IDENTITY).fetchone() == (cluster, FIXTURE_DB), "Wrong fixture database.")
        require(db.execute("SELECT version_num FROM alembic_version").fetchall() == [(sql.CURRENT,)],
                "Expected migrated clone.")
        # Only the clone is changed. Put its original active flags back after the scheduler stops.
        active = [r[0] for r in db.execute("UPDATE monitors SET is_active=false WHERE is_active RETURNING id")]
        try:
            result = exercise(db)
        finally:
            db.execute("UPDATE monitors SET is_active=true WHERE id=ANY(%s)", (active,))
    return result


def exercise(db):
    class Handler(BaseHTTPRequestHandler):
        requests = 0

        def do_GET(self):
            Handler.requests += 1
            if Handler.requests == 4:
                time.sleep(6)  # delay headers beyond the production checker's timeout
                return
            self.send_response(503 if Handler.requests == 3 else 200)
            self.end_headers()

        def log_message(self, *args):
            pass

    with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        base = f"http://127.0.0.1:{server.server_port}"
        allowed = {base + "/v1", base + "/v2"}
        transport = httpx.stream
        refused = []

        def fixture_only(method, url, **kwargs):
            if method != "GET" or url not in allowed:
                refused.append(True)
                raise RuntimeError("Blocked request outside rehearsal fixture.")
            return transport(method, url, trust_env=False, **kwargs)

        listener = Thread(target=server.serve_forever, daemon=True)
        listener.start()
        stop = Event()
        worker = Thread(target=run_worker, args=(stop,), daemon=True)
        try:
            with patch("app.checker.httpx.stream", fixture_only), SessionLocal() as session:
                monitor = create_monitor(MonitorCreate(name="ML rehearsal fixture", url=base+"/v1"), session).id
                require(db.execute("SELECT id FROM monitors WHERE is_active").fetchall() == [(monitor,)],
                        "Expected exactly one active fixture monitor.")
                negative_constraints(db, monitor)
                manual = check_monitor(monitor, session)
                require(manual.source == "manual" and manual.status_code == 200, "Manual evidence mismatch.")
                try:
                    worker.start()
                    deadline = time.monotonic() + 680
                    while time.monotonic() < deadline:
                        minutes = db.execute("""SELECT count(DISTINCT date_trunc('minute',checked_at))
                            FROM check_results WHERE monitor_id=%s AND source='automatic' AND config_revision=1
                            AND checked_at > now()-interval '15 min'""", (monitor,)).fetchone()[0]
                        if minutes >= 10:
                            break
                        require(not refused and worker.is_alive(), "Scheduler safety check failed.")
                        time.sleep(2)
                    else:
                        raise RuntimeError("Real worker did not cover ten UTC minutes.")
                finally:
                    stop.set()
                    worker.join(timeout=15)
                require(not worker.is_alive(), "Fixture scheduler did not stop.")
                update_monitor(monitor, MonitorUpdate(url=base+"/v2"), session)
                run_cycle(Event())
                require(not refused, "An outbound request was refused.")
                update_monitor(monitor, MonitorUpdate(is_active=False), session)
        finally:
            server.shutdown()
            listener.join(timeout=5)

    with sql.snapshot() as conn:
        # The fixed SQL reader supplies the same normalized inputs as the replay CLI.
        rows = observations(sql.stream(conn, sql.Queries(sql.CURRENT).checks()))
        checks = [r for r in rows if r.monitor_id == monitor]
    results = list(replay(sorted(checks, key=lambda c: (c.us, c.id))))
    v1 = [r for r in checks if r.source == "automatic" and r.config_revision == 1]
    failed = [r for r in v1 if r.is_up is False]
    require(len(failed) == 2 and any(r.status_code == 503 for r in failed)
            and any(r.error_category == "timeout" for r in failed), "Missing actual fault evidence.")
    covered = [r for r in results if r.values is not None]
    require(covered and all(r.config_revision == 1 and r.status == "complete" for r in covered),
            "Unexpected coverage or revision.")
    for r in covered:
        n = r.quality.checks
        require(r.values.failure_fraction == 2/n and r.values.http_5xx_fraction == 1/n
                and r.values.timeout_fraction == 1/n, "Fault feature values disagree.")
    v2 = [r for r in results if r.config_revision == 2]
    require(len(v2) == 1 and v2[0].status == "insufficient_data" and v2[0].quality.checks == 1,
            "Revision boundary leaked old evidence.")
    require(sum(r.status == "ineligible" for r in results) == 1, "Manual exclusion mismatch.")
    return dict(automatic_rev1=len(v1), automatic_rev2=len(v2), manual=1, timed_out=1, http_503=1,
                elapsed_check_seconds=(v1[-1].us-v1[0].us)/1e6, formal_windows=len(covered),
                statuses=dict(Counter(r.status for r in results)), refused_requests=len(refused))


if __name__ == "__main__":
    try:
        print(json.dumps(main()))
    except Exception as exc:
        print(f"Fixture failed ({type(exc).__name__}).", file=sys.stderr)
        sys.exit(2)
