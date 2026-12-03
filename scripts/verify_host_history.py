"""Bounded Windows acceptance using a disposable archive and a loopback HTTP fixture."""
from contextlib import closing
from datetime import datetime, timezone
import json
from pathlib import Path
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time

import httpx

from demo.incidents.fixture import local_experiment
from reporting.correlation import anchors, correlate
from reporting.evidence import Scope
from reporting.host_history import read_history


def now():
    return datetime.now(timezone.utc)


def verify(folder):
    path = folder / "history.db"
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    start = now()
    with httpx.Client(trust_env=False, timeout=3) as client, local_experiment(folder/"events.jsonl") as (fixture, url):
        with subprocess.Popen([sys.executable, "-m", "reporting.host_monitor", "--history", str(path),
                               "--samples", "8", "--interval", "2", "--metrics-port", str(port)]) as worker:
            try:
                deadline = time.monotonic()+35
                while time.monotonic() < deadline and worker.poll() is None:
                    try:
                        scrape = client.get(f"http://127.0.0.1:{port}/metrics").raise_for_status().text
                        if 'metric="rx"' in scrape and 'metric="cpu"' in scrape:
                            break
                    except httpx.TransportError:
                        pass
                    time.sleep(.25)
                else:
                    raise RuntimeError("No valid CPU and physical receive-rate sample.")
                fixture.switch("spike")
                began = time.monotonic()
                code = client.get(url).status_code
                elapsed = (time.monotonic()-began)*1000
                event = now()
                # A point-in-time measurement of the Python writer and its bounded native sampler.
                command = (f"$ids = @({worker.pid}); $level = $ids; "
                           "while ($level) { $level = @(foreach ($parent in $level) { "
                           "Get-CimInstance Win32_Process -Filter \"ParentProcessId=$parent\" | "
                           "Select-Object -ExpandProperty ProcessId }) ; $ids += $level }; "
                           "Get-Process -Id $ids | Select-Object ProcessName,CPU,WorkingSet64 | ConvertTo-Json -Compress")
                proc = json.loads(subprocess.check_output(["powershell.exe", "-NoProfile", "-Command", command],
                                                          timeout=10))
                if worker.wait(timeout=60):
                    raise RuntimeError("Collector failed.")
            finally:
                if worker.poll() is None:
                    worker.terminate()
    end = now()
    scope = Scope(1, 1, start, end)
    row = dict(id=1, checked_at=event, is_up=code==200, status_code=code, response_time_ms=elapsed,
               error_category=None, prediction=None)
    evidence = dict(scope=dict(start=start.isoformat(), end=end.isoformat(), snapshot_at=end.isoformat()),
                    anchors=anchors(scope, [row], None, []))
    records, coverage = read_history(path, evidence)
    result = correlate(evidence, records, "local")
    slow, = result["timeline"]
    aligned = {result["evidence"][ref]["metric"] for ref in slow["aligned"]}
    if (coverage["samples"] != 8 or slow["kind"] != "slow_success" or "cpu" not in aligned or
            any("limitation" not in candidate for candidate in slow["candidates"])):
        raise RuntimeError("Historical alignment failed.")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        saved, = db.execute("SELECT count(*) FROM signals").fetchone()
    return dict(http_status=code, response_ms=round(elapsed), samples=coverage["samples"],
                internal_gaps=coverage["internal_gaps"], aligned_metrics=sorted(aligned),
                stored_rows=saved, archive_bytes=path.stat().st_size,
                wall_seconds=round((end-start).total_seconds(),2), process_snapshot=proc)


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="sm-history-") as tmp:
        print(json.dumps(verify(Path(tmp)), indent=2))
