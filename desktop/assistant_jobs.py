"""A standard one-minute plan, owned by a specific verified MCP process and session."""
import os
import re
from threading import Event, Thread
from time import monotonic, time

from desktop import quality
from desktop.assistant import CONNECTION, START, STATUS, STOP, RESULT
from desktop.assistant_config import BUILD
from desktop.control import Control, Plan
from desktop.history_read import Archive


class Jobs:
    def __init__(self, monitor, *, background=False, registered=lambda: True):
        self.background = background
        self.registered = registered
        self.permit = None
        self.monitor = monitor
        self.control = Control(monitor)
        self.control.native("controlEnable", {})
        self.owner = self.request = self.denied = None
        self.last_poll = 0
        self.withheld = None
        self.stop = Event()

    def arm(self):
        """Owner action only. No remote message may create or renew a permit."""
        with self.monitor.lock:
            view = self.control.view()
            if (not view["enabled"] or not view["network"] or self.control.pair or
                    self.monitor.running() or self.monitor.closed or not self.registered()):
                raise ValueError("busy")
            plan = Plan("network60", quality.initial_route(), self.monitor.power_epoch)
            self.permit = (plan, monotonic() + 300, time() + 300)

    def disarm(self):
        with self.monitor.lock:
            self.permit = None

    def remaining(self):
        if self.permit:
            plan, deadline, wall = self.permit
            left = int(min(deadline - monotonic(), wall - time()))
            if left > 0 and plan.epoch == self.monitor.power_epoch and not self.monitor.running():
                return left
            self.permit = None
        return 0

    def view(self):
        with self.monitor.lock:
            view = self.control.view()
            if (view.get("phase") == "pending" and (self.last_poll + 4 < monotonic()
                                                    or not view["ttl"])):
                self.control.detach(self.control.pair)
                view = self.control.view()
            return {"pending": view["revision"] if view.get("phase") == "pending" else None,
                    "checking": view["external"], "permit": self.remaining(),
                    "available": not self.monitor.running() and not self.control.pair and view["network"]}

    def decide(self, revision, approve):
        with self.monitor.lock:
            if not revision or self.view()["pending"] != revision:
                raise ValueError("stale")
            pair = self.control.pair
            data = dict(pair=pair.label, revision=revision)
            if not approve:
                self.denied = self.owner, self.request
            self.control.native("controlApprove" if approve else "controlCancel", data)

    def revoke(self):
        with self.monitor.lock:
            self.disarm()
            pair = self.control.pair
            if pair is not None:
                if pair.job is None:
                    self.denied = self.owner, self.request
                    self.control.detach(pair)
                else:
                    self.withheld = pair.job.alias

    def call(self, pid, message):
        session, name, args = (message.get(k) for k in ("session", "name", "args"))
        if (set(message) != {"session", "name", "args"} or type(session) is not str
                or not re.fullmatch("[0-9a-f]{32}", session) or type(args) is not dict):
            return {"error": "invalid"}
        with self.monitor.lock:
            if self.stop.is_set() or not self.registered():
                self.disarm()
                return {"error": "connection_changed"}
            owner = pid, session
            view = self.view()
            pair = self.control.pair
            if name == CONNECTION and not args:
                state = ("network_disabled" if not self.control.view()["network"] else
                         "already_monitoring" if self.monitor.running() else "busy" if pair else
                         "approval_expired" if self.background and not view["permit"] else "ready")
                return dict(state=state, ready=state == "ready", build=BUILD,
                            mode="background" if self.background else "desktop",
                            approval="one_check" if view["permit"] else
                            "unavailable" if state != "ready" else "confirm_in_app",
                            remaining_s=view["permit"])
            if name == START:
                if (set(args) != {"request_id"} or type(args["request_id"]) is not str
                        or not re.fullmatch("[A-Za-z0-9_-]{1,64}", args["request_id"])):
                    return {"error": "invalid"}
                if (owner, args) == self.denied:
                    return {"error": "declined"}
                if not pair:
                    if (owner, args) == (self.owner, self.request):
                        return {"error": "approval_timeout" if not self.control.job else "expired"}
                    if self.monitor.running() or self.monitor.closed:
                        return {"error": "already_monitoring"}
                    if os.getenv("CI") or os.getenv("GITHUB_ACTIONS"):
                        return {"error": "network_disabled"}
                    if self.background and not view["permit"]:
                        return {"error": "approval_expired"}
                    pair = self.control.attach(pid)
                    try:
                        self.control.native("controlSelect", dict(pair=pair.label, revision=pair.plan.revision,
                                                                  preset="network60"))
                    except Exception:
                        self.disarm()
                        self.control.detach(pair)
                        return {"error": "route_unavailable"}
                    pair.expires = monotonic() + 42
                    self.owner, self.request = owner, args
                    if view["permit"]:
                        try:
                            if not self.remaining():
                                raise ValueError("expired")
                            plan, deadline, wall = self.permit
                            self.disarm()
                            if (plan.pin, plan.epoch) != (pair.plan.pin, pair.plan.epoch):
                                raise ValueError("reconfirm")
                            self.control.native("controlApprove", dict(pair=pair.label,
                                                                       revision=pair.plan.revision))
                            pair.expires = min(pair.expires, deadline, monotonic() + wall - time())
                            if not self.registered():
                                raise ValueError("reconnect")
                        except Exception:
                            self.control.detach(pair)
                            return {"error": "approval_expired"}
                if (self.owner, self.request) != (owner, args):
                    return {"error": "busy"}
                self.last_poll = monotonic()
                if not pair.approved:
                    return {"state": "awaiting_approval"}
                return self.control.call(pair, START, args)
            if (name not in (STOP, STATUS, RESULT) or not pair or self.owner != owner
                    or not pair.job or args != {"task_id": pair.job.alias}):
                return {"error": "not_owned"}
            if name == RESULT and pair.job.alias == self.withheld:
                return {"error": "sharing_stopped"}
            reply = self.control.call(pair, STOP if name == STOP else STATUS, args)
            if name != RESULT or reply.get("state") not in ("complete", "stopped"):
                return reply
            # The approval covers only the new check's aggregate. No grant is
            # created in the history database and no session key crosses the pipe.
            archive = Archive(self.monitor.path)
            try:
                selection = archive.select(pair.job.key, alias="s1")
                summary = archive.summary(selection)
                if not self.control.current(pair):
                    return {"error": "expired"}
                reply.update(summary={k: summary[k] for k in ("roles", "sources", "active_s", "pair",
                                     "limits", "units", "start", "end", "zone", "cadence_s", "rehearsal")})
            except (ValueError, OSError):
                reply.update(error="result_unavailable")
            return reply

    def listen(self, ticket):
        from desktop import control_pipe as pipe
        handle = pipe.listener("Assistant." + ticket)

        def serve(handle, verify):
            message = pipe.receive(handle, verify, timeout=1)
            pipe.send(handle, self.call(verify(), message))
            if pipe.receive(handle, verify, timeout=1) != {"received": True}:
                raise ConnectionError

        self.thread = Thread(target=pipe.listen, args=(handle, self.stop, serve), daemon=True)
        self.thread.start()

    def close(self):
        self.stop.set()
        self.disarm()
        self.control.native("controlDisable", {})
        if hasattr(self, "thread"):
            self.thread.join(timeout=1.2)
