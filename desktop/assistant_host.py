"""Native-only registration, progress and one-click approvals."""
import os
from pathlib import Path

from desktop.assistant_config import Link
from desktop.assistant_jobs import Jobs
from desktop.assistant_turn import Turn
from desktop.history_read import Archive
from desktop.history_share import Store


class Host:
    def __init__(self, runs):
        self.runs = runs
        self.link = Link(runs.path.parent.parent, practice=os.getenv("STATUS_MONITOR_PRACTICE") == "1")
        self.jobs = self.ticket = self.turn = None
        self.cache = None

    def inspect(self):
        from desktop.assistant_config import safe_local
        safe_local(self.link.config)
        try:
            info = self.link.config.stat()
            stamp = info.st_mtime_ns, info.st_size, info.st_ino
        except FileNotFoundError:
            stamp = None
        if not self.cache or self.cache[0] != stamp:
            self.cache = stamp, self.link.inspect()[2]
        return self.cache[1]

    def close(self):
        if self.turn:
            self.turn.cancel()
        if self.jobs:
            self.jobs.close()
        self.jobs = self.ticket = self.turn = None

    def sync(self, spec, state):
        ticket = spec["env"]["STATUS_MONITOR_BINDING"] if state in ("ready", "online") else None
        if ticket != self.ticket:
            self.close()
        if self.jobs and not self.jobs.thread.is_alive():
            self.jobs.close()
            self.jobs = None
        if ticket and self.runs.monitor and not self.jobs:
            jobs = Jobs(self.runs.monitor, registered=lambda: self.link.valid(ticket))
            try:
                jobs.listen(ticket)
            except OSError:
                jobs.close()
            else:
                self.jobs = jobs
        self.ticket = ticket

    def activate(self):
        spec = self.inspect()
        self.sync(spec, self.link.state(spec))

    def permissions(self):
        # Check grant metadata only. Avoid hashing the archive on every UI refresh.
        if not self.runs.monitor:
            return None
        try:
            return len(Store(self.runs.path, Archive(self.runs.monitor.path)).grants())
        except (ValueError, OSError):
            return None

    def command(self, action, data):
        if type(data) is not dict:
            raise ValueError("invalid")
        if action in ("assistantConnect", "assistantDisconnect"):
            self.link.update(action == "assistantConnect")
            self.cache = None
        spec = self.inspect()
        state = self.link.state(spec)
        # Only repair a missing managed runtime. Never steal a working registration
        # from another portable copy. Explicit reconnect can switch copies.
        if (action == "assistantView" and state == "repair"
                and not Path(spec["command"]).is_file()):
            spec = self.link.update(True)
            self.cache = None
            state = self.link.state(spec)
        self.sync(spec, state)
        if action == "assistantAnalyze":
            if not self.ticket or not self.runs.monitor or self.turn and self.turn.state == "analyzing":
                raise ValueError("not ready")
            alias = data["alias"]
            store = Store(self.runs.path, Archive(self.runs.monitor.path))
            if not any(window["alias"] == alias for window in store.list()):
                raise ValueError("unshared")
            self.turn = Turn(self.link.marker.parent / "Empty")
            self.turn.start(spec, data["language"], alias)
        if action == "assistantCancel" and self.turn:
            self.turn.cancel()
        if action in ("assistantApprove", "assistantDecline") and self.jobs:
            self.jobs.decide(data["revision"], action == "assistantApprove")
        if action in ("assistantArm", "assistantDisarm"):
            if not self.jobs or data:
                raise ValueError("not ready")
            if action == "assistantArm":
                self.jobs.arm()
            else:
                self.jobs.disarm()
        return dict(connection=state, shared=self.permissions(), control=bool(self.jobs),
                    **(self.jobs.view() if self.jobs else {}),
                    **(self.turn.view() if self.turn else {"phase": "idle"}))
