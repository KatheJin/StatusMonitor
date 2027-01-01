"""One operator-launched, minimized 60-second check. No browser or HTTP service."""
from contextlib import closing
from threading import Event, Thread
from time import monotonic
import os
import sys

from dashboard.diagnostic_journal import private_root
from desktop.activity import active
from desktop.assistant_config import Link
from desktop.assistant_jobs import Jobs
from desktop.features import root
from desktop import monitor


def run():
    link = Link(root())
    spec = link.inspect()[2]
    if link.state(spec) not in ("ready", "online"):
        return 41
    ticket = spec["env"]["STATUS_MONITOR_BINDING"]
    directory = private_root(root() / "BackgroundChecks", allowed_files=monitor.FILES)
    with active(), closing(monitor.Monitor(directory / "series.db")) as owner:
        jobs = Jobs(owner, background=True, registered=lambda: link.valid(ticket))
        done = Event()

        def commands():
            try:
                # A daemon must not own the buffered stdin lock at interpreter shutdown.
                pending = b""
                while chunk := os.read(sys.stdin.fileno(), 64):
                    pending += chunk
                    while b"\n" in pending:
                        line, pending = pending.split(b"\n", 1)
                        if line.strip() not in (b"suspend", b"resume"):
                            return
                        jobs.disarm()
                        owner.power(line.strip().decode("ascii"))
                    if len(pending) > 16:
                        return
            finally:
                done.set()

        try:
            jobs.arm()
            jobs.listen(ticket)
            Thread(target=commands, daemon=True).start()
            end = monotonic() + 510
            last = ""
            while not done.wait(.25) and monotonic() < end:
                if not jobs.thread.is_alive() or not link.valid(ticket):
                    return 42
                with owner.lock:
                    view = jobs.view()
                    if not view["permit"] and not jobs.control.pair:
                        break
                    state = "ready" if view["permit"] else "checking" if view["checking"] else "ended"
                    if state != last:
                        print(state, flush=True)
                        last = state
        finally:
            jobs.close()
    return 0


if __name__ == "__main__":
    try:
        sys.exit(run())
    except Exception:
        sys.exit(43)
