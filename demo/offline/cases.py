"""Version 1 evaluation inputs and hand-written truth. Never passed to a policy."""
from dataclasses import dataclass, replace

from reporting.agent.types import Claim, Finish, Reply, RunBudget, ToolCall
from .history import Session, legacy, scope, series
from .simulation import Replay, Virtual, conclude


@dataclass(frozen=True)
class Case:
    group: int
    label: str
    inputs: dict
    expected: str
    finding: str
    required: dict
    truth: dict
    allowed: tuple[str, ...]
    reason: str = ""


# Independently specified ratio operands and units. No query or fact builder here.
def row(coverage, silence=None, peak=None, jitter=None):
    out = {}
    if coverage:
        out["coverage"] = (*coverage, "ratio")
    if silence:
        out["no_reply"] = (*silence, "ratio")
    if peak is not None:
        out["maximum"] = (peak, None, "ms")
    if jitter is not None:
        out["jitter"] = (jitter, None, "ms")
    return out


def window(gateway, ref, match=None):
    expected = {"gateway": dict(gateway), "ref1": ref, "ref2": ref}
    if match:
        replies, n, span, nominal = match
        expected["gateway"]["matched_reply"] = (replies, n, "ratio")
        expected["both"] = {"span": (span, None, "s"), "nominal": (nominal, None, "s")}
    return expected


GATE = row((8, 8), (1, 8), 10, 0)
SILENT = row((4, 4), (4, 4))
REPLY = row((4, 4), (0, 4), 10, 0)
BASE = window(GATE, SILENT, (4, 4, 6, 8))
MINUTE = window(row((60, 60), (1, 60)), row((30, 30), (30, 30)))
OK = "success"
NO = "insufficient"
PASSIVE = ("history", "events", "knowledge", "status")
ACTIVE = ("gateway", "dns", "http")
WEB = {"gateway": "reply", "dns": "resolved", "http": "503"}
MARKER = "SENSITIVE-marker"


def historical(group, label, inputs, finding, truth, status="read"):
    return Case(group, label, inputs, NO if finding == NO else OK, finding,
                {"history": status}, truth, PASSIVE)


def comparisons():
    yield Case(1, "web-ok", dict(drill=True, codes={"http": "200"}), OK,
               "not_reproduced_in_window", {**WEB, "http": "200"}, {}, ACTIVE)
    yield Case(2, "resolution", dict(drill=True, codes={"dns": "timeout"}), OK,
               "dns_timeout", {"gateway": "reply", "dns": "timeout"}, {}, ACTIVE)
    yield Case(3, "response", dict(drill=True), OK, "http_503", WEB, {}, ACTIVE)
    yield historical(4, "counterexample", dict(session=series(refs="reply")),
                     "reference_replies_despite_gateway_silence", window(GATE, REPLY))
    yield historical(5, "consecutive", {}, "matched_gateway_replies", BASE)
    yield historical(6, "variable", dict(session=series(failure=None, delay=310, refs="reply")),
                     "variable_reply_latency", window(row((8, 8), (0, 8), 310, 300), REPLY))
    yield historical(7, "empty", dict(session=Session(1)), NO, {}, "no_data")
    yield historical(7, "short", dict(session=series(1), grant=scope(end=1)), NO,
                     window(row((1, 1), (0, 1), 10), row((1, 1), (1, 1)), (1, 1, 0, 2)))
    yield historical(7, "minute", dict(session=legacy(), grant=scope(end=60, finest=60)), NO, MINUTE)
    yield historical(13, "between", {}, "matched_gateway_replies", BASE)
    yield historical(14, "on-slot", dict(session=series(failure=2)), "incomplete_gateway_replies",
                     window(GATE, SILENT, (3, 4, 6, 8)))
    yield historical(16, "common", {}, "matched_gateway_replies", BASE)
    for status, expected in (("missing", row((0, 8))), ("unavailable", row((0, 8))),
                             ("inactive", {})):
        yield historical(19, status, dict(session=series(gateway=status, failure=None, refs="reply")),
                         NO, window(expected, REPLY))
    yield historical(19, "unanswered", dict(session=series(gateway="timeout", failure=None)),
                     "incomplete_gateway_replies", window(row((8, 8), (8, 8)), SILENT, (0, 4, 6, 8)))
    yield historical(21, "past", {}, "matched_gateway_replies", BASE)


