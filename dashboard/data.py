"""Versioned, credential-free dashboard snapshot. No database writer runs in the HTTP service."""
from contextlib import closing
from datetime import timedelta
from pathlib import Path
import sqlite3

from reporting.signals import moment
from reporting.host_history import stamp

VERSION = "dashboard-v1"
APP_ID = 0x534D4442
MAX_ROWS = 12_000
SCHEMA = """
CREATE TABLE meta(source TEXT NOT NULL, start TEXT NOT NULL, end TEXT NOT NULL, as_of TEXT NOT NULL, shadow_present INTEGER NOT NULL);
CREATE TABLE monitors(id INTEGER PRIMARY KEY, name TEXT NOT NULL, revision INTEGER NOT NULL, active INTEGER NOT NULL);
CREATE TABLE scopes(monitor INTEGER, revision INTEGER, first_id INTEGER, last_id INTEGER, PRIMARY KEY(monitor,revision));
CREATE TABLE checks(id INTEGER PRIMARY KEY, monitor INTEGER, revision INTEGER, at TEXT, up INTEGER, status INTEGER,
 latency REAL, error_category TEXT, prediction TEXT, score REAL, threshold REAL);
CREATE INDEX by_scope ON checks(monitor,revision,at,id);
CREATE TABLE incidents(id INTEGER PRIMARY KEY, monitor INTEGER, revision INTEGER, opened TEXT, closed TEXT);
CREATE TABLE runtime(metric TEXT PRIMARY KEY, value INTEGER, at TEXT);
"""


def create(path, source, start, end, *, as_of=None, shadow_present=True):
    # Reserve a new destination. Never open an existing database for writes.
    with path.open("xb"):
        pass
    db = sqlite3.connect(path)
    db.executescript(SCHEMA)
    db.execute(f"PRAGMA application_id={APP_ID}")
    db.execute("PRAGMA user_version=1")
    db.execute("INSERT INTO meta VALUES (?,?,?,?,?)", (source, stamp(start), stamp(end), stamp(as_of or end), int(shadow_present)))
    return db


class Snapshot:
    def __init__(self, path):
        self.path = Path(path).resolve(strict=True)
        self.identity = self.file_identity()
        if self.path.stat().st_size > 96 * 1024**2:
            raise ValueError("Snapshot exceeds size limit")
        with closing(self.open()) as db:
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported dashboard snapshot")
            meta, = db.execute("SELECT * FROM meta LIMIT 2")
            self.source = meta["source"]
            self.start, self.end, self.as_of = (moment(meta[k]) for k in ("start","end","as_of"))
            self.shadow_present = bool(meta["shadow_present"])
            if self.source not in {"demo", "lab","production"} or self.end>self.as_of or not timedelta(0) < self.end-self.start <= timedelta(days=7):
                raise ValueError("Unsupported snapshot scope")
            self.monitors = []
            for m in db.execute("SELECT * FROM monitors ORDER BY id LIMIT 33"):
                versions = [v[0] for v in db.execute("SELECT revision FROM scopes WHERE monitor=? ORDER BY revision DESC LIMIT 33", (m["id"],))]
                if not versions or len(versions) > 32:
                    raise ValueError("Unsupported revision count")
                self.monitors.append(dict(id=m["id"], name=m["name"], current_revision=m["revision"],
                                          active=bool(m["active"]), revisions=versions))
            if not 0 < len(self.monitors) <= 32:
                raise ValueError("Unsupported monitor count")
            self.host_enabled = False
            if self.source=="production":
                if (self.end!=self.as_of or self.end-self.start!=timedelta(days=1)
                        or len(self.monitors)!=1 or self.monitors[0]["id"]!=9
                        or self.monitors[0]["current_revision"]!=1 or self.monitors[0]["revisions"]!=[1]):
                    raise ValueError("Invalid production scope.")
                configured, = db.execute("SELECT enabled FROM host_config LIMIT 2").fetchall()
                self.host_enabled = bool(configured[0])

    def file_identity(self):
        stat = self.path.stat()
        return stat.st_dev, stat.st_ino, stat.st_size, stat.st_mtime_ns

    def open(self):
        import time
        if self.file_identity() != self.identity:
            raise sqlite3.OperationalError("Snapshot changed")
        db = sqlite3.connect(self.path.as_uri()+"?mode=ro&immutable=1", uri=True, timeout=1)
        if self.file_identity() != self.identity:
            db.close()
            raise sqlite3.OperationalError("Snapshot changed")
        db.row_factory = sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("PRAGMA trusted_schema=OFF")
        deadline = time.monotonic() + 3
        db.set_progress_handler(lambda: int(time.monotonic() > deadline), 4000)
        return db

    def read(self, scope):
        if self.source=="production" and (scope.monitor,scope.revision)!=(9,1):
            raise LookupError("Unknown scope")
        if not self.start <= scope.start < scope.end <= self.end:
            raise ValueError("Range outside snapshot")
        key = scope.monitor, scope.revision
        with closing(self.open()) as db:
            auth = db.execute("SELECT first_id,last_id FROM scopes WHERE monitor=? AND revision=?", key).fetchone()
            if auth is None:
                raise LookupError("Unknown scope")
            bounds = (*key, stamp(scope.start), stamp(scope.end))
            result = db.execute("""SELECT id,at,up,status AS status_code,latency AS response_time_ms,error_category,
                               prediction,score,threshold FROM checks WHERE monitor=? AND revision=? AND at>=? AND at<?
                               ORDER BY at,id LIMIT ?""", (*bounds, MAX_ROWS+1)).fetchall()
            if len(result) > MAX_ROWS:
                raise ValueError("Shorten interval")
            rows = [{**dict(r), "is_up": bool(r["up"]), "checked_at": moment(r["at"])} for r in result]
            events = db.execute("""SELECT id,opened,closed,count(*) OVER () AS total FROM incidents WHERE monitor=?
                AND revision=? AND opened<? AND (closed IS NULL OR closed>?) ORDER BY opened,id LIMIT 20""",
                (*key, bounds[3], bounds[2])).fetchall()
            incidents = [dict(id=i["id"], opened_at=moment(i["opened"]), total=i["total"],
                              ended=moment(i["closed"]) if i["closed"] and i["closed"]<bounds[3] else None) for i in events]
            runtime = {r["metric"]: dict(value=r["value"], observed_at=r["at"]) for r in db.execute("SELECT * FROM runtime")}
        return rows, dict(auth) if auth["first_id"] is not None else None, incidents, runtime
