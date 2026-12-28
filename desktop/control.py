"""Window-owned one-shot approvals. Only native commands may enable, select or grant."""
from dataclasses import dataclass, field
import math
import os
import re
from secrets import token_hex
from time import monotonic

from desktop import quality

DURATIONS = {"loopback": 60, "network60": 60, "network900": 900}
REFERENCES = ("1.1.1.1", "8.8.8.8")


def options(preset):
    local = preset == "loopback"
    return dict(scope="quality", seconds=DURATIONS[preset], cadence=1 if local else 2,
                hostStep=5, budget=180 if local else 7200, consent=True, refs=[] if local else list(REFERENCES),
                label="", custom="", site="", https=False)


@dataclass(frozen=True)
class Plan:
    preset: str
    pin: tuple
    epoch: int
    revision: str = field(default_factory=lambda: token_hex(12))

    def check(self, monitor):
        if self.preset != "loopback" and (
                monitor.power_epoch != self.epoch or quality.initial_route() != self.pin):
            raise ValueError("reconfirm")


@dataclass
class Job:
    seconds: int
    expires: float
    alias: str = field(default_factory=lambda: token_hex(16))
    key: str = ""
    worker: object = None
    started: float = 0
    finished: float | None = None
    cutoff: float | None = None
    reason: str = ""

    def finish(self, state, error, stop):
        self.finished = monotonic()
        self.cutoff = self.finished if stop is None else stop
        self.reason = error or state
        if self.reason not in ("complete", "stopped", "storage", "reconfirm", "clock"):
            self.reason = "interrupted"

    def status(self, monitor):
        now = monotonic()
        cutoff = self.cutoff if self.finished is not None else monitor.stop.requested
        elapsed = min(self.seconds, max(0, (cutoff if cutoff is not None else now) - self.started))
        if self.finished is not None:
            state = self.reason if self.reason in ("complete", "stopped") else "failed"
        elif monitor.stop.is_set():
            state = "stopping"
        else:
            state = "draining" if elapsed >= self.seconds else "running"
        return dict(task_id=self.alias, state=state, elapsed_seconds=int(elapsed),
                    duration_seconds=self.seconds, remaining_seconds=max(0, math.ceil(self.started+self.seconds-now))
                    if self.finished is None else 0, progress=int(100*elapsed/self.seconds), reason=self.reason)


class Pair:
    def __init__(self, pid, epoch):
        self.pid, self.label = pid, token_hex(6)
        self.plan = Plan("loopback", quality.REHEARSAL, epoch)
        self.expires = monotonic() + 90
        self.approved = False
        self.request = None
        self.job = None

    def valid_until(self):
        if self.job is None:
            return self.expires
        if self.job.finished is None:
            return float("inf")
        return self.job.finished + 120


class Control:
    def __init__(self, monitor):
        self.monitor = monitor
        self.enabled = False
        self.pair = self.job = None
        self.notice = ""

    def expire(self):
        if self.pair and monotonic() >= self.pair.valid_until():
            self.pair = None
            self.notice = "expired"

    def attach(self, pid):
        with self.monitor.lock:
            self.expire()
            if (not self.enabled or self.pair or self.monitor.closed
                    or self.job and self.job.finished is None):
                raise PermissionError
            self.pair = Pair(pid, self.monitor.power_epoch)
            self.job = None
            self.notice = ""
            return self.pair

    def current(self, pair):
        with self.monitor.lock:
            self.expire()
            return self.enabled and self.pair is pair and pair is not None and not self.monitor.closed

    def detach(self, pair):
        with self.monitor.lock:
            if self.pair is pair:
                self.pair = None
                self.notice = "disconnected"

    def view(self):
        with self.monitor.lock:
            self.expire()
            p = self.pair
            active = self.job is not None and self.job.finished is None
            value = dict(enabled=self.enabled, external=self.enabled and active, notice=self.notice,
                         network=not bool(os.getenv("CI") or os.getenv("GITHUB_ACTIONS")))
            if p:
                plan = p.plan
                value.update(pair=p.label, pid=p.pid, revision=plan.revision, preset=plan.preset,
                             phase="used" if p.request else "approved" if p.approved else "pending",
                             ttl=max(0, math.ceil(p.expires-monotonic())))
                if plan.preset != "loopback":
                    value.update(gateway=plan.pin[1], refs=list(REFERENCES))
            if self.job and self.monitor.external is self.job:
                value["state"] = self.job.status(self.monitor)["state"]
            return value

    def native(self, action, data):
        with self.monitor.lock:
            self.expire()
            if action == "controlEnable" and not data and not self.monitor.closed:
                self.enabled = True
                self.notice = ""
            elif action == "controlDisable" and not data:
                self.enabled = False
                self.pair = None
                self.notice = ""
                if self.job and self.job.finished is None:
                    self.monitor.request_stop(self.job)
            elif action != "controlView":
                p = self.pair
                if not p or data.get("pair") != p.label or data.get("revision") != p.plan.revision or p.request:
                    raise ValueError("stale")
                if action == "controlCancel":
                    self.pair = None
                    self.notice = "cancelled"
                elif action == "controlSelect" and not p.approved:
                    preset = data["preset"]
                    if preset not in DURATIONS or preset != "loopback" and not self.view()["network"]:
                        raise ValueError("preset")
                    pin = quality.REHEARSAL if preset == "loopback" else quality.initial_route()
                    p.plan = Plan(preset, pin, self.monitor.power_epoch)
                elif action == "controlApprove" and not p.approved:
                    try:
                        p.plan.check(self.monitor)
                        if not self.current(p) or self.monitor.running():
                            raise ValueError("busy")
                    except Exception:
                        self.detach(p)
                        raise
                    p.approved = True
                    p.expires = monotonic() + 30
                else:
                    raise ValueError("invalid")
            return self.view()

    def call(self, pair, name, args):
        with self.monitor.lock:
            if not self.current(pair) or not pair.approved:
                return {"error": "approval_required"}
            if type(args) is not dict:
                return {"error": "invalid"}
            if name == "start_monitoring":
                return self._start(pair, args)
            if (name not in ("get_monitoring_status", "stop_monitoring") or pair.job is None
                    or args != {"task_id": pair.job.alias}):
                return {"error": "not_owned"}
            if name == "stop_monitoring":
                self.monitor.request_stop(pair.job)
            return pair.job.status(self.monitor)

    def _start(self, pair, args):
        request = args.get("request_id")
        if (not isinstance(request, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", request)
                or set(args)-{"request_id", "preset"}):
            return {"error": "invalid"}
        if pair.request is not None:
            if args != pair.request:
                return {"error": "conflict"}
            return pair.job.status(self.monitor) if pair.job else {"error": "consumed"}
        plan = pair.plan
        if args.get("preset", plan.preset) != plan.preset:
            return {"error": "wrong_plan"}
        # Consume before any fallible side effect, under the same RLock as manual starts.
        pair.request = args.copy()
        try:
            plan.check(self.monitor)
            if not self.current(pair):
                return {"error": "consumed"}
            job = Job(DURATIONS[plan.preset], pair.expires)
            self.monitor.start(options(plan.preset), owner=job, expected_pin=plan.pin)
        except Exception:
            return {"error": "consumed"}
        pair.job = self.job = job
        return job.status(self.monitor)