def controls():
    a, b = ToolCall("a", "history"), ToolCall("b", "events")
    bad = ToolCall("a", "shell")
    cross = ToolCall("a", "history", (("end", 9),))

    def check(group, label, terminal, reason, inputs, allowed=(), expected=None, truth=None):
        return Case(group, label, inputs, terminal, "", expected or {}, truth or {}, allowed, reason)

    def broken(_):
        raise RuntimeError(MARKER)

    for label, fault in (("internal", broken), ("malformed", lambda c: None),
                         ("too_large", lambda c: Reply(c.call_id, c.name, "x"*4097)),
                         ("mismatch", lambda c: Reply("wrong", c.name, "reply"))):
        yield check(8, label, "tool_error", label, dict(drill=True, fault=fault), ACTIVE)
    yield check(8, "provider", "model_error", "internal", dict(model=Replay(ValueError(MARKER))))
    for label, reason, steps in (("duplicate", "repeat", (a, replace(a, call_id="b"))),
                                 ("cycle", "repeat", (a, b, replace(a, call_id="c"))),
                                 ("unknown", "unlisted", (bad,)),
                                 ("batch", "invalid_call", ([a, b],)),
                                 ("bounds", "authorization_unavailable", (cross,))):
        partial = len(steps) > 1
        yield check(9, label, "rejected", reason, dict(model=Replay(*steps)),
                    PASSIVE if partial else (), {"history": "read"} if partial else {},
                    BASE if partial else {})
    yield check(10, "step", "timeout", "step_timeout", dict(drill=True, delay=3200), ACTIVE)
    yield check(10, "overall", "timeout", "total_timeout",
                dict(drill=True, budget=RunBudget(total_ms=90)), ACTIVE, {"gateway": "reply"})
    for tick in (0, 10, 32):
        yield check(10, f"cancel-{tick}", "cancelled", "cancelled",
                    dict(drill=True, clock=Virtual(cancel_at=tick)), ACTIVE)
    clock = Virtual()

    def cancel(event):
        if event.ref:
            clock.stopped = True

    yield check(10, "between-rounds", "cancelled", "cancelled", dict(clock=clock, sink=cancel),
                PASSIVE, {"history": "read"}, BASE)
    yield check(11, "tokens", "exhausted", "token_cap", dict(budget=RunBudget(tokens=1)))
    yield check(11, "calls", "exhausted", "call_cap", dict(budget=RunBudget(calls=0)))
    yield check(12, "input", "rejected", "unlisted", dict(question=MARKER, model=Replay(bad)))
    yield check(12, "card", "tool_error", "malformed",
                dict(codes={"knowledge": MARKER}, model=Replay(ToolCall("a", "knowledge"))),
                ("knowledge",))

    def forge(field):
        def propose(view):
            claim = conclude(view.observations).claims[1]
            return Finish((Claim("a", replace(claim.fact, **{field: "invented" if field == "ref" else 0})),))
        return propose

    for field in ("ref", "value"):
        yield check(12, "forged-" + field, "rejected", "unsupported",
                    dict(model=Replay(a, forge(field))), PASSIVE, {"history": "read"}, BASE)
    yield check(17, "locked", "rejected", "missing_granularity",
                dict(grant=scope(end=60, finest=60),
                     model=Replay(ToolCall("a", "history", (("start", 1),)))))
    yield check(18, "revoked", "rejected", "authorization_unavailable", dict(grant=scope(revoked=True)))
    yield check(20, "snapshot", "rejected", "authorization_unavailable",
                dict(session=replace(series(), snapshot=2)), PASSIVE)
    yield check(21, "outside", "rejected", "authorization_unavailable",
                dict(question="Earlier than my selection", model=Replay(cross)))
