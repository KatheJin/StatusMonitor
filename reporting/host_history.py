"""Private, bounded history for the existing monitor-evidence-v1 observations."""
from contextlib import closing
from dataclasses import asdict
from datetime import timedelta
import json
import os
from pathlib import Path
import sqlite3
from time import monotonic

from reporting.evidence import utc
from reporting.signals import MAX_RECORDS, VERSION, decode, moment

APP_ID = 0x534D4841
DEFAULT_ROWS = 750_000
DEFAULT_DAYS = 7
ROOT = Path(__file__).resolve().parents[1]


def default_path():
    configured = os.environ.get("STATUSMONITOR_HOST_HISTORY")
    if configured:
        return Path(configured)
    local = os.environ.get("LOCALAPPDATA")
    return Path(local) / "StatusMonitor" / "telemetry" / "history.db" if local else None


def stamp(at):
    return utc(at).isoformat(timespec="microseconds")


def check(db):
    if (db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or
            db.execute("PRAGMA user_version").fetchone()[0] != 1):
        raise ValueError("Unsupported host archive.")


def open_writer(path):
    path = Path(path).resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Use a private directory outside the checkout.")
    path.parent.mkdir(parents=True, exist_ok=True)
    db = sqlite3.connect(path, timeout=3)
    try:
        with db:
            db.execute("BEGIN IMMEDIATE")
            if (db.execute("PRAGMA application_id").fetchone()[0] == 0 and
                    db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone() is None):
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("PRAGMA user_version=1")
                db.execute("CREATE TABLE signals(seq INTEGER PRIMARY KEY,id TEXT NOT NULL UNIQUE,"
                           "event TEXT NOT NULL, observed TEXT NOT NULL, metric TEXT NOT NULL,"
                           "cadence INTEGER NOT NULL, payload TEXT NOT NULL)")
                db.execute("CREATE INDEX event_time ON signals(event)")
                db.execute("CREATE INDEX metric_time ON signals(metric,event)")
            check(db)
        # Short transactions and a bounded reader; pages freed by retention are reused.
        db.execute("PRAGMA journal_mode=WAL")
        return db
    except BaseException:
        db.close()
        raise


def append(db, records, observed, cadence, days=DEFAULT_DAYS, max_rows=DEFAULT_ROWS):
    if not 1 <= days <= 90 or not 32 <= max_rows <= 2_000_000 or not 1 <= cadence <= 30:
        raise ValueError("Invalid archive bounds.")
    rows = [asdict(r) for r in records]
    items = decode({"version": VERSION, "records": rows})
    if any(r.source not in {"windows", "power_log"} for r in items):
        raise ValueError("Unsupported host source.")
    with db:
        db.executemany("INSERT INTO signals(id,event,observed,metric,cadence,payload) "
                       "VALUES(?,?,?,?,?,?) ON CONFLICT(id) DO NOTHING",
                       [(r.id, stamp(moment(r.event_at)), stamp(moment(r.observed_at)), r.metric,
                         cadence, json.dumps(raw, separators=(",", ":"))) for r, raw in zip(items, rows)])
        db.execute("DELETE FROM signals WHERE event < ?", (stamp(observed-timedelta(days=days)),))
        db.execute("DELETE FROM signals WHERE seq <= (SELECT max(seq)-? FROM signals)", (max_rows,))


def read_history(path, evidence, *, deadline=None):
    """Use a single reader snapshot. Large reports select only bounded event neighborhoods."""
    scope = evidence["scope"]
    start, end, asof = (moment(scope[k]) for k in ("start", "end", "snapshot_at"))
    bounds = stamp(start), stamp(end), stamp(asof)
    path = Path(path).resolve()
    if not path.exists():
        return [], {"status": "archive_absent"}
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True, timeout=2)) as db:
        if deadline is not None:
            db.set_progress_handler(lambda: int(monotonic() >= deadline), 4000)
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        check(db)
        where = "event>=? AND event<? AND observed<=?"
        coverage = db.execute(
            "WITH clocks AS (SELECT event,cadence,lag(event) OVER (ORDER BY event) AS prev FROM signals "
            "WHERE metric='cpu' AND " + where + ") SELECT count(*), min(event),max(event), "
            "coalesce(sum((julianday(event)-julianday(prev))*86400 > 2*cadence+4.001),0), "
            "CASE WHEN min(cadence)=max(cadence) THEN min(cadence) END FROM clocks",
            bounds).fetchone()
        rows = db.execute("SELECT payload FROM signals WHERE "+where+" ORDER BY event LIMIT ?",
                          (*bounds, MAX_RECORDS+1)).fetchall()
        status = "archive_loaded" if rows else "archive_empty_in_scope"
        if len(rows) > MAX_RECORDS:
            # Never present truncated first-N samples as a full-period resource summary.
            status = "archive_event_neighborhoods"
            selected = {}
            for anchor in evidence["anchors"]["events"]:
                at = moment(anchor["event_at"])
                if anchor["metric"] == "gap":
                    sql = ("SELECT id,payload FROM signals WHERE metric IN ('suspend','resume','unclean_boot') AND "
                           + where + " AND event>=? AND event<=? AND json_extract(payload,'$.quality')='ok'")
                    args = (*bounds, stamp(at), stamp(moment(anchor["end_at"])))
                elif anchor["metric"] == "incident":
                    continue
                else:
                    # Only the latest prior observation per series can enter this association.
                    sql = ("SELECT id,payload FROM (SELECT id,payload,row_number() OVER "
                           "(PARTITION BY metric,json_extract(payload,'$.scope') ORDER BY event DESC) AS n "
                           "FROM signals WHERE "+where+" AND event>=? AND event<=?) WHERE n=1")
                    args = (*bounds, stamp(at-timedelta(seconds=30)), stamp(at))
                for key, payload in db.execute(sql+" LIMIT ?", (*args, MAX_RECORDS+1)):
                    selected[key] = payload
                    if len(selected) > MAX_RECORDS:
                        return [], {"status": "archive_scope_too_large"}
            rows = [(p,) for p in selected.values()]
        records = decode({"version": VERSION, "records": [json.loads(r[0]) for r in rows]})
        return records, dict(status=status, samples=coverage[0], first_utc=coverage[1],
                             last_utc=coverage[2], internal_gaps=coverage[3], observations_loaded=len(records),
                             cadence_seconds=coverage[4])
