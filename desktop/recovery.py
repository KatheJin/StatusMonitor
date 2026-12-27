"""Offline logical archives. No SQL, API credentials or executable grants in backups."""
from contextlib import closing
import hashlib
import hmac
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import sys
import tempfile
import time

from dashboard.diagnostic_journal import TTL, private_root
from dashboard.network_product import ProductJournal
from dashboard.network_runs import APP_ID, FILES
from dashboard.network_share import saved_record, utc
from reporting.local_network import local_file
from reporting.network_assessment import assess
from desktop.features import root

LIMIT = 48 * 1024 * 1024
LANGUAGES = ("en-US", "zh-CN", "ja-JP")
FORMAT = "statusmonitor-desktop-backup-v1"
RECEIPT_KEYS = {"origin", "record", "created", "status", "requests", "estimated_usd"}
COLUMNS = "id,profile,observer,started,epoch,state,evidence"


def require(ok):
    if not ok:
        raise ValueError("Invalid or incompatible archive")


def database(path, write=False):
    mode = "rw" if write else "ro"
    db = sqlite3.connect(path.as_uri() + "?mode=" + mode, uri=True, timeout=1)
    db.execute("PRAGMA trusted_schema=OFF")
    db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, LIMIT)
    return db


def identity(db, app, version):
    require(db.execute("PRAGMA application_id").fetchone() == (app,))
    require(db.execute("PRAGMA user_version").fetchone() == (version,))
    require(db.execute("PRAGMA quick_check(1)").fetchone() == ("ok",))


def schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS desktop_restored(id TEXT PRIMARY KEY)")
    db.execute("CREATE TABLE IF NOT EXISTS desktop_accounting(record TEXT PRIMARY KEY, receipt TEXT NOT NULL)")


def finite(value, maximum):
    return type(value) in (int, float) and math.isfinite(value) and 0 <= value <= maximum


def validate(archive):
    require(isinstance(archive, dict) and set(archive) == {"format", "runs", "language", "accounting"})
    require(archive["format"] == FORMAT and archive["language"] in (*LANGUAGES, None))
    rows, receipts = archive["runs"], archive["accounting"]
    require(isinstance(rows, list) and len(rows) <= 20)
    require(isinstance(receipts, list) and len(receipts) <= 1024)
    seen = set()
    for row in rows:
        require(isinstance(row, (list, tuple)) and len(row) == 7)
        key, profile, observer, started, epoch, state, evidence = row
        require(isinstance(key, str) and re.fullmatch(r"[0-9a-f]{32}", key) and key not in seen)
        seen.add(key)
        require(all(isinstance(x, str) and 0 < len(x) <= 256 for x in (profile, observer, started)))
        require(utc(started) is not None)
        require(finite(epoch, 32503680000) and state in ("completed", "incomplete", "interrupted"))
        require(isinstance(evidence, str) and len(evidence) <= 2 * 1024 * 1024)
        run = saved_record(dict(zip(COLUMNS.split(","), row, strict=True)))
        require(isinstance(run["evidence"], dict) and all(isinstance(v, dict) for v in run["evidence"].values()))
        assess(run)  # Reject records the product cannot read before changing history.
    seen.clear()
    for r in receipts:
        require(isinstance(r, dict) and set(r) == RECEIPT_KEYS)
        require(r["origin"] in ("AI", "Simulation") and re.fullmatch(r"[0-9a-f]{64}", r["record"]))
        require(r["record"] not in seen and re.fullmatch(r"[a-z_]{1,32}", r["status"]))
        seen.add(r["record"])
        require(finite(r["created"], 32503680000) and (r["requests"] is None or r["requests"] in (0, 1)))
        require(r["estimated_usd"] is None or finite(r["estimated_usd"], 1e6))
    return archive


def ledgers(base, deleting=False):
    receipts = {}
    for origin in ("AI", "Simulation"):
        folder = base / origin
        if not folder.exists():
            continue
        path = private_root(folder) / "runs.db"
        with closing(database(path)) as db:
            identity(db, ProductJournal.app_id, 0)
            for ticket, created, status, started, count, cost in db.execute(
                "SELECT ticket,created,status,started,json_extract(result,'$.requests'),"
                "json_extract(result,'$.estimated_usd') FROM runs ORDER BY created LIMIT 257"
            ):
                if deleting and origin == "AI" and (status in ("in_flight", "uncertain") or
                        (status == "approved" and time.time() - created <= TTL)):
                    raise ValueError("Unresolved requests require retained data")
                visible = ProductJournal.visible_state(dict(status=status, started=started, created=created))
                record = hashlib.sha256((origin + ticket).encode("ascii")).hexdigest()
                receipts[record] = dict(origin=origin, record=record, created=created, status=visible["status"],
                                        requests=count, estimated_usd=cost)
    return receipts


