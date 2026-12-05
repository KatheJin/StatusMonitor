"""Single-writer sequential dispatch. Model quality has no influence on the next scheduled slot."""

import asyncio
from contextlib import closing
from datetime import datetime, timezone
from decimal import Decimal
import json
import time

import httpx

from dashboard.diagnostic_journal import private_root
from demo.ablation.prepare import CONTEXT, blob
from demo.ablation.requests import digest
from demo.ablation_primary import journal
from demo.ablation_primary.plan import RELEASE, REQUESTS, USD
from demo.ablation_v2 import protocol, receipts
from reporting.host_monitor import writer_lock


def utc():
    return datetime.now(timezone.utc).isoformat()


def disposition(db, number):
    status = journal.account(db)
    if status["stop"]:
        return status["stop"]
    if any(b.get("pending", 0) for b in status["batches"][: number - 1]):
        raise ValueError("Earlier frozen batch is unfinished")
    if not status["batches"][number - 1].get("pending", 0):
        return "batch_complete"
    return None


def receipt_issue(db, rec):
    if rec["model"] != protocol.MODEL:
        return "unexpected_or_missing_model"
    if (
        rec.get("rejection")
        or rec.get("error_code")
        or not 200 <= rec["http_status"] < 300
        or rec["server_status"] not in ("completed", "incomplete")
        or (rec["server_status"] == "incomplete" and not rec["incomplete_reason"])
        or not rec["response_id"]
        or not rec["usage_consistent"]
        or rec["cost_usd"] is None
        or Decimal(rec["cost_usd"]) > protocol.RESERVATION
        or rec["reasoning_tokens"] is None
        or not 0 <= rec["input_tokens"] <= CONTEXT
        or not 0 <= rec["output_tokens"] <= protocol.OUTPUT
    ):
        return "review_provider_receipt"
    if db.execute("SELECT 1 FROM calls WHERE response_id=?", (rec["response_id"],)).fetchone():
        return "duplicate_provider_receipt"
    return None


async def run_batch(db, plan, number, send):
    slots = plan.batch(number)
    for s in slots:
        # Reservation and budget check must be one durable transaction. No DB transaction during HTTP.
        with db:
            db.execute("BEGIN IMMEDIATE")
            stop = disposition(db, number)
            if stop:
                return stop
            state = db.execute("SELECT state FROM calls WHERE slot=?", (s["slot"],)).fetchone()[0]
            if state == "received":
                continue
            if state != "pending":
                raise ValueError("Existing reservation requires reconciliation")
            body = blob(plan.folder / "requests" / (s["slot"] + ".json"))
            if digest(body) != s["sha256"]:
                raise ValueError("Frozen body changed before reservation")
            db.execute(
                "UPDATE calls SET state='reserved', started=?, reserved_usd=? WHERE slot=?",
                (utc(), str(protocol.RESERVATION), s["slot"]),
            )
        start = time.monotonic()
        try:
            receipt = await send(body)
        except receipts.UnknownReceipt as exc:
            # Frozen transport only raises sanitized categories. Raw errors can contain secrets.
            category = str(exc)
            if category not in {
                "unsupported_encoding",
                "envelope_limit",
                "unreadable_envelope",
                "invalid_envelope",
                "transport_or_timeout",
            }:
                category = "unknown_receipt"
            with db:
                db.execute(
                    "UPDATE calls SET state='uncertain', issue=?, finished=?, latency_ms=? WHERE slot=?",
                    (category, utc(), round(1000 * (time.monotonic() - start)), s["slot"]),
                )
            return category
        # An abrupt exit anywhere before this commit leaves the durable hold in place.
        with db:
            issue = receipt_issue(db, receipt)
            db.execute(
                """UPDATE calls SET state='received', receipt=?, response_id=?, cost_usd=?, issue=?,
                          finished=?, latency_ms=? WHERE slot=?""",
                (
                    json.dumps(receipt, allow_nan=False),
                    receipt["response_id"],
                    None if issue else receipt["cost_usd"],
                    issue,
                    utc(),
                    round(1000 * (time.monotonic() - start)),
                    s["slot"],
                ),
            )
        if issue:
            return issue
    return "batch_complete"


def live(plan, number, approval, max_requests, max_usd):
    if approval != RELEASE or max_requests != REQUESTS or max_usd != USD:
        raise ValueError("Explicit approval must match the frozen release and cumulative limits")
    plan.batch(number)
    path = private_root(journal.location())

    async def invoke(db):
        key = receipts.operator_key()
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(20, connect=3, write=3, pool=2), trust_env=False, follow_redirects=False
        ) as client:
            return await run_batch(db, plan, number, lambda body: receipts.fetch(client, body, key))

    with writer_lock(path / "invoker"), closing(journal.connect(path, plan)) as db:
        result = disposition(db, number) or asyncio.run(invoke(db))
        return dict(batch=number, result=result, ledger=journal.account(db))
