"""Private v2 journal; the live entry point has access to the four engineering slots only."""

import asyncio
from collections import Counter
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
import sqlite3
import time

import httpx

from dashboard.diagnostic_journal import private_root
from demo.ablation import journal as original
from demo.ablation.prepare import blob
from demo.ablation.requests import digest
from demo.ablation_v2.grading import assess_claims, evaluate
from demo.ablation_v2.protocol import MODEL, PILOT_LIMIT, RENAMES, RESERVATION, sealed
from demo.ablation_v2.receipts import UnknownReceipt, fetch, operator_key
from reporting.host_monitor import writer_lock

APP = 0x534D5632


def location():
    return original.location().with_name("ablation-015b2a-v2-live-01")


def initialize(path, m, seal):
    if not path.exists():
        private_root(path, create=True)
        with closing(sqlite3.connect(path / "runs.db")) as db, db:
            db.executescript(f"""PRAGMA application_id={APP};
              CREATE TABLE protocol(seal TEXT PRIMARY KEY);
              CREATE TABLE calls(slot TEXT PRIMARY KEY,state TEXT NOT NULL,started TEXT,
                                 latency_ms INTEGER,receipt TEXT,issue TEXT);""")
            db.execute("INSERT INTO protocol VALUES(?)", (seal,))
            db.executemany(
                "INSERT INTO calls(slot,state) VALUES(?,'pending')", [(s["slot"],) for s in m["slots"]]
            )
    with closing(connect(path, m, seal, readonly=True)):
        pass


def connect(path, m, seal, readonly=False):
    private_root(path)
    mode = "ro" if readonly else "rw"
    db = sqlite3.connect((path / "runs.db").as_uri() + "?mode=" + mode, uri=True, timeout=3)
    db.row_factory = sqlite3.Row
    try:
        if db.execute("PRAGMA application_id").fetchone()[0] != APP or [
            r[0] for r in db.execute("SELECT seal FROM protocol")
        ] != [seal]:
            raise ValueError("Unexpected v2 identity")
        if {r[0] for r in db.execute("SELECT slot FROM calls")} != {s["slot"] for s in m["slots"]}:
            raise ValueError("Journal slot set differs")
        return db
    except BaseException:
        db.close()
        raise


def charge(row):
    rec = json.loads(row["receipt"]) if row["receipt"] else {}
    return Decimal(rec["cost_usd"]) if rec.get("cost_usd") is not None else RESERVATION


async def run_pilot(db, folder, manifest, usd, send):
    """The caller owns the OS writer lock. Ambiguous interruptions never authorize a retry."""
    if not usd.is_finite() or usd <= 0:
        raise ValueError("Invalid cumulative USD budget")
    slots = [s for s in manifest["slots"] if s["cohort"] == "pilot"]
    if len(slots) != PILOT_LIMIT or len({s["group"] for s in slots}) != 1:
        raise ValueError("Unexpected pilot allocation")
    for s in slots:
        slot = s["slot"]
        body = blob(folder / "requests" / (slot + ".json"))
        if digest(body) != s["sha256"]:
            raise ValueError("Request no longer matches the frozen bytes")
        with db:
            db.execute("BEGIN IMMEDIATE")
            used = list(db.execute("SELECT * FROM calls WHERE state!='pending'"))
            if any(r["state"] != "received" or r["issue"] for r in used):
                raise ValueError(
                    "Pilot halted; preserve the journal and reconcile before any further authorization"
                )
            if any(r["slot"] == slot for r in used):
                continue
            if len(used) >= PILOT_LIMIT or sum(map(charge, used), Decimal(0)) + RESERVATION > usd:
                return "budget_stop"
            db.execute(
                "UPDATE calls SET state='reserved',started=? WHERE slot=?",
                (datetime.now(timezone.utc).isoformat(), slot),
            )
        start = time.monotonic()
        try:
            receipt = await send(body)
        except UnknownReceipt as exc:
            with db:
                db.execute(
                    "UPDATE calls SET state='uncertain',issue=?,latency_ms=? WHERE slot=?",
                    (str(exc), round(1000 * (time.monotonic() - start)), slot),
                )
            return "uncertain_stop"
        issue = None
        if (
            receipt.get("rejection")
            or receipt["model"] != MODEL
            or not receipt["usage_consistent"]
            or receipt["cost_usd"] is None
            or receipt["reasoning_tokens"] is None
            or (receipt["server_status"] == "incomplete" and not receipt["incomplete_reason"])
            or receipt["server_status"] not in ("incomplete", "completed")
            or not receipt["response_id"]
        ):
            issue = "review_provider_receipt"
        with db:
            db.execute(
                "UPDATE calls SET state='received',issue=?,receipt=?,latency_ms=? WHERE slot=?",
                (
                    issue,
                    json.dumps(receipt, ensure_ascii=True, allow_nan=False),
                    round(1000 * (time.monotonic() - start)),
                    slot,
                ),
            )
        if issue:
            return "receipt_stop"
    return "pilot_complete"


