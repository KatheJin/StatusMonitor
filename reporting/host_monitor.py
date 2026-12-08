"""Collect Windows host evidence in a separate foreground process. Stop with Ctrl+C."""
import argparse
from contextlib import closing, contextmanager
import os
from pathlib import Path
import sqlite3
import subprocess
import sys
from threading import Event, Timer
import time

from prometheus_client import CollectorRegistry, start_http_server
from prometheus_client.core import GaugeMetricFamily

from reporting.host import convert
from reporting.host_history import DEFAULT_DAYS, DEFAULT_ROWS, ROOT, append, default_path, open_writer
from reporting.signals import moment
from reporting import windows_script as ps


@contextmanager
def writer_lock(path):
    """The OS releases the advisory lock after a crash. Reporting does not take it."""
    path = Path(path).resolve()
    if path.is_relative_to(ROOT):
        raise ValueError("Choose private storage.")
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.with_name(path.name + ".writer.lock").open("a+b") as lock:
        lock.seek(0)
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(lock.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


class Latest:
    """Expose a single immutable sample to loopback scrapers. Expire missing or old values."""
    def __init__(self, interval):
        self.interval = interval
        self.sample = (0, ())

    def collect(self):
        observed, records = self.sample
        stamp = GaugeMetricFamily("statusmonitor_host_last_sample_timestamp_seconds",
                                  "UTC timestamp of the latest archived sample")
        if observed:
            stamp.add_metric([], observed)
        yield stamp
        current = GaugeMetricFamily("statusmonitor_host_measurement", "Latest valid Windows measurement",
                                    labels=["metric", "scope", "unit"])
        now = time.time()
        if 0 <= now-observed <= self.interval*2+4:
            for r in records:
                if (r.source == "windows" and r.quality == "ok" and
                        0 <= now-moment(r.event_at).timestamp() <= self.interval*2+4):
                    current.add_metric([r.metric, r.scope, r.unit], r.value)
        yield current


def packets(count, interval, **options):
    command, env = ps.invocation("windows-samples.ps1", dict(options, Samples=count, Interval=interval, Stream=True))
    with subprocess.Popen(command, env=env, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL) as process:
        expired = Event()

        def expire():
            expired.set()
            process.kill()

        try:
            for _ in range(count):
                watchdog = Timer(interval+45, expire)
                watchdog.daemon = True
                watchdog.start()
                try:
                    line = process.stdout.readline(128*1024+1)
                finally:
                    watchdog.cancel()
                    watchdog.join()
                if expired.is_set():
                    raise ps.ScriptFailure("script_timeout")
                if not line:
                    ps.check_exit(process.wait(timeout=5))
                if not line.endswith(b"\n") or len(line) > 128*1024:
                    raise ps.ScriptFailure("data_parse_failed")
                yield ps.decode(line)
            ps.check_exit(process.wait(timeout=5))
        except subprocess.TimeoutExpired:
            raise ps.ScriptFailure("script_timeout") from None
        finally:
            if process.poll() is None:
                process.kill()


def run(db, interval, samples, days, max_rows, latest, *, options=None):
    saved = failures = 0
    previous = None
    process_key = None
    while samples is None or saved < samples:
        count = min(60, samples-saved) if samples is not None else 60
        try:
            with closing(packets(count, interval, **(options or {}))) as stream:
                for packet in stream:
                    try:
                        first = packet["samples"][0]
                        if process_key is None and "process_at" in first:
                            process_key = (first.get("process") or {}).get("key","proc-unknown")
                        records = convert(packet, interval, previous, process_key=process_key)
                        observed = moment(packet["observed"])
                    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
                        raise ps.ScriptFailure("data_parse_failed") from None
                    append(db, records, observed, interval, days, max_rows)
                    latest.sample = observed.timestamp(), tuple(records)
                    previous = packet["samples"][-1]
                    saved += 1
                    failures = 0
        except (ValueError, KeyError, OSError, subprocess.SubprocessError, sqlite3.OperationalError) as error:
            previous = None
            failures += 1
            category = str(error) if isinstance(error, ps.ScriptFailure) else "collection_interrupted"
            print(f"Sampler interrupted ({category}); missing time remains unobserved.", file=sys.stderr, flush=True)
            if samples is not None or failures >= 5:
                raise
            time.sleep(min(30, 2**failures))
            continue
        if samples is None or saved < samples:
            time.sleep(interval)
    return saved


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--history", type=Path, default=default_path())
    parser.add_argument("--interval", type=int, choices=range(1,31), default=5)
    parser.add_argument("--samples", type=int, help="Stop after this many samples (default: continuous)")
    parser.add_argument("--retention-days", type=int, default=DEFAULT_DAYS)
    parser.add_argument("--max-rows", type=int, default=DEFAULT_ROWS)
    parser.add_argument("--metrics-port", type=int, help="Optional HTTP metrics on IPv4 loopback only")
    parser.add_argument("--process-id", type=int, help="Track one process lifetime using numeric CPU and I/O counters")
    parser.add_argument("--network-counters", action="store_true", help="Collect physical interface discard and error rates")
    parser.add_argument("--boot-events", action="store_true", help="Include recorded unexpected restart markers")
    parser.add_argument("--disk-counters", action="store_true", help="Include completed operations and current whole-disk queue")
    args = parser.parse_args(argv)
    if (sys.platform != "win32" or not args.history or (args.samples is not None and args.samples < 1)
            or not 1 <= args.retention_days <= 90 or not 32 <= args.max_rows <= 2_000_000 or
            (args.metrics_port is not None and not 1 <= args.metrics_port <= 65535) or
            (args.process_id is not None and not 1 <= args.process_id <= 2147483647)):
        parser.error("This collector needs Windows and valid sampling, retention and port bounds.")
    latest = Latest(args.interval)
    server = None
    try:
        with writer_lock(args.history), closing(open_writer(args.history)) as db:
            if args.metrics_port:
                registry = CollectorRegistry()
                registry.register(latest)
                server, _ = start_http_server(args.metrics_port, addr="127.0.0.1", registry=registry)
            options = dict(NetworkCounters=args.network_counters, BootEvents=args.boot_events, DiskCounters=args.disk_counters)
            if args.process_id:
                options["ProcessId"] = args.process_id
            saved = run(db,args.interval,args.samples,args.retention_days,args.max_rows,latest,options=options)
        print(f"Archived {saved} samples.")
    except KeyboardInterrupt:
        print("Collector stopped.")
    except (ValueError, KeyError, OSError, sqlite3.Error, subprocess.SubprocessError):
        parser.exit(2, "Collection incomplete. Check archive, counter access and optional listener.\n")
    finally:
        if server:
            server.shutdown()
            server.server_close()


if __name__ == "__main__":
    main()
