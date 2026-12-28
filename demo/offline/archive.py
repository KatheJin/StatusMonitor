"""Deterministic v1 quality archives. Call only with a new disposable path."""
from contextlib import closing
from hashlib import sha256
import json
import sqlite3
import zlib

from desktop.quality_stats import summarize

DAY = 86400
EPOCH = 1735689600  # 2025-01-01 00:00 UTC


def key(number):
    return f"{number:032x}"


def pack(value):
    return zlib.compress(json.dumps(value, separators=(",", ":")).encode(), 3)


def create(path):
    with path.open("xb"):
        pass
    with closing(sqlite3.connect(path)) as db:
        db.executescript("""
            PRAGMA application_id=0x534D4354;
            PRAGMA user_version=1;
            CREATE TABLE sessions(id TEXT PRIMARY KEY, start REAL, scope TEXT, target TEXT,
                cadence INTEGER, seconds INTEGER, budget INTEGER, spent INTEGER, state TEXT, end REAL);
            CREATE TABLE q_profile(id TEXT PRIMARY KEY, cohort TEXT, config TEXT, latest REAL,
                seeds BLOB, evidence_until INTEGER);
            CREATE TABLE q_minute(id TEXT, slot INTEGER, at REAL, incident INTEGER,
                data BLOB, PRIMARY KEY(id,slot));
            CREATE TABLE q_raw(id TEXT, slot INTEGER, at REAL, incident INTEGER,
                data BLOB, PRIMARY KEY(id,slot));
        """)


def normal(role, slot):
    if role != "gateway" and 60 <= slot < 68:
        return "timeout"
    return 10 + slot % 3


def add(db, number=1, origin=EPOCH, duration=120, pattern=normal, *,
        path_group="one", cadence=2, raw=True, legacy=False, closed=True, drift=.025):
    spec = dict(scope="quality", label="PRIVATE_LABEL", refs=["fixture-a", "fixture-b"],
                custom="", site="", cadence=cadence, hostStep=10, seconds=duration, synthetic=True)
    sid = key(number)
    cohort = sha256(f"{path_group}-{cadence}".encode()).hexdigest()
    db.execute("INSERT INTO sessions VALUES(?,?,'quality','',?,?,0,0,?,?)",
               (sid, origin, cadence, duration, "stopped" if closed else "running",
                origin + duration if closed else None))
    db.execute("INSERT INTO q_profile VALUES(?,?,?,?,NULL,-1)",
               (sid, cohort, json.dumps(spec), origin + duration))
    for minute in range(0, duration, 60):
        rows = []
        for slot in range(minute, min(minute+60, duration)):
            for role in ("gateway", "ref1", "ref2"):
                if role != "gateway" and slot % cadence:
                    continue
                value = pattern(role, slot)
                if value is None:
                    continue
                reply = type(value) in (int, float)
                rows.append(dict(role=role, slot=slot, at=origin+slot+drift,
                                 status="reply" if reply else value, rtt=value if reply else None))
        block = summarize(rows, spec, origin, minute, minute+60)
        if legacy:
            block.pop("diagnostic")
        args = (sid, minute, origin+minute, 0)
        db.execute("INSERT INTO q_minute VALUES(?,?,?,?,?)", (*args, pack(block)))
        if raw:
            db.execute("INSERT INTO q_raw VALUES(?,?,?,?,?)", (*args, pack(rows)))
    return sid


def month(path):
    create(path)
    with closing(sqlite3.connect(path)) as db, db:
        for i in range(30):
            add(db, i+1, EPOCH + i*DAY + 19*3600 - 60)
