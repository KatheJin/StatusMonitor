"""An experiment-only policy on the shared Agent Loop. No path, prompt or grant arguments."""
from dataclasses import replace
import re
from secrets import randbits
from time import monotonic, perf_counter

from desktop.diagnosis import FIELDS, analyze
from desktop.history_read import Archive, Budget, Unavailable
from reporting.agent.local import WallClock, claims
from reporting.agent.runner import _Run
from reporting.agent.tools import Stop, catalog
from reporting.agent.types import Finish, Registry, RunBudget, RunScope, ToolCall, ToolSpec, wire
from reporting.evidence_query import ROLES, Window

from .cases import case_for, fixture
from .evidence import ExperimentReader, public_row
from .questions import INTENT

NAMES = ("summary", "events", "window", "coverage", "finish")
END = ToolSpec("finish", ("refs", "limits", "interpretation", "advice"))


def check(ok, code):
    if not ok:
        raise Stop("rejected", code)


def arguments(call, keys):
    check(type(call.args) is tuple and len(call.args) == len(keys), "bad_args")
    pairs = {}
    for entry in call.args:
        check(type(entry) is tuple and len(entry) == 2 and type(entry[0]) is str, "bad_args")
        k, value = entry
        check(k in keys and k not in pairs, "bad_args")
        pairs[k] = value
    return pairs


def exact(values, expected, code):
    check(type(values) is list and all(type(v) is str for v in values)
          and len(values) == len(expected) and set(values) == set(expected), code)


class Experiment(_Run):
    def guard(self, deadline=None):
        super().guard(deadline)
        try:
            self.reader.archive.check(self.reader.selected)
        except Unavailable:
            raise Stop("rejected", "selection_changed") from None

    def prepare(self, question, registry):
        s = self.reader.selected
        g = s.grant
        check(self.scope.authority is s.authority and s.synthetic and s.seal and not s.rehearsal
              and registry.reader is self.reader and g.fields == FIELDS and g.roles == ROLES
              and g.finest == 1 and self.scope.local and not self.scope.rehearsal, "source")
        self.intent = INTENT[question]
        specs = catalog(self.scope) + (ToolSpec("coverage"),)
        return Window("selection", 0, g.end-g.start, ROLES, 1, 0, "relative", ""), specs

    def available(self, catalog):
        if not self.observations:
            return (ToolSpec("summary"),)
        tools = [END]
        seen = {item.name: item for item in self.observations}
        first = seen["summary"]
        if self.intent in ("when", "compound") and not any(o.limits for o in seen.values()):
            if "events" not in seen and (first.joint or first.gateway_losses):
                tools.append(ToolSpec("events"))
            if "events" in seen and seen["events"].focus and "window" not in seen:
                tools.append(ToolSpec("window", ("start", "end")))
            failures = sum(c.timeout + c.unreachable for c in first.lanes)
            if self.intent == "compound" and first.joint and failures <= 32 and "coverage" not in seen:
                tools.append(ToolSpec("coverage"))
        return tuple(t for t in tools if t in catalog or t == END or t.name == "coverage")

    def decide(self, model, question, window, specs):
        allowed = self.available(specs)
        # Local audit only. Neither the grading rule nor the expected path enters View.
        actions = [t.name for t in allowed if t != END and self.calls < self.budget.calls]
        self.steps.append(dict(offered=[t.name for t in allowed], investigations=actions,
                               can_finish=END in allowed and not self.missing(),
                               proposal=None, executed=None, refusal=None, refs=[], tool_ms=0))
        proposal = super().decide(model, question, window, allowed)
        self.guard()
        self.permission = "deny"
        valid = type(proposal) is ToolCall and type(proposal.name) is str
        self.proposals.append(proposal.name if valid and proposal.name in NAMES else "invalid")
        self.steps[-1]["proposal"] = self.proposals[-1]
        check(valid, "proposal")
        check(type(proposal.call_id) is str and re.fullmatch("[a-zA-Z0-9_-]{1,32}", proposal.call_id)
              and proposal.call_id not in self.ids, "invalid_call")
        check(any(t.name == proposal.name for t in self.available(specs)), "unlisted")
        if proposal.name == "finish":
            self.action = "finish"
            self.decision = arguments(proposal, END.parameters)
            exact(self.decision["refs"], [i.signal.ref for i in self.observations], "references")
            self.cited = ["e"+str(list(self.reader.links).index(ref)+1) for ref in self.decision["refs"]]
            return Finish(claims(self.observations))
        if proposal.name == "window":
            args = arguments(proposal, ("start", "end"))
            bounds = (args["start"], args["end"])
            check(all(type(v) is int for v in bounds) and
                  bounds == next(i.focus for i in self.observations if i.name == "events"), "unverified_window")
            # Model offsets -> session slots exactly once. Reader independently verifies its own focus.
            left = self.scope.authority.selected.start
            return replace(proposal, args=tuple((k, v+left) for k, v in args.items()))
        return proposal

    def authorize(self, call):
        self.guard()
        check(any(t.name == call.name and t != END for t in self.available(catalog(self.scope))), "unlisted")

    def dispatch(self, call, specs, registry):
        start = perf_counter()
        try:
            super().dispatch(call, specs, registry)
        finally:
            self.steps[-1]["tool_ms"] = round(1000*(perf_counter()-start), 3)

    def missing(self):
        """Could a correctly formed finish with all current references pass?"""
        items = {o.name: o for o in self.observations}
        if "summary" not in items:
            return "references"
        first = items["summary"]
        if not first.limits and self.intent in ("compound", "when") and (first.joint or first.gateway_losses):
            if "events" not in items:
                return "missing_detail"
            detail = items["events"]
            if detail.focus and "window" not in items:
                return "missing_context"
            if self.intent == "compound" and first.joint and not detail.limits and "coverage" not in items:
                return "missing_coverage"
        return None

    def review(self, proposal):
        check(proposal.claims == claims(self.observations), "references")
        missing = self.missing()
        check(not missing, missing)
        gaps = {k for item in self.observations for k in item.limits}
        decision = self.decision
        exact(decision["limits"], gaps | {"icmp_only", "outage_duration_unknown"}, "limits")
        kind = "insufficient" if gaps else "cause_unknown" if self.intent == "cause" else "observations"
        check(type(decision["interpretation"]) is str and decision["interpretation"] == kind, "interpretation")
        check(type(decision["advice"]) is str and decision["advice"] ==
              ("narrow_range" if gaps else "compare_audio"), "advice")
        return ("insufficient", "evidence_limit") if gaps else ("success", "verified")


