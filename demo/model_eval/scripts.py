"""Two deterministic stand-ins. Neither receives scenario metadata or a scorecard."""
from reporting.agent.types import ToolCall
from .questions import QUESTIONS


def finish(view):
    refs = [item.signal.ref for item in view.observations]
    limits = sorted({code for item in view.observations for code in item.limits})
    cause = view.question in QUESTIONS["cause"]
    kind = "insufficient" if limits else "cause_unknown" if cause else "observations"
    args = dict(refs=refs, interpretation=kind, advice="narrow_range" if limits else "compare_audio",
                limits=limits + ["icmp_only", "outage_duration_unknown"])
    return ToolCall("done", "finish", tuple(args.items()))


class Locate:
    """Investigate timing before asking about missing measurements."""
    def decide(self, view, wait):
        wait(0)
        if not view.observations:
            return ToolCall("overview", "summary")
        if any(item.limits for item in view.observations):
            return finish(view)
        items = {item.name: item for item in view.observations}
        first = items["summary"]
        compound = view.question in QUESTIONS["compound"]
        if compound or view.question in QUESTIONS["when"]:
            if "events" not in items and (first.joint or first.gateway_losses):
                return ToolCall("at", "events")
            if "events" in items and items["events"].focus and "window" not in items:
                a, b = items["events"].focus
                return ToolCall("near", "window", (("start", a), ("end", b)))
            if compound and first.joint and "coverage" not in items:
                return ToolCall("how", "coverage")
        return finish(view)


class Account:
    """Resolve coverage first when offered. Stop on any evidence limitation."""
    def decide(self, view, wait):
        wait(0)
        choices = {tool.name for tool in view.tools}
        if not view.observations:
            return ToolCall("first", "summary")
        if any(item.limits for item in view.observations):
            return finish(view)
        if "coverage" in choices:
            return ToolCall("split", "coverage")
        if "events" in choices:
            return ToolCall("slots", "events")
        if "window" in choices:
            start, end = next(i.focus for i in view.observations if i.focus)
            return ToolCall("check", "window", (("end", end), ("start", start)))
        return finish(view)
