"""Local HTTP fault fixture. The incident demo uses its existing file control."""
import argparse
from contextlib import contextmanager
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
from threading import Lock, Thread
import time
from uuid import uuid4


# Delay is applied before headers. The checker times out after five seconds.
MODES = {
    "healthy": (0., 200, 1),
    "slow": (0.4, 200, 1),
    "spike": (0.9, 200, 1),
    "intermittent": (0., 503, 2),
    "timeout": (5.5, 200, 1),
}


class Handler(BaseHTTPRequestHandler):
    timeout = 10

    def do_GET(self):
        status = 200 if self.path == "/ready" else self.server.status_for_request()
        body = json.dumps({"healthy": status == 200}).encode()
        try:
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # A timeout closes the client before the fixture finishes sending.

    def log_message(self, *args):
        pass


class Experiment:
    def __init__(self, output):
        self.output = output
        self.lock = Lock()
        self.run_id = uuid4().hex
        self.mode = None
        self.phase = self.requests = self.total = 0

    def _record(self, action):
        delay, status, every = MODES[self.mode]
        entry = dict(run_id=self.run_id, phase=self.phase, mode=self.mode, action=action,
                     utc=datetime.now(timezone.utc).isoformat(), request_offset=self.total,
                     delay_seconds=delay, status=status, every_nth=every, first_only=self.mode == "spike")
        self.output.write(json.dumps(entry) + "\n")
        self.output.flush()

    def switch(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown local stimulus.")
        with self.lock:
            if self.mode is not None:
                self._record("end")
            self.mode = mode
            self.requests = 0
            self.phase += 1
            self._record("start")

    def finish(self):
        with self.lock:
            if self.mode is not None:
                self._record("end")
                self.mode = None

    def status_for_request(self):
        with self.lock:
            if self.mode is None:
                raise RuntimeError("Select a stimulus before probing.")
            self.requests += 1
            self.total += 1
            delay, status, every = MODES[self.mode]
            if (self.mode == "spike" and self.requests > 1) or self.requests % every:
                return 200
            spike = self.mode == "spike"
            if spike:
                # The armed phase may outlast the actual one-request injection.
                evidence = dict(run_id=self.run_id, phase=self.phase, mode=self.mode,
                                request_offset=self.total-1, delay_seconds=delay)
                self._impulse("spike_start", evidence)
        if delay:
            time.sleep(delay)
        if spike:
            with self.lock:
                self._impulse("spike_end", evidence)
        return status

    def _impulse(self, action, evidence):
        self.output.write(json.dumps(dict(**evidence, action=action,
                                          utc=datetime.now(timezone.utc).isoformat())) + "\n")
        self.output.flush()


@contextmanager
def local_experiment(ledger: Path):
    # Exclusive creation prevents overwriting a previous independent event ledger.
    with ledger.open("x", encoding="utf-8") as out, ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
        experiment = Experiment(out)
        server.daemon_threads = False  # finish outstanding delay evidence before closing the ledger
        server.status_for_request = experiment.status_for_request
        experiment.switch("healthy")
        listener = Thread(target=server.serve_forever, daemon=True)
        listener.start()
        try:
            yield experiment, f"http://127.0.0.1:{server.server_port}/health"
        finally:
            server.shutdown()
            listener.join()
            server.server_close()
            experiment.finish()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--experiment-log", type=Path)
    parser.add_argument("--phase-seconds", type=int, default=180)
    args = parser.parse_args()
    if args.experiment_log:
        if args.phase_seconds <= 0:
            parser.error("phase duration must be positive")
        with local_experiment(args.experiment_log) as (experiment, url):
            print(url, flush=True)
            for mode in ("healthy", "slow", "spike", "intermittent", "timeout", "healthy"):
                experiment.switch(mode)
                time.sleep(args.phase_seconds)
        return
    with ThreadingHTTPServer(("0.0.0.0", 8080), Handler) as server:
        server.status_for_request = lambda: 200 if Path("/fixture/mode").read_text().strip() == "healthy" else 503
        server.serve_forever()


if __name__ == "__main__":
    main()
