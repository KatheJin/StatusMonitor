"""Local publication and reading of a single scoped production snapshot."""
from contextlib import closing, contextmanager
from datetime import datetime, timedelta, timezone
import json
import os
from pathlib import Path
import sqlite3
from threading import Lock
from time import monotonic, sleep
from uuid import uuid4

from dashboard.data import Snapshot
from dashboard.service import Workspace
from reporting.host_history import ROOT, check, stamp
from reporting.signals import VERSION, decode, moment

PERIOD = 120
STALE = 3 * PERIOD
WINDOW = timedelta(hours=24)
HOST_METRICS = ("cpu", "available_memory", "disk_read", "disk_write", "read_latency",
                "write_latency", "rx", "tx", "link_up", "rx_capacity", "tx_capacity")
MAX_HOST_ROWS = 32000


def directory(path):
    path = Path(path).resolve(strict=True)
    if not path.is_dir() or path.is_relative_to(ROOT):
        raise ValueError("Use a dedicated private directory outside the repository.")
    return path


def copy_host(source, target, start, end):
    """Keep the latest actual sample per UTC minute, metric and pseudonymous scope."""
    target.execute("CREATE TABLE host_samples(event TEXT, metric TEXT, scope TEXT, payload TEXT)")
    target.execute("CREATE INDEX host_time ON host_samples(event)")
    target.execute("CREATE TABLE host_config(enabled INTEGER NOT NULL)")
    target.execute("INSERT INTO host_config VALUES (?)", (int(source is not None),))
    if source is None:
        return
    placeholders = ",".join("?" for _ in HOST_METRICS)
    sql = f"""WITH ranked AS (
        SELECT event,metric,json_extract(payload,'$.scope') AS scope,payload,
            row_number() OVER (PARTITION BY substr(event,1,16), metric, json_extract(payload,'$.scope')
                               ORDER BY event DESC,seq DESC) AS n
        FROM signals WHERE event>=? AND event<? AND observed<=? AND metric IN ({placeholders}))
        SELECT event,metric,scope,payload FROM ranked WHERE n=1 LIMIT ?"""
    deadline = monotonic() + 8
    with closing(sqlite3.connect(Path(source).resolve(strict=True).as_uri()+"?mode=ro", uri=True, timeout=1)) as db:
        db.set_progress_handler(lambda: int(monotonic() > deadline), 3000)
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        check(db)
        rows = db.execute(sql, (stamp(start), stamp(end), stamp(end), *HOST_METRICS, MAX_HOST_ROWS+1))
        count = 0
        while batch := rows.fetchmany(256):
            count += len(batch)
            if count > MAX_HOST_ROWS:
                raise ValueError("Host snapshot too large.")
            decoded = decode({"version": VERSION, "records": [json.loads(row[3]) for row in batch]})
            for (event,metric,scope,_), item in zip(batch,decoded,strict=True):
                if (metric != item.metric or scope != item.scope or stamp(moment(item.event_at)) != event
                        or not start <= moment(item.event_at) < end or moment(item.observed_at) > end):
                    raise ValueError("Invalid archive time or scope.")
            target.executemany("INSERT INTO host_samples VALUES (?,?,?,?)", batch)


def read_host(snapshot, scope):
    with closing(snapshot.open()) as db:
        if not snapshot.host_enabled:
            return [], {"status":"not_enabled"}
        rows = db.execute("SELECT payload FROM host_samples WHERE event>=? AND event<? ORDER BY event",
                          (stamp(scope.start),stamp(scope.end)))
        samples = []
        while batch := rows.fetchmany(256):
            if len(samples)+len(batch)>MAX_HOST_ROWS:
                raise ValueError("Host snapshot too large.")
            samples.extend(decode({"version":VERSION, "records":[json.loads(r[0]) for r in batch]}))
    return samples, {"status":"minute_samples" if samples else "archive_empty_in_scope",
                     "cadence_seconds":60, "observations_loaded":len(samples),
                     "last_utc":samples[-1].event_at if samples else None}


def read_state(root):
    try:
        with (root/"refresh.json").open("rb") as f:
            state = json.loads(f.read(512))
        if state["result"] not in {"published","failed","refreshing"}:
            raise ValueError()
        return state["result"], moment(state["attempt"])
    except (OSError, KeyError, TypeError, ValueError):
        return "unknown", None


@contextmanager
def staging_file(root, name):
    # On Windows, mkdir(0700) substitutes a DACL granting Administrators access.
    # A normal directory instead inherits the operator-approved destination DACL.
    folder = root / (".stage-" + uuid4().hex)
    folder.mkdir(mode=0o777 if os.name == "nt" else 0o700)
    path = folder / name
    try:
        yield path
    finally:
        for suffix in ("", "-journal", "-shm", "-wal"):
            (folder / (name + suffix)).unlink(missing_ok=True)
        folder.rmdir()


def mark(root, result, at):
    with staging_file(root, "state") as path:
        path.write_text(json.dumps({"result":result,"attempt":stamp(at)}),encoding="utf-8")
        os.replace(path,root/"refresh.json")


def refresh(root, build, now=None):
    """One writer lock; atomic replacement on the same filesystem. Keep last good on failure."""
    from reporting.host_monitor import writer_lock
    root = directory(root)
    with writer_lock(root/"dashboard-v1"):
        at = now or datetime.now(timezone.utc)
        _, previous = read_state(root)
        if previous and (at-previous).total_seconds() < PERIOD:
            return "rate_limited"
        mark(root,"refreshing",at)
        try:
            with staging_file(root, "complete.db") as path:
                build(path)
                snap = Snapshot(path)
                if snap.source != "production":
                    raise ValueError("Unexpected source")
                with closing(snap.open()) as db:
                    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                        raise ValueError("Incomplete snapshot.")
                dest = root/"production.db"
                if dest.exists() and Snapshot(dest).as_of >= snap.as_of:
                    raise ValueError("Out of order publication.")
                for attempt in range(5):
                    try:
                        os.replace(path,dest)
                        break
                    except PermissionError:
                        if attempt==4:
                            raise
                        sleep(.05)
        except Exception:
            mark(root,"failed",at)
            raise
        mark(root,"published",at)
        return "published"


class Live:
    def __init__(self, root):
        self.root = directory(root)
        self.workspace = None
        self.lock = Lock()

    def current(self):
        path = self.root/"production.db"
        with self.lock:
            if path.is_symlink() or path.resolve().parent!=self.root:
                raise OSError("Untrusted snapshot location.")
            if self.workspace and self.workspace.snapshot.identity == self.workspace.snapshot.file_identity():
                return self.workspace
            try:
                snap = Snapshot(path)
                if snap.source != "production":
                    raise ValueError("Invalid production workspace.")
            except (ValueError, TypeError, OverflowError) as exc:
                raise OSError("Invalid production workspace.") from exc
            self.workspace = Workspace(snap)
            return self.workspace

    def freshness(self, snapshot=None):
        state, attempt = read_state(self.root)
        age = (datetime.now(timezone.utc)-snapshot.as_of).total_seconds() if snapshot else None
        return dict(refresh_result=state, attempted_at=stamp(attempt) if attempt else None,
                    age_seconds=round(age) if age is not None else None, interval_seconds=PERIOD,
                    freshness="unavailable" if age is None else "fresh" if 0<=age<STALE else "stale")