def live(root, approval, limit, usd):
    folder, m, seal = sealed(root)
    if approval != seal or limit != PILOT_LIMIT:
        raise ValueError("Authorize exactly the published v2 engineering pilot")
    path = private_root(location())

    async def invoke(db):
        key = operator_key()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=3, write=3, pool=2), trust_env=False, follow_redirects=False
        ) as client:
            return await run_pilot(db, folder, m, usd, lambda body: fetch(client, body, key))

    with writer_lock(path / "invoker"), closing(connect(path, m, seal)) as db:
        return asyncio.run(invoke(db))


def pilot_review(root, m):
    """Historical v1 response, no repair of meaning, explicitly mapped field names for retrospective grading."""
    path = original.location() / "runs.db"
    with closing(sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)) as db:
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("SELECT seal FROM study").fetchone()[0] != m["parent_sha256"]:
            raise ValueError("Wrong historical ledger")
        old = json.loads(blob(root / "preview-v1" / "manifest.json"))
        pilot = next(s for s in m["slots"] if s["cohort"] == "pilot" and s["arm"] == "vanilla")
        slot = next(s["slot"] for s in old["slots"] if s["group"] == pilot["group"] and s["arm"] == "vanilla")
        row = db.execute(
            "SELECT raw FROM calls WHERE slot=? AND status='received' AND reason IS NULL", (slot,)
        ).fetchone()
        if not row:
            raise ValueError("Historical pilot not available")
        raw = json.loads(row[0])
    ctx = json.loads(blob(root / "preview-v1" / "local-inputs.json"))[pilot["group"]]
    raw["investigations"] = [{RENAMES.get(k, k): v for k, v in c.items()} for c in raw["investigations"]]
    return dict(
        source="v1_engineering_only",
        comparison="field names mapped; original values unchanged",
        **assess_claims(raw, ctx, {}),
    )


def report(folder, m, db):
    contexts = json.loads(blob(folder.parent / "preview-v1" / "local-inputs.json"))
    records = {r["slot"]: r for r in db.execute("SELECT * FROM calls")}
    results = []
    for s in m["slots"]:
        row = records[s["slot"]]
        item = {k: s[k] for k in ("group", "arm", "cohort")}
        item.update(state=row["state"], issue=row["issue"], latency_ms=row["latency_ms"])
        if row["receipt"]:
            rec = json.loads(row["receipt"])
            item["receipt"] = {k: v for k, v in rec.items() if k not in ("segments", "visible_text")}
            item["evaluation"] = evaluate(
                rec, blob(folder / "requests" / (s["slot"] + ".json")), contexts[s["group"]]
            )
        results.append(item)
    return results


def status(results):
    summary = {}
    for cohort in ("pilot", "primary"):
        sample = [i for i in results if i["cohort"] == cohort]
        received = [i for i in sample if "receipt" in i]
        costs = [Decimal(i["receipt"]["cost_usd"]) for i in received if i["receipt"]["cost_usd"] is not None]
        summary[cohort] = dict(
            states=dict(Counter(i["state"] for i in sample)),
            raw_available=sum(bool(i["evaluation"]["raw"]) for i in received),
            complete_outputs=sum(i["receipt"]["complete"] for i in received),
            contracts=dict(Counter(i["evaluation"]["contract"] for i in received)),
            fallbacks=sum(i["evaluation"]["fallback"] for i in received),
            known_cost_subtotal_usd=str(sum(costs)) if costs else None,
            unknown_charge_slots=sum(i["state"] != "pending" for i in sample) - len(costs),
            assessments=[
                {k: v for k, v in i.items() if k != "evaluation"}
                | {
                    "contract": i["evaluation"]["contract"],
                    "fallback": i["evaluation"]["fallback"],
                    "errors": i["evaluation"]["errors"],
                }
                for i in sample
                if "evaluation" in i
            ],
        )
    return summary