def check(base, deleting=False):
    if (base / "History").exists():
        history = private_root(base / "History", allowed_files=FILES) / "network.db"
        with closing(database(history)) as db:
            identity(db, APP_ID, 1)
    if (base / "Monitoring").exists():
        from desktop.monitor import APP, FILES as SERIES_FILES
        series = private_root(base / "Monitoring", allowed_files=SERIES_FILES) / "series.db"
        with closing(database(series)) as db:
            identity(db, APP, 1)
    return ledgers(base, deleting)


def file_target(file, base, suffix=".smbackup"):
    # Reject network namespaces and alternate data streams before touching the path.
    raw = os.fspath(file)
    require(not raw.startswith(("//", "\\\\")) and (os.name != "nt" or ":" not in os.path.splitdrive(raw)[1]))
    file = local_file(Path(raw))
    require(file.suffix.lower() == suffix and file.resolve() == file and not file.is_relative_to(base))
    return file


def seal(data):
    encoded = json.dumps(data, ensure_ascii=False, allow_nan=False, sort_keys=True, separators=(",", ":")).encode("utf-8")
    return {**data, "content_sha256": hashlib.sha256(encoded).hexdigest()}


def save(base, file):
    file = file_target(file, base)
    receipts = check(base)
    path = base / "History" / "network.db"
    with closing(database(path)) as db:
        rows = list(db.execute("SELECT " + COLUMNS + " FROM runs ORDER BY rowid"))
        language = db.execute("SELECT value FROM desktop_preferences WHERE name='language'").fetchone()
        if db.execute("SELECT 1 FROM sqlite_schema WHERE name='desktop_accounting' AND type='table'").fetchone():
            for record, data in db.execute("SELECT record,receipt FROM desktop_accounting"):
                receipts.setdefault(record, json.loads(data))
    data = validate(dict(format=FORMAT, runs=rows, language=language[0] if language else None,
                         accounting=list(receipts.values())))
    payload = json.dumps(seal(data), allow_nan=False, ensure_ascii=False).encode("utf-8")
    require(len(payload) <= LIMIT)
    publish_new(file, payload)


def publish_new(file, payload):
    # Publish only complete new files. Refuse to replace user files.
    with tempfile.NamedTemporaryFile(dir=file.parent, delete=False) as tmp:
        stage = Path(tmp.name)
        try:
            tmp.write(payload)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            tmp.close()
            stage.unlink(missing_ok=True)
            raise
    try:
        if os.name == "nt":
            os.rename(stage, file)  # Windows rename refuses an existing destination.
        else:
            os.link(stage, file)
    finally:
        stage.unlink(missing_ok=True)


def restore(base, file):
    file = file_target(file, base)
    require(file.is_file() and file.stat().st_nlink == 1 and file.stat().st_size <= LIMIT)
    with file.open("rb") as stream:
        payload = stream.read(LIMIT + 1)
    require(len(payload) <= LIMIT)
    document = json.loads(payload)
    require(isinstance(document, dict))
    checksum = document.pop("content_sha256", None)
    require(isinstance(checksum, str) and checksum.isascii()
            and hmac.compare_digest(checksum, seal(document)["content_sha256"]))
    archive = validate(document)
    check(base)
    with closing(database(base / "History" / "network.db", write=True)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        page = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={32 * 1024 * 1024 // page}")
        schema(db)
        for row in archive["runs"]:
            old = db.execute("SELECT " + COLUMNS + " FROM runs WHERE id=?", (row[0],)).fetchone()
            if old:
                require(tuple(row) == old)
            else:
                db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)", row)
            db.execute("INSERT OR IGNORE INTO desktop_restored VALUES (?)", (row[0],))
        require(db.execute("SELECT count(*) FROM runs").fetchone()[0] <= 20)
        # Runs uses insertion order for its latest observation and retention. An older
        # imported run must never become the current observation by virtue of restoration.
        ordered = db.execute("SELECT " + COLUMNS + " FROM runs ORDER BY epoch,rowid").fetchall()
        db.execute("DELETE FROM runs")
        db.executemany("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", ordered)
        for r in archive["accounting"]:
            db.execute("INSERT OR IGNORE INTO desktop_accounting VALUES (?,?)", (r["record"], json.dumps(r)))
        require(db.execute("SELECT count(*) FROM desktop_accounting").fetchone()[0] <= 1024)
        db.execute("DELETE FROM desktop_shares")
        db.execute("DELETE FROM desktop_preferences WHERE name='history-grants-v1'")
        if archive["language"]:
            db.execute("INSERT OR REPLACE INTO desktop_preferences VALUES ('language',?)", (archive["language"],))


def main(args):
    base = root()
    if len(args) == 1 and args[0] in ("check", "check-delete"):
        check(base, args[0] == "check-delete")
    elif len(args) == 2 and args[0] in ("backup", "restore"):
        (save if args[0] == "backup" else restore)(base, args[1])
    else:
        return 2
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except (ValueError, OSError, TypeError, KeyError, AttributeError, RecursionError, RuntimeError, sqlite3.Error):
        sys.exit(3)
