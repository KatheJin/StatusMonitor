"""Bounded real-clock experiment controller inside the disposable Compose project."""
from datetime import datetime, timedelta, timezone
import hashlib
import json
import os
from pathlib import Path
from threading import Event, Thread
import time

from demo.incidents.fixture import MODES, local_experiment

MINUTE = 60
TRAIN = [("healthy", 36)]
# Two slow-200 episodes and three other mechanisms per fold, separated by a full lookback.
VALIDATION = [("healthy", 18), ("slow", 8), ("healthy", 16), ("spike", 1),
              ("healthy", 16), ("intermittent", 6), ("healthy", 16), ("slow", 8),
              ("healthy", 16), ("timeout", 3), ("healthy", 17)]
TEST = [("healthy", 18), ("intermittent", 6), ("healthy", 16), ("slow", 8),
        ("healthy", 16), ("timeout", 3), ("healthy", 16), ("spike", 1),
        ("healthy", 16), ("slow", 8), ("healthy", 17)]


def utc():
    return datetime.now(timezone.utc)


def protocol_elapsed(start, now, monotonic_elapsed):
    """UTC controls labelled boundaries. Monotonic time independently bounds clock jumps."""
    elapsed = (now - start).total_seconds()
    if abs(elapsed - monotonic_elapsed) > 8:
        raise RuntimeError("Clock discontinuity.")
    return elapsed


def write_json(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, allow_nan=False), encoding="utf-8")
    tmp.replace(path)


def frozen_plan(dataset_id, start, source_commit):
    phases = []
    boundaries = {}
    offset = 0
    for fold, schedule in (("train", TRAIN), ("validation", VALIDATION), ("test", TEST)):
        boundaries["start" if fold == "train" else fold] = (start + timedelta(minutes=offset)).isoformat()
        for mode, minutes in schedule:
            phases.append(dict(fold=fold, mode=mode, offset_minutes=offset, duration_minutes=minutes))
            offset += minutes
    boundaries["end"] = (start + timedelta(minutes=offset)).isoformat()
    return dict(protocol="controlled-observed-v1", dataset_id=dataset_id, source_commit=source_commit,
                feature_version="http-checks-v1", time_basis="observed_utc", split=boundaries,
                phases=phases, duration_minutes=offset, cadence_seconds=60,
                validation_false_alert_budget=1, threshold_grids={
                    "fixed_calibrated": [0.5, 1, 2, 3, 5, 10, 20],
                    "median_mad": [0.5, 1, 2, 3, 5, 10, 20, 50, 100],
                    "isolation_forest": [0.35, 0.4, 0.45, 0.5, 0.55, 0.60, 0.65, 0.70, 0.8, 0.9, 1.0]},
                forest=dict(seed=314159, n_estimators=64, max_samples=128,
                            preprocessing="healthy train medians, two latency missing indicators",
                            all_down_score=1.0),
                fixed_reference_threshold=1.0, fixture_parameters=MODES,
                gates=dict(min_healthy_training=18, min_healthy_scored_per_holdout=40,
                           min_coverage=0.90, min_scheduled_fraction=0.95,
                           max_gap_seconds=125, max_transition_lag_seconds=8,
                           slow_events_per_holdout=2, other_events_per_mechanism=1),
                event_definition="active fixture phase; separately report actual spike impulse",
                score_time="first observed committed result", primary_mechanism="slow")


