"""Private four-slot OONI pilot. Only the explicitly approved run command can dispatch."""
import argparse
import asyncio
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
import sqlite3
import time

import httpx

from dashboard.diagnostic_journal import private_root
from demo.ablation_primary.journal import location as primary_location
from demo.ablation_v2 import receipts
from reporting import batch
from reporting.host_monitor import writer_lock
from . import pilot
from .acquire import digest


def location():
    return primary_location().with_name("ooni-network-advice-live-01")


def utc():
    return datetime.now(timezone.utc).isoformat()


def open_journal(path, plan, *, create=False, readonly=False):
    new = create and not path.exists()
    private_root(path, create=new)
    db = batch.journal(path / "runs.db", new=new, readonly=readonly)
    try:
        if new:
            batch.initialize(db, plan)
        if db.execute("SELECT contract,digest FROM batch").fetchall() != [
                (json.dumps(plan["contract"]), plan["approval_sha256"])]:
            raise ValueError("Unexpected pilot ledger identity")
        db.row_factory = sqlite3.Row
        return db
    except BaseException:
        db.close()
        raise


def receipt_issue(rec, seen, hold):
    if rec.get("rejection"):
        return rec["rejection"]
    if rec["model"] != receipts.MODEL:
        return "model_mismatch"
    if not rec["response_id"] or rec["response_id"] in seen:
        return "missing_or_duplicate_response_id"
    if (not 200 <= rec["http_status"] < 300 or rec["error_code"] or rec["server_status"] not in {"incomplete","completed"}
            or (rec["server_status"] == "incomplete" and rec["incomplete_reason"] not in {"max_output_tokens","content_filter"})):
        return "response_status"
    if (rec["cost_usd"] is None or not rec["usage_consistent"] or rec["reasoning_tokens"] is None
            or rec["output_tokens"] is None or rec["output_tokens"] > 1024):
        return "usage_or_tier_unverified"
    if Decimal(rec["cost_usd"]) > hold:
        return "cost_exceeds_reservation"
    return None


def status(db, plan, *, details=False):
    rows = {r["id"]:r for r in db.execute("SELECT id,outcome,result FROM cases")}
    if rows.keys() - set(pilot.SLOTS):
        raise ValueError("Unexpected slot in the pilot ledger")
    known = held = Decimal(0)
    seen = set()
    slots = {}
    stop = next_slot = None
    for key in pilot.SLOTS:
        spec = plan["contract"]["slots"][key]
        if key not in rows:
            next_slot = next_slot or key
            slots[key] = {"state":"pending"}
            continue
        row = rows[key]
        info = json.loads(row["result"])
        hold = Decimal(spec["estimated_cap_usd"])
        if (stop or next_slot or info["request_sha256"] != spec["body_sha256"]
                or info["reserved_usd"] != str(hold) or info["approval_sha256"] != plan["approval_sha256"]):
            raise ValueError("Inconsistent slot reservation or order")
        rec = info.get("receipt")
        state = row["outcome"]
        if state in {"received","unconfirmed"} and rec is not None:
            issue = receipt_issue(rec, seen, hold)
            seen.add(rec["response_id"])
            if issue != info["issue"]:
                raise ValueError("Receipt reconciliation failed")
            if state == "unconfirmed":
                held += hold
                stop = "receipt_pending_local_review"
                state = "review_pending"
            elif issue:
                held += hold
                stop = issue
            else:
                known += Decimal(rec["cost_usd"])
        elif state in {"unconfirmed","uncertain"} and rec is None:
            held += hold
            stop = info.get("issue") or "unsettled_reservation"
        else:
            raise ValueError("Invalid journal state")
        result = dict(state=state, issue=info.get("issue"), started=info["started"],
                      finished=info.get("finished"), latency_ms=info.get("latency_ms"),
                      estimated_cost_usd=rec["cost_usd"] if rec else None,
                      input_tokens=rec["input_tokens"] if rec else None,
                      output_tokens=rec["output_tokens"] if rec else None,
                      disposition=(info.get("review") or {}).get("disposition"))
        if details:
            result.update(info)
        slots[key] = result
    if next_slot and not stop and known + held + Decimal(plan["contract"]["slots"][next_slot]["estimated_cap_usd"]) > pilot.BUDGET:
        stop = "budget_stop"
    return dict(slots=slots, attempts_or_reservations=len(rows), received=sum(s["state"] in {"received","review_pending"} for s in slots.values()),
                settled_estimated_usd=str(known), unresolved_hold_usd=str(held), stop=stop, next_slot=next_slot)


