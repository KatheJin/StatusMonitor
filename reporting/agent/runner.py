"""Synchronous, cooperative offline loop. No workers, retries or live clients."""
from dataclasses import replace

from reporting.evidence_query import Error, Query, resolve
from .check import render, supported
from .tools import Stop, catalog, invoke, validate
from .types import (
    Clock, DecisionError, Finish, ModelProvider, Registry, RunBudget, RunResult, RunScope, ToolCall,
    TraceEvent, View, wire,
)


def units(size):
    """Simulated units only, including repeated history and tool schemas."""
    return (size + 5) // 6


class _Run:
    def __init__(self, run_id, scope, budget, clock, cancelled, sink):
        self.run_id, self.scope, self.budget = run_id, scope, budget
        self.clock, self.cancelled, self.sink = clock, cancelled, sink
        self.start = clock.now()
        self.end = self.start + budget.total_ms
        self.rounds = self.calls = self.spent = 0
        self.proposed = self.unsupported = 0
        self.observations = ()
        self.trace = []
        self.ids, self.seen = set(), set()
        self.action, self.permission = "start", "check"
        self.previous = (0, 0)

    def record(self, summary, ref="", error="", terminal=""):
        tokens, calls = self.previous
        event = TraceEvent(self.run_id, len(self.trace) + 1, self.rounds, self.action,
                           self.permission, summary, ref, self.clock.now() - self.start,
                           self.spent - tokens, self.calls - calls, error, terminal)
        self.previous = self.spent, self.calls
        self.trace.append(event)
        try:
            self.sink(event)
        except Exception:
            if not terminal:
                raise Stop("tool_error", "event_sink")

    def guard(self, deadline=None):
        if not self.scope.authority.valid():
            raise Stop("rejected", Error.DENIED.value)
        if self.cancelled():
            raise Stop("cancelled", "cancelled")
        if self.clock.now() >= self.end:
            raise Stop("timeout", "total_timeout")
        if deadline is not None and self.clock.now() >= deadline:
            raise Stop("timeout", "step_timeout")

    def timed(self, function, failure):
        deadline = min(self.end, self.clock.now() + self.budget.step_ms)

        def wait(ms):
            self.guard(deadline)
            if type(ms) is not int or ms < 0:
                raise Stop(failure, "invalid_delay")
            self.clock.wait(min(ms, deadline - self.clock.now()), self.cancelled)
            self.guard(deadline)

        self.guard(deadline)
        try:
            result = function(wait)
        except DecisionError as exc:
            self.guard(deadline)
            code = str(exc)
            if code not in ("invalid_action", "rate_limit", "provider_timeout", "transport"):
                code = "internal"
            raise Stop("timeout" if code == "provider_timeout" else failure, code) from None
        except Stop:
            self.guard(deadline)
            if failure == "model_error":
                raise Stop(failure, "internal") from None
            raise
        except Exception:
            self.guard(deadline)
            raise Stop(failure, "internal") from None
        self.guard(deadline)
        return result

    def decide(self, model, question, window, specs):
        b = self.budget
        if self.rounds >= b.rounds:
            raise Stop("exhausted", "round_cap")
        remaining = replace(b, rounds=b.rounds - self.rounds, calls=b.calls - self.calls,
                            total_ms=self.end - self.clock.now(), tokens=b.tokens - self.spent)
        view = View(question, specs, window, self.observations, remaining)
        size = len(wire(view))
        if size > b.view_bytes:
            raise Stop("exhausted", "view_bytes")
        reserve = units(b.proposal_bytes)
        if self.spent + units(size) + reserve > b.tokens:
            raise Stop("exhausted", "token_cap")
        self.spent += units(size) + reserve
        self.rounds += 1
        self.permission = "allow"
        proposal = self.timed(lambda wait: model.decide(view, wait), "model_error")
        self.permission = "deny"
        try:
            output = len(wire(proposal))
        except (TypeError, ValueError, RecursionError, OverflowError):
            raise Stop("rejected", "malformed") from None
        if output > b.proposal_bytes:
            raise Stop("rejected", "proposal_bytes")
        self.spent -= reserve - units(output)
        self.permission = "allow"
        self.record("proposed" if type(proposal) in (Finish, ToolCall) else "invalid")
        self.permission = "deny"
        return proposal

    def dispatch(self, call, specs, registry):
        self.action = "invalid"
        if type(call) is ToolCall and type(call.name) is str and any(
                s.name == call.name for s in specs):
            self.action = call.name
        request, signature = validate(call, specs, self.scope.authority.selected, self.ids, self.seen)
        self.authorize(call)
        if self.calls >= self.budget.calls:
            raise Stop("exhausted", "call_cap")
        self.guard()
        self.ids.add(call.call_id)
        self.seen.add(signature)
        self.calls += 1
        self.permission = "allow"
        item = self.timed(lambda wait: invoke(call, request, signature[1], self.scope,
                                             registry, wait, self.budget.observation_bytes),
                          "tool_error")
        self.observations += (item,)
        self.record(item.signal.status, item.signal.ref)

    def authorize(self, call):
        if self.scope.local:
            from .local import next_query
            if call.name != next_query(self.question, self.observations):
                raise Stop("rejected", "unnecessary_query")

    def finish(self, proposal):
        self.action = "finish"
        if type(proposal.claims) is not tuple:
            raise Stop("rejected", "malformed")
        self.proposed = len(proposal.claims)
        self.unsupported = sum(not supported(c, self.observations) for c in proposal.claims)
        self.guard()
        if self.unsupported:
            raise Stop("rejected", "unsupported")
        self.permission = "allow"
        return self.review(proposal)

    def review(self, proposal):
        if self.scope.local:
            from .local import review
            return review(self.question, self.observations, proposal)
        if not self.proposed or render(self.observations).finding == "insufficient":
            return "insufficient", "missing_evidence"
        return "success", "verified"

    def prepare(self, question, registry):
        window = resolve(self.scope.authority.selected, Query("sessions"))
        if self.scope.local:
            from .local import QUESTIONS
            if question not in QUESTIONS:
                raise Stop("rejected", "question")
            window = replace(window, origin=registry.reader.origin)
        return window, catalog(self.scope)

    def loop(self, question, model, registry):
        self.guard()
        if type(question) is not str or not question.strip():
            raise Stop("rejected", "question")
        if self.budget.step_ms == 0:
            raise Stop("timeout", "step_timeout")
        self.question = question
        window, specs = self.prepare(question, registry)
        while True:
            self.action, self.permission = "model", "check"
            self.guard()
            proposal = self.decide(model, question, window, specs)
            self.guard()
            if type(proposal) is Finish:
                return self.finish(proposal)
            self.dispatch(proposal, specs, registry)

    def complete(self, state, code):
        if not self.scope.authority.valid():
            state, code = "rejected", Error.DENIED.value
            self.observations = ()
        if state == "rejected":
            self.permission = "deny"
        if self.scope.local:
            from .local import report_for
            if state not in ("success", "insufficient"):
                self.observations = ()
            report = report_for(self.observations, state)
        else:
            report = render(self.observations)
            if state not in ("success", "insufficient"):
                # Retain verified facts for the offline audit, never a positive finding.
                report = replace(render(()), facts=report.facts)
        self.record("terminal", error="" if state == "success" else code, terminal=state)
        return RunResult(state, code, report, self.observations, tuple(self.trace), self.rounds,
                         self.calls, self.spent, self.clock.now() - self.start,
                         self.proposed, self.unsupported)

    def execute(self, question, model, registry):
        try:
            result = self.loop(question, model, registry)
        except Stop as stop:
            result = stop.state, stop.code
        except Exception:
            result = "model_error", "internal"
        return self.complete(*result)


def run(question: str, scope: RunScope, model: ModelProvider, registry: Registry, clock: Clock,
        *, cancelled=lambda: False, sink=lambda event: None, budget=RunBudget(), run_id=1):
    if type(run_id) is not int or not 0 <= run_id < 2**63:
        raise ValueError("invalid trace number")
    state = _Run(run_id, scope, budget, clock, cancelled, sink)
    return state.execute(question, model, registry)
