"""Review-only CLI. The live entry is for a separately authorized, attended local session."""
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
from hashlib import sha256
import json
import os
from pathlib import Path
import sys
from time import time

from reporting.agent.types import RunBudget, wire
from .cases import case_for, fixture
from .cost import Closed, Ledger, WIRE_LIMIT, pricing, reviewed
from .protocol import DESCRIPTIONS, INSTRUCTIONS, schema

PILOT = ("complete-count", "gap-compound", "negative-compound", "minute-compound")
SOURCE = "STATUS_MONITOR_H5_KEY"
VALID_SECONDS = 900
MODULES = {
    "demo/model_eval": "__init__ _worker cases cost evaluate evidence fixtures host legacy legacy_cases "
                       "oracle pilot protocol questions scripts sdk sdk_checks",
    "demo/offline": "archive",
    "reporting": "evidence_query",
    "reporting/agent": "check local runner tools types",
    "desktop": "diagnosis diagnosis_read history_read quality_stats quality_schedule quality_diagnosis",
}


def plan():
    return dict(provider="OpenAI Responses", endpoint="https://api.openai.com/v1/responses",
                environment="isolated Windows Python 3.12, openai 2.54.0, httpx 0.28.1",
                credential_source=SOURCE, prices=pricing(), limits=asdict(RunBudget()),
                order=PILOT, exercises=[asdict(case_for(name)) for name in PILOT],
                questions=[case_for(name).question for name in PILOT],
                question_fields=["question", "start", "end"],
                observation_fields="ref start end step resolution lanes joint unknown failed focus matched "
                                   "limits periods gateway_seconds".split(),
                lane_fields="role planned reply timeout unreachable missing unavailable".split(),
                replay=["reasoning.encrypted_content", "function_call", "function_call_output"],
                instructions=INSTRUCTIONS, functions=[schema(n) for n in DESCRIPTIONS],
                store=False, parallel_tool_calls=False, retries=0, service_tier="default",
                tool_choice="required", wire_limit_bytes=WIRE_LIMIT, max_age_seconds=VALID_SECONDS,
                max_price_age_days=7)


def fingerprint():
    root = Path(__file__).resolve().parents[2]
    sources = {}
    for directory, names in MODULES.items():
        for name in names.split():
            relative = f"{directory}/{name}.py"
            contents = (root / relative).read_text(encoding="utf-8").encode()
            sources[relative] = sha256(contents).hexdigest()
    return sha256(wire(dict(plan=plan(), sources=sources))).hexdigest()


@dataclass(frozen=True)
class Approval:
    statement: str
    issued_utc: int


def validate(approval):
    if (type(approval) is not Approval or type(approval.statement) is not str
            or approval.statement != "Authorize one paid H5 batch " + fingerprint()
            or type(approval.issued_utc) is not int
            or not 0 <= time() - approval.issued_utc < VALID_SECONDS):
        raise Closed("not_authorized")
    reviewed(datetime.now(timezone.utc).date())
    if ("CI" in os.environ or "GITHUB_ACTIONS" in os.environ or sys.platform != "win32"
            or sys.version_info[:2] != (3, 12) or not sys.stdin or not sys.stdin.isatty()):
        raise Closed("environment")


def _attempt(name, token, secret, ledger, valid, cancelled, approval):
    from .sdk import _exercise
    boot = dict(mode="authorized_batch", approval=token, secret=secret)
    return _exercise(name, boot, ledger, valid, cancelled, lambda: None, approval=approval)


def run_batch(approval, *, current, cancelled, confirm=None):
    """Trusted caller must obtain an independent attended decision on this exact plan."""
    from .evaluate import summarize
    from .oracle import score, truth
    from .sdk import check_runtime

    validate(approval)
    token = fingerprint()
    expires = approval.issued_utc + VALID_SECONDS

    def valid():
        return current() is True and approval.issued_utc <= time() < expires

    def guard():
        if cancelled() is not False or not valid():
            raise Closed("revoked")

    guard()
    if not callable(confirm) or confirm(plan(), token) is not True:
        raise Closed("not_confirmed")
    validate(approval)
    guard()
    path = Path.home() / (".status-monitor-h5-" + token + ".jsonl")
    if path.exists():
        raise FileExistsError("already_started")
    check_runtime(guard)
    # Check temporary storage and SQLite independently of the actual one-shot journal.
    with fixture(PILOT[0]):
        guard()
    validate(approval)
    guard()
    secret = os.environ.get(SOURCE)
    if (type(secret) is not str or not 0 < len(secret) <= 4096
            or not secret.isascii() or not secret.isprintable() or " " in secret):
        raise Closed("credential_unavailable")
    validate(approval)
    guard()

    records = []
    stopped = None
    # Exclusive durable marker, including after interruption. Never delete or retry automatically.
    with path.open("xb") as journal:
        ledger = Ledger(journal=journal)
        for name in PILOT:
            try:
                validate(approval)
                guard()
                record = _attempt(name, token, secret, ledger, valid, cancelled, approval)
            except (Closed, OSError) as exc:
                stopped = str(exc) if isinstance(exc, Closed) else "local_error"
                break
            records.append((name, record))
            if ledger.pending or record["state"] not in ("success", "insufficient"):
                stopped = record["reason"]
                break
    # Score only after the actors have exited. Retain all attempted cases, including failures.
    rows = [dict(example=k, score=score(truth(case_for(k)), r), **r) for k, r in records]
    for row in rows:
        live = row["transport"] == "live"
        paired = (live and row["posts"] == len(row["usage"]) == len(row["steps"]) >= 2
                  and all(u["status"] == "estimated" for u in row["usage"])
                  and row["steps"][-1]["executed"] == "finish")
        # A cap or cancellation can prevent a locally prepared step from ever being sent.
        choices = [s for s in row["steps"][:row["posts"]] if live and len(s["investigations"]) >= 2]
        row["protocol_verified"] = paired
        row["verified_choices"] = [sum(paired and row["score"]["success"] and
                                       s["executed"] in s["investigations"] for s in choices), len(choices)]
    return dict(records=rows, attempted=len(rows), scheduled=len(PILOT), pending=ledger.pending,
                not_attempted=list(PILOT[len(rows):]), stopped=stopped,
                reservation_nano_usd=pricing()["ceiling"], reservations=len(ledger.entries),
                requests=sum(r["posts"] for r in rows),
                estimated_nano_usd=ledger.spent, bill=None, metrics=summarize(rows) if rows else None)


if __name__ == "__main__":
    print(json.dumps(dict(status="NOT AUTHORIZED", plan=plan(), digest=fingerprint()), indent=2))