async def execute(db, plan, send):
    """Commit intent before network I/O; one writer, no database lock during inference."""
    while True:
        with db:
            db.execute("BEGIN IMMEDIATE")
            ledger = status(db, plan)
            key = ledger["next_slot"]
            if ledger["stop"] or key is None:
                return ledger
            body = plan["bodies"][key]
            spec = plan["contract"]["slots"][key]
            if digest(body) != spec["body_sha256"]:
                raise ValueError("Frozen body changed before dispatch")
            intent = dict(started=utc(), request_sha256=digest(body), approval_sha256=plan["approval_sha256"],
                          reserved_usd=spec["estimated_cap_usd"])
            if not batch.insert_reservation(db, key, len(pilot.SLOTS), intent=intent):
                raise ValueError("Slot has already been reserved")
        started = time.monotonic()
        try:
            rec = await send(body)
        except receipts.UnknownReceipt as exc:
            issue = str(exc) if str(exc) in {"unsupported_encoding","envelope_limit","unreadable_envelope",
                         "invalid_envelope","transport_or_timeout"} else "unknown_receipt"
            intent.update(issue=issue, finished=utc(), latency_ms=round(1000*(time.monotonic()-started)))
            with db:
                db.execute("UPDATE cases SET outcome='uncertain', result=? WHERE id=?", (json.dumps(intent),key))
            return status(db, plan)
        # Persist the evidence before parsing or rendering the model's answer.
        seen = {row[0] for row in db.execute("SELECT json_extract(result,'$.receipt.response_id') FROM cases WHERE outcome='received'")}
        issue = receipt_issue(rec, seen, Decimal(intent["reserved_usd"]))
        intent.update(issue=issue, receipt=rec, finished=utc(), latency_ms=round(1000*(time.monotonic()-started)))
        with db:
            db.execute("UPDATE cases SET result=? WHERE id=?", (json.dumps(intent, allow_nan=False),key))
        finish_review(db, plan, key, intent)


def finish_review(db, plan, key, intent):
    case, arm = key.split("/")
    controls = plan["contract"]["controls"][case]
    intent["review"] = pilot.review(plan["bodies"][key], intent["receipt"], controls, arm, intent["issue"])
    with db:
        db.execute("UPDATE cases SET result=?,outcome='received' WHERE id=? AND outcome='unconfirmed'",
                   (json.dumps(intent, allow_nan=False),key))


def recover_review(db, plan):
    # A crash after receipt persistence only needs local review. Never resend this slot.
    if status(db, plan)["stop"] != "receipt_pending_local_review":
        return
    for row in db.execute("SELECT id,result FROM cases WHERE outcome='unconfirmed'").fetchall():
        intent = json.loads(row["result"])
        if intent.get("receipt") is not None:
            finish_review(db, plan, row["id"], intent)


def run_live(path, plan, approval):
    batch.authorize(plan, approval, 4)
    private_root(path)
    with writer_lock(path/"invoker"), closing(open_journal(path, plan)) as db:
        recover_review(db, plan)
        ledger = status(db, plan)
        if ledger["stop"] or not ledger["next_slot"]:
            return ledger
        async def dispatch():
            key = receipts.operator_key()
            async with httpx.AsyncClient(timeout=httpx.Timeout(20, connect=3, write=3, pool=2),
                                         follow_redirects=False, trust_env=False) as client:
                return await execute(db, plan, lambda body: receipts.fetch(client, body, key))
        return asyncio.run(dispatch())


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="command", required=True)
    commands.add_parser("preview")
    commands.add_parser("init")
    commands.add_parser("status")
    commands.add_parser("results")
    commands.add_parser("run").add_argument("--approve", required=True, help="digest authorizing the entire noncommercial pilot")
    args = cli.parse_args(argv)
    plan = pilot.plan()
    try:
        if args.command == "preview":
            result = {k:v for k,v in plan.items() if k != "bodies"}
        elif args.command == "run":
            result = run_live(location(), plan, args.approve)
        else:
            with closing(open_journal(location(),plan,create=args.command=="init",readonly=args.command!="init")) as db:
                result = status(db,plan,details=args.command=="results")
    except (ValueError, OSError, sqlite3.Error) as exc:
        cli.exit(1, f"Pilot stopped ({type(exc).__name__}). Check the release, approval and private ledger.\n")
    print(json.dumps(result, ensure_ascii=True, allow_nan=False, indent=2))
    return int(bool(result.get("stop")))


if __name__ == "__main__":
    raise SystemExit(main())
