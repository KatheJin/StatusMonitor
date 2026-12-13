"""Run with python -B -m scripts.measure_desktop_series. Windows, numeric loopback only."""
import ctypes as c
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
import time

from desktop.monitor import Monitor


def exercise():
    with TemporaryDirectory() as temp:
        path = Path(temp) / "series.db"
        sampler = Monitor(path)
        before = path.stat().st_size
        started, cpu = time.monotonic(), time.process_time()
        sampler.start(dict(scope="loopback", seconds=60, cadence=10, target="", budget=12, consent=True))
        sampler.thread.join(72)
        sampler.close()
        seconds = time.monotonic() - started
        used = time.process_time() - cpu
        counters = (c.c_size_t * 16)()
        process = c.c_void_p(-1)
        if not c.windll.psapi.GetProcessMemoryInfo(process, c.byref(counters), c.sizeof(counters)):
            raise OSError("process counters")
        db = sqlite3.connect(path)
        try:
            state, spent = db.execute("SELECT state, spent FROM sessions").fetchone()
            data = [json.loads(row[0]) for row in db.execute("SELECT data FROM points WHERE kind='sample'")]
        finally:
            db.close()
        heads = sum(d["network"].get("status") == 200 for d in data)
        print("DESKTOP_SERIES", json.dumps(dict(seconds=round(seconds, 2), cpu_seconds=round(used, 3),
            cpu_one_core_pct=round(100 * used / seconds, 2), peak_working_set=counters[1],
            db_bytes=path.stat().st_size, growth=path.stat().st_size - before, samples=len(data),
            valid={k: sum(s["values"][k] is not None for s in data) for k in data[0]["values"]} if data else {},
            attempts_reserved=spent, loopback_200=heads, replies=sum(d["network"].get("echo") == "reply"
            for d in data), public_requests=0, state=state)))
        assert state == "complete" and len(data) == 6 and spent == 12 and heads == 6
        assert any(s["values"]["cpu"] is not None for s in data)
        assert all(s["values"]["available_memory"] is not None for s in data)


if __name__ == "__main__":
    exercise()
