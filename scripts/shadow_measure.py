"""Run on stdin inside the CPU/memory-limited AI container in an isolated benchmark."""
import json
import os
from statistics import quantiles
from threading import Event
import time
from unittest.mock import patch

from shadow import store, worker
from shadow.scoring import load_model


def distribution(samples):
    cuts = quantiles(sorted(samples), n=100, method="inclusive")
    return dict(n=len(samples), p50=round(cuts[49], 4), p95=round(cuts[94], 4), p99=round(cuts[98], 4))


def measure():
    import resource  # Linux container cgroup workload; report helpers also run on Windows.
    samples = {key: [] for key in ("window_read_ms", "feature_ms", "write_ms", "score_ms")}
    def timed(fn, key):
        def measured(*args):
            started = time.perf_counter()
            value = fn(*args)
            samples[key].append((time.perf_counter()-started)*1000)
            return value
        return measured
    model = load_model("fixed", "v1", ".", "")
    metrics = worker.Metrics()
    with store.connect() as db:
        store.verify_boundary(db)
        # The benchmark role still has only production worker capabilities.
        if not os.environ.get("SHADOW_BENCHMARK") == "isolated-synthetic":
            raise ValueError("Missing benchmark opt-in.")
        backlog = store.backlog(db, model)["backlog"]
        count = int(os.environ["SHADOW_BENCH_COUNT"])
        if not 32 <= count <= 4096 or backlog != count:
            raise ValueError("Unexpected synthetic workload.")
        conn_cpu = time.process_time()
        start = time.perf_counter()
        with patch.object(store,"read_window",timed(store.read_window,"window_read_ms")), \
                patch.object(store,"persist",timed(store.persist,"write_ms")), \
                patch.object(worker,"extract_at",timed(worker.extract_at,"feature_ms")):
            original = worker.predict
            def predict(*args):
                result = original(*args)
                if result.latency_ms is not None:
                    samples["score_ms"].append(result.latency_ms)
                return result
            with patch.object(worker,"predict",predict):
                for done in range(0, count, 16):
                    expected = min(16, count-done)
                    attempts = worker.cycle(db, model, metrics, Event(), batch=expected)
                    if attempts != expected:
                        raise RuntimeError("Incomplete replay batch.")
                    if done+attempts<count:
                        time.sleep(.1)  # The actual full-batch throttle.
        elapsed = time.perf_counter()-start
        remaining = store.backlog(db, model)["backlog"]
        if remaining or metrics.registry.get_sample_value("statusmonitor_ai_prediction_failures_total"):
            raise RuntimeError("Benchmark did not drain.")
        return dict(seconds=round(elapsed,3), per_second=round(count/elapsed,2),
                    cpu_seconds=round(time.process_time()-conn_cpu,3),
                    peak_rss_mib=round(resource.getrusage(resource.RUSAGE_SELF).ru_maxrss/1024,1),
                    backlog=[backlog,remaining], **{k:distribution(v) for k,v in samples.items()})


if __name__ == "__main__":
    print(json.dumps(measure()))
