"""Single-purpose, one-slot-per-pair billing journal for the released isolated study."""
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import os
from pathlib import Path
import sqlite3
import time

from dashboard.diagnostic_journal import private_root
from demo.ablation.prepare import WORST_USD, blob, sealed
from demo.ablation.requests import MODEL, digest
from reporting.host_monitor import writer_lock
from reporting.openai_provider import _ResponsesHTTP
from reporting.provider import ProviderFailure

APP=0x534D4142


def location():
    # One canonical live journal even if the operator copies or moves the private evidence.
    base=os.environ.get("LOCALAPPDATA")
    if not base:
        raise ValueError("The released study uses the operator's local Windows journal")
    return Path(base)/"StatusMonitor"/"evaluation"/"ablation-015b1-live-01"


def initialize(directory,manifest,seal):
    if directory.exists():
        with closing(connect(directory,seal)) as db:
            verify_slots(db,manifest)
        return
    private_root(directory,create=True)
    with closing(sqlite3.connect(directory/"runs.db")) as db, db:
        db.executescript(f"""PRAGMA application_id={APP};
            CREATE TABLE study(seal TEXT PRIMARY KEY);
            CREATE TABLE calls(slot TEXT PRIMARY KEY, status TEXT NOT NULL, changed TEXT,
               raw TEXT, reason TEXT, input_tokens INTEGER, output_tokens INTEGER, cost TEXT,
               latency_ms INTEGER, returned_model TEXT);
            """)
        db.execute("INSERT INTO study VALUES(?)",(seal,))
        db.executemany("INSERT INTO calls(slot,status) VALUES(?,'pending')",[(s["slot"],) for s in manifest["slots"]])


def connect(directory,seal):
    private_root(directory)
    db=sqlite3.connect((directory/"runs.db").as_uri()+"?mode=rw",uri=True,timeout=3)
    db.row_factory=sqlite3.Row
    try:
        if db.execute("PRAGMA application_id").fetchone()[0]!=APP or db.execute("SELECT seal FROM study").fetchone()[0]!=seal:
            raise ValueError("Unexpected billing journal or study seal")
        return db
    except BaseException:
        db.close()
        raise


def verify_slots(db,manifest):
    if {r[0] for r in db.execute("SELECT slot FROM calls")}!={s["slot"] for s in manifest["slots"]}:
        raise ValueError("Incomplete journal; never reinitialize a missing receipt")


def reserve(db,slot,total,usd):
    if type(total) is not int or not 1<=total<=88 or not usd.is_finite() or usd<=0:
        raise ValueError("Invalid cumulative budget")
    with db:
        db.execute("BEGIN IMMEDIATE")
        spent=db.execute("SELECT cost FROM calls WHERE status!='pending'").fetchall()
        risk=sum((Decimal(r[0]) if r[0] is not None else WORST_USD for r in spent),Decimal(0))
        if len(spent)>=total or risk+WORST_USD>usd:
            return False
        return db.execute("UPDATE calls SET status='reserved',changed=? WHERE slot=? AND status='pending'",
                          (datetime.now(timezone.utc).isoformat(),slot)).rowcount==1


def pending_status(db):
    rows=[dict(r) for r in db.execute("SELECT status,input_tokens,output_tokens,cost,latency_ms FROM calls")]
    states={}
    for r in rows:
        states[r["status"]]=states.get(r["status"],0)+1
    known=[Decimal(r["cost"]) for r in rows if r["cost"] is not None]
    return dict(states=states,known_cost_subtotal_usd=str(sum(known)) if known else None,
                unknown_cost_calls=sum(r["status"]!="pending" and r["cost"] is None for r in rows),
                confirmed_responses=sum(r["status"]=="received" for r in rows),
                known_input_tokens=sum(r["input_tokens"] for r in rows if r["input_tokens"] is not None) if any(r["input_tokens"] is not None for r in rows) else None,
                known_output_tokens=sum(r["output_tokens"] for r in rows if r["output_tokens"] is not None) if any(r["output_tokens"] is not None for r in rows) else None)


async def execute(db,dest,manifest,total,usd,sender):
    """Caller holds the single writer lock. Commit the reservation before a possible network side effect."""
    verify_slots(db,manifest)
    if any(row[0] in {"reserved","uncertain"} for row in db.execute("SELECT DISTINCT status FROM calls")):
        raise ValueError("Uncertain prior dispatch: preserve it and reconcile before continuing")
    if db.execute("SELECT 1 FROM calls WHERE reason='unexpected_model' LIMIT 1").fetchone():
        raise ValueError("Model identity changed; review the receipt before continuing")
    for s in manifest["slots"]:
        slot=s["slot"]
        if db.execute("SELECT status FROM calls WHERE slot=?",(slot,)).fetchone()[0]!="pending":
            continue
        body=blob(dest/"requests"/(slot+".json"))
        if digest(body)!=s["sha256"]:
            raise ValueError("Request no longer matches its authorization")
        if not reserve(db,slot,total,usd):
            break
        start=time.monotonic()
        before=sender.requests
        try:
            reply=await sender._send(body,MODEL,25)
        except ProviderFailure as exc:
            # An attempted request can have unknown billing even if no response body was usable.
            attempted=sender.requests>before
            rejected = exc.reason in {"authentication","permission_denied","quota_exhausted","rate_limit","model_unavailable","request_rejected"}
            state = "pending" if not attempted else "provider_rejected" if rejected else "uncertain"
            with db:
                db.execute("UPDATE calls SET status=?,reason=?,latency_ms=? WHERE slot=?",
                           (state,exc.reason,round(1000*(time.monotonic()-start)),slot))
            break
        with db:
            db.execute("""UPDATE calls SET status='received',raw=?,reason=?,input_tokens=?,output_tokens=?,
                       cost=?,latency_ms=?,returned_model=? WHERE slot=?""",
                       (reply.content.decode("utf-8"),reply.error,reply.input_tokens,reply.output_tokens,
                        None if reply.cost_usd is None else str(reply.cost_usd),round(1000*(time.monotonic()-start)),reply.model,slot))
        # A known response with unknown usage remains charged at worst case for subsequent reservations.
        if reply.error=="unexpected_model":
            break
    return pending_status(db)


def dispatch(root,approval,total,usd):
    dest,manifest,seal=sealed(root)
    if approval!=seal or os.name!="nt" or "CI" in os.environ or "GITHUB_ACTIONS" in os.environ:
        raise ValueError("Live dispatch requires the local operator and the exact released digest")
    directory=location()
    if not directory.is_dir():
        raise ValueError("Initialize the designated journal before a live trial")
    # Never create or replace a missing journal when resuming.
    private_root(directory)
    with writer_lock(directory/"invoker"), closing(connect(directory,seal)) as db:
        return asyncio.run(execute(db,dest,manifest,total,usd,_ResponsesHTTP()))
