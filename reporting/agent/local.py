"""Fixed questions, minimized observations and a checked finish. No desktop or SDK imports."""
from dataclasses import dataclass
from time import monotonic_ns, sleep

from .tools import Stop
from .types import Claim, Finish, Observation, Report, ToolCall

QUESTIONS = ("count", "when", "coverage")


class WallClock:
    def now(self):
        return monotonic_ns() // 1_000_000

    def wait(self, ms, cancelled):
        end = self.now() + ms
        while not cancelled() and (left := end - self.now()) > 0:
            sleep(min(.01, left / 1000))


@dataclass(frozen=True, slots=True)
class Reading(Observation):
    """Only decisions need these hints. Detailed rows stay in the trusted host."""
    joint: int | None = None
    unknown: int = 0
    gateway_losses: int = 0
    focus: tuple[int, int] | None = None


def claims(items):
    return tuple(Claim(o.call_id, o.signal) for o in items)


def next_query(question, items):
    if not items:
        return "summary"
    last = items[-1]
    if question == "when" and not last.limits:
        if last.name == "summary" and (last.joint or last.gateway_losses):
            return "events"
        if last.name == "events" and last.focus:
            return "window"


class Rules:
    def decide(self, view, wait):
        wait(0)
        items = view.observations
        query = next_query(view.question, items)
        if query == "summary":
            return ToolCall("summary", "summary")
        if query == "events":
            return ToolCall("details", "events")
        if query == "window":
            a, b = items[-1].focus
            return ToolCall("context", "window", (("start", a), ("end", b)))
        return Finish(claims(items))


def review(question, items, proposal):
    """A provider may select references, never suppress a limitation or invent a time."""
    if not items or items[0].name != "summary" or proposal.claims != claims(items):
        raise Stop("rejected", "references")
    first = items[0]
    if any(i.limits for i in items):
        return "insufficient", "evidence_limit"
    if question == "when" and (first.joint or first.gateway_losses):
        if len(items) < 2 or items[1].name != "events":
            raise Stop("rejected", "missing_detail")
        if items[1].focus and (len(items) < 3 or items[2].name != "window"):
            raise Stop("rejected", "missing_context")
    return "success", "verified"


def report_for(items, state):
    limits = tuple(dict.fromkeys(code for item in items for code in item.limits))
    return Report(claims(items), state, (), limits + ("icmp_only", "outage_duration_unknown"),
                  limits, "compare_audio" if items else "review_timeline")
