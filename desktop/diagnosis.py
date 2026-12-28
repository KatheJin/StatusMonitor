"""One transient, cancellable archive question per native window. No external grants."""
import json
from math import isfinite
from secrets import randbits
from threading import Event, Lock, Thread
from time import monotonic, time

from desktop.diagnosis_read import Reader
from desktop.history_read import Archive, Budget, Unavailable, require
from reporting.agent.local import QUESTIONS, Rules, WallClock
from reporting.agent.runner import run
from reporting.agent.types import Registry, RunBudget, RunScope, wire

FIELDS = ("counts", "pairs", "events")
LIFETIME = 60


def selection(data):
    require(type(data) is dict and set(data) == {"key", "start", "end", "question"})
    require(data["question"] in QUESTIONS)
    a, b = data["start"], data["end"]
    require(all(type(t) in (int, float) and isfinite(t) for t in (a, b)))
    require(0 < b-a <= 31*86400, "narrow_window")
    return a, b


def failure(state, reason):
    return dict(state=state, reason=reason, facts=[])


def analyze(path, data, *, cancelled=lambda: False, current=lambda: True, sink=lambda event: None,
            provider=None, budget=RunBudget(), on_select=lambda s: None, started=None):
    """Time spent selecting the closed session is part of the overall deadline."""
    from dataclasses import replace
    start = monotonic() if started is None else started
    deadline = start+budget.total_ms/1000
    archive = Archive(path)
    try:
        interval = selection(data)
        selected = archive.select(data["key"], utc=interval, generation=randbits(63)+1,
                                  expires=time()+LIFETIME, fields=FIELDS, pinned=True,
                                  current=lambda: current() and not cancelled(),
                                  budget=Budget(min(start+budget.step_ms/1000, deadline), cancelled))
        on_select(selected)
        require(provider is None or selected.synthetic)
        reader = Reader(archive, selected, budget, cancelled, deadline)
        remaining = replace(budget, total_ms=max(0, int((deadline-monotonic())*1000)))
        result = run(data["question"], RunScope(selected.authority, local=True),
                     Rules() if provider is None else provider, Registry(reader), WallClock(),
                     cancelled=cancelled, sink=sink, budget=remaining)
        if cancelled():
            return failure("cancelled", "cancelled")
        if result.state not in ("success", "insufficient"):
            return failure(result.state, result.reason)
        archive.check(selected)
        if monotonic() >= deadline:
            return failure("timeout", "total_timeout")
        facts = [reader.facts[c.fact.ref] for c in result.report.facts]
        # A truncated event list cannot substantiate any exact run in the answer.
        if result.state == "insufficient":
            facts = [dict(row, joint=None, groups=[], gateway_events=[]) for row in facts]
        actions = [dict(action=e.action, ms=e.elapsed_ms) for e in result.trace if e.ref]
        response = dict(state=result.state, reason=result.reason, facts=facts, steps=actions,
                        calls=result.calls, rounds=result.rounds, units=result.simulated_tokens,
                        elapsed_ms=round((monotonic()-start)*1000), limits=result.report.limits,
                        next_step=result.report.next_step)
        require(len(wire(response)) < 24000)
        return response
    except Unavailable as exc:
        if cancelled():
            return failure("cancelled", "cancelled")
        if str(exc) == "read_timeout":
            return failure("timeout", "read_timeout")
        return failure("rejected", "selection_unavailable")
    except (ArithmeticError, TypeError, ValueError, LookupError, OSError):
        return failure("tool_error", "unavailable")


class Session:
    """The native pipe serializes commands. The worker only publishes to its own slot."""
    def __init__(self, path):
        self.path = path
        self.lock = Lock()
        self.active = None

    def start(self, token, data):
        selection(data)
        with self.lock:
            if self.active is not None:
                raise ValueError("busy")
            task = Task(self.path, data, token)
            self.active = task
            try:
                task.thread.start()
            except RuntimeError:
                self.active = None
                raise ValueError("unavailable") from None
            return dict(state="running", step="selection")

    def cancel(self, token=None):
        with self.lock:
            task = self.active
            if task and (token is None or task.token == token):
                task.stop.set()
                task.thread.join()
                self.active = None
            return failure("cancelled", "cancelled")

    def poll(self, token):
        with self.lock:
            task = self.active
            if not task or token != task.token:
                return failure("rejected", "stale")
            if task.thread.is_alive():
                return dict(state="running", step=task.step)
            self.active = None
            if task.answer["facts"]:
                try:
                    Archive(self.path).check(task.selected)
                    if monotonic()-task.started >= 15:
                        return failure("timeout", "total_timeout")
                except Unavailable:
                    return failure("rejected", "selection_changed")
            return task.answer


class Task:
    def __init__(self, path, data, token):
        self.token = token
        self.stop = Event()
        self.step = "selection"
        self.started = monotonic()
        self.answer = failure("tool_error", "unavailable")
        self.thread = Thread(target=self.work, args=(path, data), name="diagnosis", daemon=True)

    def progress(self, event):
        if event.ref:
            self.step = event.action

    def work(self, path, data):
        try:
            self.answer = analyze(path, data, cancelled=self.stop.is_set, sink=self.progress,
                                  on_select=lambda s: setattr(self, "selected", s), started=self.started)
        except Exception:
            # Never pass source paths, payloads or exception text through the bridge.
            self.answer = failure("tool_error", "unavailable")


def handle(runs, action, raw):
    import re
    require(runs.monitor is not None and type(raw) is str and len(raw) <= 512)
    data = json.loads(raw)
    require(type(data) is dict)
    token = data.pop("run", None)
    require(type(token) is str and re.fullmatch("[0-9a-f]{32}", token))
    if not getattr(runs, "diagnosis", None):
        runs.diagnosis = Session(runs.monitor.path)
    if action == "diagnosisStart":
        return runs.diagnosis.start(token, data)
    require(not data)
    if action == "diagnosisCancel":
        return runs.diagnosis.cancel(token)
    require(action == "diagnosisPoll")
    return runs.diagnosis.poll(token)
