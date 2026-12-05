"""A single operator-owned primary ledger. No reset, alternate live path or reservation release command."""

from collections import Counter
from contextlib import closing
from decimal import Decimal
import ctypes
import os
from pathlib import Path
import sqlite3

from dashboard.diagnostic_journal import private_root
from demo.ablation.requests import digest, wire
from demo.ablation_v2.protocol import RESERVATION
from demo.ablation_primary.plan import BATCH_SIZE, RELEASE, REQUESTS, USD

APP = 0x534D5032


def location():
    if os.name != "nt":
        raise ValueError("The live ledger belongs to the Windows operator")
    # Use the OS account's known folder, independent of the shell and the checkout.
    folder = ctypes.create_unicode_buffer(32768)
    if ctypes.windll.shell32.SHGetFolderPathW(None, 0x1C, None, 0, folder) != 0 or not folder.value:
        raise ValueError("Cannot resolve the operator's local application directory")
    return Path(folder.value) / "StatusMonitor/evaluation/ablation-015b2b-v2-primary-01"


def binding(plan):
    return (RELEASE, plan.identity, digest(wire(plan.sampled)), REQUESTS, str(USD), str(RESERVATION))


def roster(plan):
    return [
        (i + 1, i // BATCH_SIZE + 1, s["slot"], s["group"], s["arm"], s["sha256"])
        for i, s in enumerate(plan.slots)
    ]


def initialize(path, plan):
    if not path.exists():
        private_root(path, create=True)
        with closing(sqlite3.connect(path / "runs.db")) as db, db:
            db.executescript(f"""
                BEGIN IMMEDIATE;
                PRAGMA application_id={APP};
                CREATE TABLE binding(release,allocation,reader_sample,requests,usd,per_request);
                CREATE TABLE calls(
                  ordinal INTEGER PRIMARY KEY, batch INTEGER NOT NULL, slot TEXT NOT NULL UNIQUE,
                  event_group TEXT NOT NULL, arm TEXT NOT NULL, sha256 TEXT NOT NULL,
                  state TEXT NOT NULL DEFAULT 'pending', started TEXT, reserved_usd TEXT,
                  finished TEXT, latency_ms INTEGER, receipt TEXT, response_id TEXT, cost_usd TEXT, issue TEXT,
                  UNIQUE(event_group, arm),
                  CHECK((state='pending' AND started IS NULL AND reserved_usd IS NULL AND receipt IS NULL)
                     OR (state IN ('reserved','uncertain') AND started IS NOT NULL AND reserved_usd IS NOT NULL
                         AND receipt IS NULL)
                     OR (state='received' AND started IS NOT NULL AND reserved_usd IS NOT NULL
                         AND finished IS NOT NULL AND receipt IS NOT NULL)));
            """)
            db.execute("INSERT INTO binding VALUES(?,?,?,?,?,?)", binding(plan))
            db.executemany(
                "INSERT INTO calls(ordinal,batch,slot,event_group,arm,sha256) VALUES(?,?,?,?,?,?)",
                roster(plan),
            )
    with closing(connect(path, plan, readonly=True)):
        pass


def connect(path, plan, *, readonly=False):
    private_root(path)
    uri = (path / "runs.db").as_uri() + ("?mode=ro" if readonly else "?mode=rw")
    db = sqlite3.connect(uri, uri=True, timeout=3)
    try:
        if readonly:
            db.execute("PRAGMA query_only=ON")
        else:
            db.execute("PRAGMA synchronous=FULL")
        if (
            db.execute("PRAGMA application_id").fetchone()[0] != APP
            or db.execute("SELECT * FROM binding").fetchall() != [binding(plan)]
            or db.execute(
                "SELECT ordinal,batch,slot,event_group,arm,sha256 FROM calls ORDER BY ordinal"
            ).fetchall()
            != roster(plan)
        ):
            raise ValueError("Primary ledger identity or allocation mismatch")
        # Compare settlement columns to the archived receipt once per open. Budget scans then
        # need only the small accounting columns, even when the provider returned long answers.
        invalid = db.execute("""
            SELECT 1 FROM calls WHERE state='received' AND
            (response_id IS NOT json_extract(receipt,'$.response_id')
             OR (issue IS NULL AND (response_id IS NULL OR cost_usd IS NULL
                 OR cost_usd IS NOT json_extract(receipt,'$.cost_usd')))
             OR (issue IS NOT NULL AND cost_usd IS NOT NULL))
            UNION ALL
            SELECT 1 FROM calls WHERE state='received' AND issue IS NULL
            GROUP BY response_id HAVING COUNT(*) > 1 LIMIT 1
        """).fetchone()
        if invalid:
            raise ValueError("Primary settlement does not reconcile with its receipt")
        db.row_factory = sqlite3.Row
        return db
    except BaseException:
        db.close()
        raise


def account(db):
    rows = db.execute("SELECT ordinal,batch,state,issue,reserved_usd,cost_usd FROM calls ORDER BY ordinal")
    by_batch = [Counter() for _ in range(7)]
    known = held = Decimal(0)
    dispatched = confirmed = 0
    stop = None
    pending = False
    for row in rows:
        state = row["state"]
        by_batch[row["batch"] - 1][state] += 1
        settled = state == "received" and row["issue"] is None
        cost = row["cost_usd"]
        if settled != (cost is not None) or (state == "pending" and row["issue"]):
            raise ValueError("Invalid primary settlement state")
        if state == "pending":
            pending = True
            continue
        if pending or stop or Decimal(row["reserved_usd"]) != RESERVATION:
            raise ValueError("Inconsistent primary reservation history")
        dispatched += 1
        if state == "received":
            confirmed += 1
        if cost is not None:
            amount = Decimal(cost)
            if not amount.is_finite() or not 0 <= amount <= RESERVATION:
                raise ValueError("Invalid primary settlement amount")
            known += amount
        # A dubious price/model/duplicate receipt cannot release unused headroom.
        if state != "received" or row["issue"]:
            held += RESERVATION
            stop = row["issue"] or "unsettled_reservation"
    if dispatched < REQUESTS and known + held + RESERVATION > USD and not stop:
        stop = "budget_stop"
    return dict(
        attempts_or_reservations=dispatched,
        received=confirmed,
        pending=REQUESTS - dispatched,
        known_estimated_usd=str(known),
        unresolved_hold_usd=str(held),
        remaining_authorized_usd=str(USD - known - held),
        stop=stop,
        batches=[dict(c) for c in by_batch],
    )
