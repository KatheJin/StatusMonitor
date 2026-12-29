"""Upper bounds in integer billionths of USD. No token approximation can authorize spend."""
from dataclasses import asdict, dataclass
from datetime import date
import os

from reporting.agent.types import wire

MODEL = "gpt-5.4-mini-2026-03-17"
SOURCE = "https://developers.openai.com/api/docs/models/gpt-5.4-mini"
CHECKED = "2026-12-28"  # UTC
CONTEXT, MAX_OUTPUT = 400_000, 2_048
INPUT_RATE, OUTPUT_RATE = 750, 4_500
UPPER = CONTEXT * INPUT_RATE + MAX_OUTPUT * OUTPUT_RATE
WIRE_LIMIT = 96 * 1024


class Closed(Exception):
    """Only local codes are allowed."""


@dataclass(frozen=True)
class Caps:
    request: int = 310_000_000
    question: int = 400_000_000
    batch: int = 600_000_000
    per_question: int = 6
    total: int = 36


def pricing():
    return dict(model=MODEL, source=SOURCE, checked_utc=CHECKED, context=CONTEXT,
                output_cap=MAX_OUTPUT, input_rate=INPUT_RATE, output_rate=OUTPUT_RATE,
                units="USD x 1e-9", ceiling=UPPER, caps=asdict(Caps()))


def reviewed(day):
    if not 0 <= (day - date.fromisoformat(CHECKED)).days <= 7:
        raise Closed("recheck_price")


def usage_cost(usage):
    if type(usage) is not dict:
        raise Closed("usage_unknown")
    i, o, total = (usage.get(k) for k in ("input_tokens", "output_tokens", "total_tokens"))
    if (any(type(n) is not int for n in (i, o, total)) or i <= 0 or not 0 <= o <= MAX_OUTPUT
            or total != i + o or total > CONTEXT):
        raise Closed("usage_unknown")
    # Charge the whole input at the uncached rate, including replay. Reasoning is in output.
    return i * INPUT_RATE + o * OUTPUT_RATE


class Ledger:
    """One owner, no concurrent offers. A durable live journal is exclusive and never resumed."""
    def __init__(self, caps=Caps(), *, journal=None):
        if any(type(n) is not int or not 0 < n <= getattr(Caps(), k) for k, n in asdict(caps).items()):
            raise Closed("invalid_cap")
        self.caps = caps
        self.journal = journal
        self.entries = []
        self.spent = self.pending = 0
        self.start_question()

    def start_question(self):
        if self.pending:
            raise Closed("unresolved")
        self.subtotal = self.calls = 0

    def persist(self):
        if self.journal is not None:
            self.journal.write(wire(self.entries[-1]) + b"\n")
            self.journal.flush()
            os.fsync(self.journal.fileno())

    def reserve(self, payload):
        if self.pending:
            raise Closed("unresolved")
        if (payload.get("model") != MODEL or payload.get("service_tier") != "default"
                or payload.get("max_output_tokens") != MAX_OUTPUT or
                (MODEL, CONTEXT, MAX_OUTPUT, INPUT_RATE, OUTPUT_RATE) !=
                ("gpt-5.4-mini-2026-03-17", 400_000, 2_048, 750, 4_500)):
            raise Closed("price_unknown")
        size = len(wire(payload))
        if size > WIRE_LIMIT:
            raise Closed("context_bytes")
        cap = self.caps
        if (len(self.entries) >= cap.total or self.calls >= cap.per_question or UPPER > cap.request
                or self.subtotal + UPPER > cap.question or self.spent + UPPER > cap.batch):
            raise Closed("budget")
        self.pending = UPPER
        self.calls += 1
        self.entries.append(dict(request=len(self.entries)+1, turn=self.calls, bytes=size,
                                 input_bytes=len(wire(payload["input"])), tool_bytes=len(wire(payload["tools"])),
                                 reserve=UPPER, status="pending"))
        self.persist()

    def settle(self, response):
        if not self.pending:
            raise Closed("unsolicited")
        if response.get("model") != MODEL or response.get("service_tier") != "default":
            raise Closed("price_unknown")
        usage = response.get("usage")
        cost = usage_cost(usage)
        self.entries[-1].update(status="estimated", estimate=cost, input_tokens=usage["input_tokens"],
                                output_tokens=usage["output_tokens"])
        self.persist()
        self.pending = 0
        self.subtotal += cost
        self.spent += cost
