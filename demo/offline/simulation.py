"""Offline policies and version 1 fixtures. No scenario labels or answer keys in decisions."""
from dataclasses import dataclass, field

from reporting.agent.runner import run
from reporting.agent.types import Claim, Finish, Registry, Reply, RunScope, ToolCall
from reporting.evidence_query import facts
from .history import Host, Memory, scope, series


QUESTION = "刚才网页打不开"
PAST = "Review the selected history"
DRILL = {"gateway": "reply", "dns": "resolved", "http": "503",
         "knowledge": "review_timeline", "status": "available"}


@dataclass
class Virtual:
    tick: int = 0
    cancel_at: int | None = None
    stopped: bool = False
    actions: list = field(default_factory=list)

    def now(self):
        return self.tick

    def cancelled(self):
        return self.stopped or self.cancel_at is not None and self.tick >= self.cancel_at

    def wait(self, ms, cancelled):
        # Poll only the virtual clock. No wall-clock delay or background activity.
        for _ in range(ms):
            if cancelled():
                break
            self.tick += 1


def conclude(observations):
    claims = []
    for item in observations:
        if item.name == "knowledge":
            continue
        if item.evidence:
            # A few citations suffice. The presenter independently derives all values.
            selected = [f for f in facts(item.evidence) if f.role == "gateway"]
            claims.extend(Claim(item.call_id, f) for f in selected)
        else:
            claims.append(Claim(item.call_id, item.signal))
    return Finish(tuple(claims))


class Adaptive:
    def decide(self, view, wait):
        wait(20)
        known = {item.name: item.signal.status for item in view.observations}
        if "gateway" not in {s.name for s in view.tools}:
            if "history" not in known:
                return ToolCall("past", "history")
        elif "gateway" not in known:
            return ToolCall("local", "gateway")
        elif known["gateway"] == "reply":
            if "dns" not in known:
                return ToolCall("resolve", "dns")
            if known["dns"] == "resolved" and "http" not in known:
                return ToolCall("page", "http")
        return conclude(view.observations)


class Fixed:
    def decide(self, view, wait):
        wait(20)
        order = (("gateway", "dns", "http") if "gateway" in {s.name for s in view.tools}
                 else ("history", "events"))
        names = {s.name for s in view.tools}
        for name in order:
            if name in names and name not in {o.name for o in view.observations}:
                return ToolCall(name, name)
        return conclude(view.observations)


class Replay:
    def __init__(self, *actions, delay=20):
        self.actions = iter(actions)
        self.views = []
        self.delay = delay

    def decide(self, view, wait):
        self.views.append(view)
        wait(self.delay)
        action = next(self.actions)
        if isinstance(action, Exception):
            raise action
        return action(view) if callable(action) else action


def trial(*, model=None, drill=False, session=None, grant=None, host=None, clock=None,
          codes=None, delay=40, fault=None, question=None, **options):
    clock = clock or Virtual()
    host = host or Host(grant or scope())
    values = {**DRILL, **(codes or {})}

    def simulate(call, wait):
        clock.actions.append((clock.now(), call.name, clock.cancelled()))
        wait(delay)
        if fault:
            return fault(call)
        if call.name == "http" and values["dns"] != "resolved":
            return Reply(call.call_id, call.name, "unavailable")
        return Reply(call.call_id, call.name, values[call.name])

    class Reader:
        def read(self, *args):
            clock.actions.append((clock.now(), args[2], clock.cancelled()))
            return Memory((session or series(),)).read(*args)

    return run(question if question is not None else (QUESTION if drill else PAST),
               RunScope(host.bind(), drill), model or Adaptive(), Registry(Reader(), simulate, delay),
               clock, cancelled=clock.cancelled, **options)
