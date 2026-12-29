"""Optional provider. The synchronous SDK runs in a short-lived, interruptible child."""
import json
import os
from pathlib import Path
from queue import Empty, Queue
import subprocess
import sys
import sysconfig
from threading import Thread
from time import perf_counter as monotonic

from reporting.agent.types import DecisionError, RunBudget, wire
from .cases import case_for
from .cost import Closed, Ledger
from .fixtures import MODES
from .host import NAMES, run
from .protocol import Conversation


class _Provider:
    def __init__(self, ledger, on_post):
        self.ledger = ledger
        self.on_post = on_post
        self.posts = 0
        self.waits = []
        self.offers = []
        self.error = None
        self.child = None
        self.thread = None
        self.inbox = Queue()
        self.outbox = Queue()
        self.conversation = Conversation()

    def pump(self):
        try:
            while (data := self.outbox.get()) is not None:
                self.child.stdin.write(data + b"\n")
                self.child.stdin.flush()
                while True:
                    line = self.child.stdout.readline(512 * 1024)
                    if not line.endswith(b"\n"):
                        raise EOFError
                    reply = json.loads(line)
                    self.inbox.put(reply)
                    if "prepared" in reply:
                        if self.outbox.get() != b"go":
                            return
                        self.child.stdin.write(b'{"proceed":true}\n')
                        self.child.stdin.flush()
                    elif "post" not in reply:
                        break
        except (ValueError, OSError, EOFError, RecursionError):
            self.inbox.put(dict(error="worker"))

    def open(self, boot, guard, approval=None):
        guard()
        allowed = ("SystemRoot", "TEMP", "TMP", "WINDIR", "PATH", "SYSTEMDRIVE")
        # A Windows venv executable can spawn a second process. Own the interpreter
        # that actually blocks in the SDK, and load only the chosen package directory.
        executable = sys._base_executable if os.name == "nt" else sys.executable
        worker = [str(Path(__file__).with_name("_worker.py")), sysconfig.get_path("purelib")]
        if approval is not None:
            from .pilot import validate
            validate(approval)
            worker = ["-c", "import sys; sys.path.insert(0, sys.argv[2]); "
                      "from demo.model_eval._worker import main; main(approved=True)",
                      sysconfig.get_path("purelib"), str(Path(__file__).resolve().parents[2])]
        self.child = subprocess.Popen(
            [executable, "-I", "-B", "-S", *worker],
            env={k: os.environ[k] for k in allowed if k in os.environ}, shell=False,
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        self.thread = Thread(target=self.pump, name="experiment-io")
        self.thread.start()
        self.outbox.put(wire(boot))
        if self.receive(guard) != {"ready": True, "pid": self.child.pid}:
            raise Closed("worker_identity")

    def receive(self, guard):
        while True:
            guard()
            try:
                message = self.inbox.get(timeout=.01)
            except Empty:
                continue
            if "prepared" in message:
                guard()
                self.outbox.put(b"go")
                continue
            if "post" in message:
                self.posts += 1
                self.on_post()
                continue
            guard()
            if "error" in message:
                raise Closed(message["error"])
            return message

    def decide(self, view, wait):
        try:
            payload = self.conversation.request(view)
            wait(0)
            self.ledger.reserve(payload)
            wait(0)
            self.outbox.put(wire(payload))
            start = monotonic()
            try:
                response = self.receive(lambda: wait(0))["response"]
            finally:
                self.waits.append(round((monotonic()-start)*1000, 3))
            wait(0)
            calls = [i.get("name") for i in (response.get("output") or [])
                     if type(i) is dict and i.get("type") == "function_call"]
            self.offers.append([name if name in NAMES else "invalid" for name in calls])
            self.ledger.settle(response)
            return self.conversation.accept(response)
        except Closed as exc:
            self.error = str(exc)
            raise DecisionError(self.error if self.error in ("rate_limit", "provider_timeout", "transport")
                                else "invalid_action") from None

    def close(self):
        self.outbox.put(None)
        if self.child:
            if self.child.poll() is None:
                self.child.kill()
            self.child.wait()
            if self.thread and self.thread.ident is not None:
                self.thread.join()
            self.child.stdin.close()
            self.child.stdout.close()
        self.conversation = None


def check_runtime(guard):
    """Check the pinned SDK and private pipe in offline mode without submitting a request."""
    provider = _Provider(None, None)
    deadline = monotonic() + RunBudget().total_ms/1000

    def check():
        guard()
        if monotonic() >= deadline:
            raise Closed("startup_timeout")

    try:
        provider.open({"mode": "ok"}, check)
    finally:
        provider.close()


def _exercise(name, boot, ledger, current, cancelled, on_post, *, approval=None):
    case_for(name)
    if boot["mode"] not in MODES:
        from .pilot import PILOT, validate
        validate(approval)
        if name not in PILOT or ledger.journal is None:
            raise Closed("not_authorized")
    ledger.start_question()
    first = len(ledger.entries)
    start = monotonic()
    budget = RunBudget()
    provider = _Provider(ledger, on_post)

    def remaining():
        return budget.total_ms - int((monotonic()-start)*1000)

    def guard():
        if cancelled():
            raise Closed("cancelled")
        if not current():
            raise Closed("revoked")
        if remaining() <= 0:
            raise Closed("total_timeout")

    try:
        try:
            provider.open(boot, guard, approval)
        finally:
            startup = round((monotonic()-start)*1000, 3)
        guard()
        record = run(name, provider, current=current, cancelled=cancelled, remaining_ms=remaining)
        if provider.error and record["state"] in ("timeout", "model_error"):
            record["reason"] = provider.error
    except (Closed, OSError) as exc:
        code = str(exc) if isinstance(exc, Closed) else "worker"
        status = {"total_timeout": "timeout", "cancelled": "cancelled", "revoked": "rejected"}
        record = dict(state=status.get(code, "model_error"), reason=code, proposals=[], executed=[],
                      blocked=[], steps=[], choice_opportunities=0, units=0, answer=None)
    finally:
        provider.close()
    if cancelled():
        record.update(state="cancelled", reason="cancelled", answer=None)
    elif not current():
        record.update(state="rejected", reason="revoked", answer=None)
    elif remaining() <= 0:
        record.update(state="timeout", reason="total_timeout", answer=None)
    steps = record["steps"]
    for step, delay in zip(steps, provider.waits):
        step["wait_ms"] = delay
    for step, calls in zip(steps, provider.offers):
        step["returned_names"] = calls
    if steps and not record["answer"]:
        steps[-1]["refusal"] = record["reason"]
        record["verified_refs"] = []
    timing = dict(startup=startup, tool=round(sum(s["tool_ms"] for s in steps), 3),
                  response_wait=round(sum(provider.waits), 3))
    record.update(ms=round((monotonic()-start)*1000, 2), posts=provider.posts, timing_ms=timing,
                  offered_calls=provider.offers,
                  usage=ledger.entries[first:], pending=ledger.pending, bill=None,
                  transport="injected" if boot["mode"] in MODES else "live")
    return record


def injected(name, mode="ok", *, current=lambda: True, cancelled=lambda: False, on_post=lambda: None,
             ledger=None):
    """No user-supplied URLs, credentials, paths, prompts, transports, prices or requests."""
    if type(mode) is not str or mode not in MODES:
        raise ValueError("not an offline fixture")
    return _exercise(name, {"mode": mode}, ledger or Ledger(), current, cancelled, on_post)
