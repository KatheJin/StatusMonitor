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
from .cases import case_for
from .cost import Closed, Ledger, pricing, reviewed
from .protocol import DESCRIPTIONS, INSTRUCTIONS, schema

PILOT = ("complete-count", "complete-when", "gap-when", "negative-when", "minute-when", "gap-compound")
SOURCE = "STATUS_MONITOR_H5_KEY"


def plan():
    return dict(provider="OpenAI Responses", endpoint="https://api.openai.com/v1/responses",
                environment="isolated Windows Python 3.12, openai 2.54.0, httpx 0.28.1",
                credential_source=SOURCE, prices=pricing(), limits=asdict(RunBudget()),
                exercises=[asdict(case_for(name)) for name in PILOT],
                questions=[case_for(name).question for name in PILOT],
                instructions=INSTRUCTIONS, functions=[schema(n) for n in DESCRIPTIONS],
                store=False, parallel=False, retries=0, tier="default", max_age_seconds=900)


def fingerprint():
    h = sha256(wire(plan()))
    for path in sorted(Path(__file__).parent.glob("*.py")):
        h.update(path.name.encode())
        h.update(path.read_text(encoding="utf-8").encode())
    return h.hexdigest()


@dataclass(frozen=True)
class Approval:
    statement: str
    issued_utc: int


def validate(approval):
    if (type(approval) is not Approval or type(approval.statement) is not str
            or approval.statement != "Authorize one paid H5 batch " + fingerprint()
            or type(approval.issued_utc) is not int
            or not 0 <= time() - approval.issued_utc < 900):
        raise Closed("not_authorized")
    reviewed(datetime.now(timezone.utc).date())
    if ("CI" in os.environ or "GITHUB_ACTIONS" in os.environ or sys.platform != "win32"
            or sys.version_info[:2] != (3, 12) or not sys.stdin.isatty()):
        raise Closed("environment")


def run_batch(approval, *, current, cancelled):
    """Trusted operator only. No argument selects a model, price, archive or prompt."""
    from .evaluate import summarize
    from .oracle import score, truth
    from .sdk import _exercise

    validate(approval)
    token = fingerprint()
    expires = approval.issued_utc + 900

    def valid():
        return current() and approval.issued_utc <= time() < expires

    if cancelled() or not valid():
        raise Closed("revoked")
    records = []
    # Exclusive durable marker, including after interruption. Never delete or retry automatically.
    path = Path.home() / (".status-monitor-h5-" + token + ".jsonl")
    with path.open("xb") as journal:
        ledger = Ledger(journal=journal)
        for name in PILOT:
            if cancelled() or not valid() or ledger.pending:
                break
            validate(approval)
            secret = os.environ.get(SOURCE)
            if not secret:
                raise Closed("credential_unavailable")
            boot = dict(mode="authorized_batch", approval=token, secret=secret)
            record = _exercise(name, boot, ledger, valid, cancelled, lambda: None, approval=approval)
            records.append((name, record))
            if record["state"] not in ("success", "insufficient"):
                break
    # Score only after the actors have exited. Retain all attempted cases, including failures.
    rows = [dict(example=k, score=score(truth(case_for(k)), r), **r) for k, r in records]
    return dict(records=rows, attempted=len(rows), scheduled=len(PILOT), pending=ledger.pending,
                estimated_nano_usd=ledger.spent, bill=None, metrics=summarize(rows) if rows else None)


if __name__ == "__main__":
    print(json.dumps(dict(status="NOT AUTHORIZED", plan=plan(), digest=fingerprint()), indent=2))
