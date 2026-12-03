"""Independent, opt-in shadow scoring with a verified database boundary."""
import argparse
from dataclasses import replace
from datetime import datetime, timezone
import json
import logging
import os
import signal
from threading import Event
import time

from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, start_http_server
import psycopg

from ml.features import extract_at
from shadow import store
from shadow.deployment import settings
from shadow.scoring import Outcome, evidence, load_model, predict


def log_event(event, **fields):
    logging.getLogger("shadow").info(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(), event=event, **fields),
                                               allow_nan=False))


class Metrics:
    def __init__(self):
        self.registry = CollectorRegistry()
        def gauge(name, doc):
            return Gauge("statusmonitor_ai_"+name, doc, registry=self.registry)
        def counter(name, doc):
            return Counter("statusmonitor_ai_"+name, doc, registry=self.registry)
        self.ready = gauge("model_ready", "One when the configured scorer loaded successfully.")
        self.backlog = gauge("backlog", "Eligible committed anchors awaiting a terminal result.")
        self.lag = gauge("consumer_lag_seconds", "Age of the oldest pending finite event timestamp.")
        self.last_poll = gauge("last_poll_timestamp_seconds", "Unix time of last successful backlog query.")
        self.attempts = counter("prediction_attempts", "Anchor attempts including retries and skipped inputs.")
        self.success = counter("prediction_success", "Committed normal or anomalous scores.")
        self.failures = counter("prediction_failures", "Committed retryable failed attempts.")
        self.anomalies = counter("anomaly_predictions", "Committed anomalous scores.")
        self.skips = Counter("statusmonitor_ai_skipped_predictions", "Terminal inputs without a score.",
                             ["status"], registry=self.registry)
        self.db_errors = counter("database_errors", "Database connection, read or commit failures.")
        self.duration = Histogram("statusmonitor_ai_inference_duration_seconds", "In-process scorer call duration.",
                                  buckets=(.00001,.00005,.0001,.0005,.001,.005,.01,.05,.25,1.,5.),
                                  registry=self.registry)
        self.backlog.set(float("nan"))
        self.lag.set(float("nan"))
        self.next_sample = 0.

    def committed(self, result):
        if result.retry:
            self.failures.inc()
        elif result.anomaly is None:
            self.skips.labels(result.status).inc()
        else:
            self.success.inc()
            if result.anomaly:
                self.anomalies.inc()


def cycle(conn, model, metrics, stop, *, batch=64, context_limit=4096):
    """One bounded pass. Share the batch across pending series; isolate retryable heads."""
    if not 1 <= batch <= 512 or not 1 <= context_limit <= 65536:
        raise ValueError("Invalid batch or context bound.")
    metrics.ready.set(int(model.scorer is not None))
    pending = store.pending(conn, model, batch)
    attempts = 0
    # Round-robin prevents an old series monopolizing this batch.
    while pending and attempts < batch and not stop.is_set():
        remaining = []
        for stream in pending:
            if attempts >= batch or stop.is_set():
                break
            item = store.read_window(conn, stream, context_limit)
            if item is None:
                continue
            anchor, members = item
            attempts += 1
            metrics.attempts.inc()
            if len(members) > context_limit:
                result = Outcome("temporary_failure", "context_limit")
                proof = dict(anchor_us=anchor.us, context_limit=context_limit)
            else:
                feature = extract_at(anchor, members)
                proof = evidence(feature, [c.id for c in members], model)
                result = predict(model, feature)
            if result.latency_ms is not None:
                metrics.duration.observe(result.latency_ms/1000)
            if store.persist(conn, stream, model, anchor, result, proof):
                metrics.committed(result)
                log_event("prediction", monitor_id=anchor.monitor_id, revision=stream.revision, anchor_id=anchor.id,
                          scorer=model.name, model_version=model.version, status=result.status, error=result.category)
                if not result.retry:
                    remaining.append(replace(stream, last_id=anchor.id, failures=0))
        pending = remaining
    if time.monotonic() >= metrics.next_sample:
        sample = store.backlog(conn, model)
        metrics.backlog.set(sample["backlog"])
        metrics.lag.set(sample["lag"])
        metrics.last_poll.set_to_current_time()
        metrics.next_sample = time.monotonic() + 10
    return attempts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once", action="store_true", help="Process at most one batch, then exit.")
    parser.add_argument("--batch", type=int, default=64)
    parser.add_argument("--context-limit", type=int, default=4096)
    args = parser.parse_args()
    settings()  # Reject unauthorized scorers and modes before loading or opening a socket.
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    stop = Event()
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: stop.set())
    metrics = Metrics()
    server, thread = start_http_server(int(os.getenv("SHADOW_METRICS_PORT", "8002")), registry=metrics.registry)
    model = None
    conn = None
    db_failures = load_failures = 0
    next_load = 0
    try:
        while not stop.is_set():
            if model is None or (model.scorer is None and time.monotonic() >= next_load):
                model = load_model(os.getenv("SHADOW_SCORER", "fixed"), os.getenv("SHADOW_VERSION", "v1"),
                                   os.getenv("SHADOW_MODEL_DIR", "/models"), os.getenv("SHADOW_SHA256", ""))
                metrics.ready.set(int(model.scorer is not None))
                log_event("model_load", scorer=model.name, version=model.version, error=model.category,
                          ready=model.scorer is not None, evidence_track=model.evidence_track, quality_approved=False)
                load_failures += 1
                next_load = time.monotonic()+min(60, 2**min(load_failures, 6))
            try:
                if conn is None:
                    conn = store.connect()
                    store.verify_boundary(conn)
                attempts = cycle(conn, model, metrics, stop, batch=args.batch, context_limit=args.context_limit)
                db_failures = 0
                wait = 0.1 if attempts == args.batch else 2
            except psycopg.Error:
                if conn is not None:
                    conn.close()
                    conn = None
                metrics.db_errors.inc()
                metrics.backlog.set(float("nan"))
                metrics.lag.set(float("nan"))
                metrics.next_sample = 0.
                log_event("database_failure", error="database_unavailable_or_transaction_failed")
                wait = min(60, 2**min(db_failures, 6))
                db_failures += 1
                if args.once:
                    return 2
            if args.once:
                failures = metrics.registry.get_sample_value("statusmonitor_ai_prediction_failures_total")
                return 0 if model.scorer is not None and not failures else 2
            stop.wait(wait)
    finally:
        if conn is not None:
            conn.close()
        server.shutdown()
        server.server_close()
        thread.join()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