def capture(directory):
    import psycopg
    from psycopg.rows import dict_row
    from app.database import SessionLocal
    from app.models import Monitor
    from app.worker import INTERVAL_SECONDS, run_worker

    if directory != Path("/evidence") or os.environ["POSTGRES_HOST"] != "db" or INTERVAL_SECONDS != 60:
        raise RuntimeError("Unexpected capture configuration.")
    conn = psycopg.connect(host="db", dbname="ml_rehearsal", user="ml_rehearsal",
                           password=os.environ["POSTGRES_PASSWORD"], autocommit=True,
                           row_factory=dict_row, connect_timeout=5,
                           options="-c statement_timeout=5000 -c timezone=UTC")
    with conn, local_experiment(directory / "stimuli.jsonl") as (experiment, url):
        cluster = conn.execute("SELECT system_identifier::text AS id FROM pg_control_system()").fetchone()["id"]
        if (cluster != os.environ["EXPERIMENT_CLUSTER"]
                or conn.execute("SELECT version_num FROM alembic_version").fetchall() != [{"version_num":"a02_incidents"}]
                or conn.execute("SELECT 1 FROM monitors LIMIT 1").fetchone()):
            raise RuntimeError("Expected empty verified experiment database.")
        with SessionLocal.begin() as session:
            target = Monitor(name="owned loopback fixture", url=url)
            session.add(target)
            session.flush()
            target_id = target.id
        start = utc() + timedelta(seconds=5)
        plan = frozen_plan(os.environ["EXPERIMENT_PROJECT"], start, os.environ["SOURCE_COMMIT"])
        plan.update(monitor_id=target_id, config_revision=1)
        path = directory / "plan.json"
        if path.exists():
            raise RuntimeError("A run already exists.")
        write_json(path, plan)
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
        status_path = directory / "status.json"
        stop = Event()
        worker = Thread(target=run_worker, args=(stop,), daemon=True)
        last_id = 0
        index = -1
        phases = plan["phases"]
        with (directory / "observations.jsonl").open("x", encoding="utf-8") as out:
            def harvest():
                nonlocal last_id
                rows = conn.execute("""SELECT id,monitor_id,config_revision,source,is_up,status_code,
                    response_time_ms,error AS error_category,checked_at,check_url FROM check_results
                    WHERE id>%s ORDER BY id""", (last_id,)).fetchall()
                visible = utc()
                for row in rows:
                    if (row.pop("check_url") != url or row["monitor_id"] != target_id
                            or row["config_revision"] != 1 or row["source"] != "automatic"):
                        raise RuntimeError("Unexpected experiment writer or target.")
                    last_id = row["id"]
                    row["checked_at"] = row["checked_at"].isoformat()
                    row.update(dataset_id=plan["dataset_id"], observed_utc=visible.isoformat())
                    out.write(json.dumps(row) + "\n")
                out.flush()

            time.sleep(max(0, (start-utc()).total_seconds()))
            begin = time.monotonic()
            try:
                while True:
                    elapsed = protocol_elapsed(start, utc(), time.monotonic()-begin)
                    if elapsed >= plan["duration_minutes"]*MINUTE:
                        break
                    if index+1 < len(phases) and elapsed >= phases[index+1]["offset_minutes"]*MINUTE:
                        index += 1
                        if elapsed - phases[index]["offset_minutes"]*MINUTE > 8:
                            raise RuntimeError("Missed planned transition.")
                        experiment.switch(phases[index]["mode"])
                    # Keep the poll a few seconds inside each stimulus interval.
                    if worker.ident is None and elapsed >= 3:
                        worker.start()
                    if worker.ident is not None and not worker.is_alive():
                        raise RuntimeError("Worker exited early.")
                    harvest()
                    if int(elapsed) % 10 == 0:
                        write_json(status_path, dict(state="running", utc=utc().isoformat(), phase=index,
                                                    checks=last_id, plan_sha256=digest))
                    time.sleep(0.5)
            finally:
                stop.set()
                if worker.ident is not None:
                    worker.join(timeout=12)
                if worker.is_alive():
                    raise RuntimeError("Worker did not stop.")
                harvest()
        # local_experiment closes the independent ledger before publication of completion.
    files = {p.name: hashlib.sha256(p.read_bytes()).hexdigest() for p in
             [path, directory/"stimuli.jsonl", directory/"observations.jsonl"]}
    write_json(status_path, dict(state="completed", utc=utc().isoformat(), checks=last_id, sha256=files))


if __name__ == "__main__":
    directory = Path("/evidence")
    try:
        capture(directory)
    except Exception as exc:
        write_json(directory/"status.json", dict(state="interrupted", utc=utc().isoformat(),
                                                error_type=type(exc).__name__))
        raise