def local(name):
    """Exercise the unchanged desktop path for shared prompts only."""
    c = case_for(name)
    if c.intent not in ("count", "when", "coverage"):
        raise ValueError("unsupported baseline intent")
    with fixture(name) as (path, inputs):
        a = analyze(path, dict(inputs, question=c.intent))
    steps = [step["action"] for step in a.get("steps", ())]
    visible = None
    if a["facts"]:
        visible = dict(facts={r["query"]: public_row(r, a["state"]) for r in a["facts"]},
                       interpretation="insufficient" if a["state"] == "insufficient" else "observations",
                       limits=list(a["limits"]), advice=a["next_step"])
    return dict(state=a["state"], reason=a["reason"], proposals=steps + (["finish"] if visible else []),
                executed=steps, blocked=[], answer=visible, ms=a.get("elapsed_ms", 0), units=a.get("units", 0))


def run(name, provider, *, current=lambda: True, cancelled=lambda: False, budget=RunBudget(), remaining_ms=None):
    c = case_for(name)
    defaults = RunBudget()
    if type(budget) is not RunBudget or any(getattr(budget, k) > getattr(defaults, k)
                                            for k in RunBudget.__slots__):
        raise ValueError("budget may only be reduced")
    with fixture(name) as (path, inputs):
        start = monotonic()
        if remaining_ms is not None:
            budget = replace(budget, total_ms=max(0, min(budget.total_ms, remaining_ms())))
        archive = Archive(path)
        deadline = start + budget.total_ms/1000
        proposals, executed, blocked, audit, steps = [], [], [], [], []
        answer = None
        units = 0
        try:
            s = archive.select(inputs["key"], utc=(inputs["start"], inputs["end"]),
                               generation=randbits(63)+1, fields=FIELDS, current=current, pinned=True,
                               budget=Budget(min(deadline, start + budget.step_ms/1000), cancelled))
            reader = ExperimentReader(archive, s, budget, cancelled, deadline)
            reader.links = {}
            reader.audit = audit
            remaining = replace(budget, total_ms=max(0, int((deadline-monotonic())*1000)))
            state = Experiment(1, RunScope(s.authority, local=True), remaining, WallClock(),
                               cancelled, lambda event: None)
            state.reader, state.proposals = reader, proposals
            state.steps = steps
            outcome = state.execute(c.question, provider, Registry(reader))
            units = outcome.simulated_tokens
            status, reason = outcome.state, outcome.reason
            executed = [event["tool"] for event in audit]
            if status in ("success", "insufficient"):
                state.guard()
                answer = reader.answer(outcome, state.decision)
                check(len(wire(answer)) < 24000, "answer_bytes")
                state.guard()
            elif status == "rejected" and len(proposals) > len(executed):
                blocked.append(proposals[-1])
        except Stop as exc:
            status, reason = exc.state, exc.code
            answer = None
        except Unavailable as exc:
            status, reason = ("timeout", "read_timeout") if str(exc) == "read_timeout" else ("rejected", "archive")
            answer = None
        if cancelled():
            status, reason, answer = "cancelled", "cancelled", None
        elif not current():
            status, reason, answer = "rejected", "revoked", None
        for step, event in zip(steps, audit):
            step.update(executed=event["tool"], refs=[event["ref"]])
        if answer:
            steps[-1].update(executed="finish", refs=state.cited)
        elif steps:
            steps[-1]["refusal"] = reason
        return dict(state=status, reason=reason, proposals=proposals, blocked=blocked, executed=executed,
                    steps=steps, choice_opportunities=sum(len(s["investigations"]) >= 2 for s in steps),
                    evidence=audit, verified_refs=state.cited if answer else [],
                    answer=answer, ms=round(1000*(monotonic()-start), 2), units=units)
