"""Bounded Windows collection, no service, credentials or privileged operations."""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import subprocess
import sys

from reporting.signals import moment, signal, write_capture
from reporting import windows_script as ps


def counter_delta(current, previous, interval, limit):
    if current is None or previous is None:
        return None, "missing", "unavailable" if current is None else "no_previous"
    if interval <= 0 or interval > limit:
        return None, "stale", "long_gap"
    if current < previous:
        return None, "reset", "counter_decreased"
    return current - previous, "ok", None


def sampled_rate(current, previous, wall_seconds, limit, tick, previous_tick):
    delta, quality, reason = counter_delta(current, previous, wall_seconds, limit)
    if quality != "ok":
        return None, quality, reason
    elapsed = wall_seconds
    if tick is not None and previous_tick is not None:
        elapsed = tick - previous_tick
        if elapsed <= 0 or abs(elapsed - wall_seconds) > max(1, wall_seconds * 0.25):
            return None, "stale", "clock_discontinuity"
    return delta / elapsed, quality, reason


def convert(raw, cadence, previous=None, *, process_key=None):
    observed = moment(raw["observed"])
    records = []
    prev = previous or {}
    # The sampler sleeps after each read. Allow bounded overhead, never bridge a suspension.
    limit = min(60, 2 * cadence + 4)
    for row in raw["samples"]:
        def add(metric, scope, at, value, interval=0, quality="ok", reason=None):
            if quality == "ok" and value is None:
                quality, reason = "missing", "unavailable"
            records.append(signal(metric, scope, moment(at), observed, value, max(interval, 0),
                                  quality, reason))

        add("physical_adapters","host",row["disk_at"],row["physical_adapters"])
        for metric, key in (("cpu", "cpu"), ("available_memory", "memory")):
            at = row[key + "_at"]
            add(metric, "host", at, row[key])
        at = row["disk_at"]
        wall = (moment(at) - moment(prev.get("disk_at", at))).total_seconds()
        freq = row["freq"]
        elapsed = 0
        if freq and freq == prev.get("freq") and row["tick"] is not None and prev.get("tick") is not None:
            elapsed = (row["tick"] - prev["tick"]) / freq
        for metric, field, ops in (("disk_read", "disk_read", None), ("disk_write", "disk_write", None),
                                   ("read_latency", "read_ticks", "read_ops"),
                                   ("write_latency", "write_ticks", "write_ops")):
            value, quality, reason = counter_delta(row[field], prev.get(field), wall, limit)
            if quality == "ok" and (elapsed <= 0 or abs(elapsed-wall) > max(1, wall*.25)):
                value, quality, reason = None, "stale", "clock_discontinuity"
            if quality == "ok" and ops:
                count, quality, reason = counter_delta(row[ops], prev.get(ops), wall, limit)
                if quality == "ok" and count == 0:
                    quality, reason = "missing", "no_operations"
                value = value * 1000 / (freq * count) if quality == "ok" else None
            elif quality == "ok":
                value /= elapsed
            add(metric, "disk-total", at, value, wall, quality, reason)
        if "disk_queue" in row:
            add("disk_queue","disk-total",at,row["disk_queue"])
            for key in ("read_ops","write_ops"):
                value,q,why=counter_delta(row[key],prev.get(key),wall,limit)
                if q=="ok" and (elapsed<=0 or abs(elapsed-wall)>max(1,wall*.25)):
                    value,q,why=None,"stale","clock_discontinuity"
                add("disk_"+key,"disk-total",at,value,wall,q,why)
        previous = {n["key"]: n for n in prev.get("nics", [])}
        for nic in row["nics"]:
            key, at = nic["key"], nic["at"]
            old = previous.get(key, {})
            dt = (moment(at) - moment(old.get("at", at))).total_seconds()
            for metric in ("rx", "tx"):
                delta, q, why = counter_delta(nic[metric], old.get(metric), dt, limit)
                add(metric, key, at, delta/dt if q == "ok" else None, dt, q, why)
            for metric in ("rx_capacity", "tx_capacity", "link_up"):
                add(metric, key, at, nic[metric])
            for metric in ("rx_discards", "tx_discards", "rx_errors", "tx_errors"):
                if metric in nic:
                    add(metric.removesuffix("s")+"_total", key, at, nic[metric])
                    rate, q, why = sampled_rate(nic[metric], old.get(metric), dt, limit,
                                                nic.get("monotonic_s"), old.get("monotonic_s"))
                    add(metric, key, at, rate, dt, q, why)
        if "process_at" in row:
            current = row.get("process") or {}
            key = process_key or current.get("key", "proc-unknown")
            old = prev.get("process") or {}
            at = row["process_at"]
            dt = (moment(at) - moment(prev.get("process_at", at))).total_seconds()
            for metric, field in (("process_cpu", "cpu"), ("process_read", "read"), ("process_write", "write")):
                if current.get("key") != key or not current:
                    why = "process_changed" if current else "process_unavailable"
                    add(metric, key, at, None, dt, "missing", why)
                    continue
                rate, q, why = sampled_rate(current.get(field), old.get(field) if old.get("key")==key else None,
                                            dt, limit, current.get("monotonic_s"), old.get("monotonic_s"))
                # Win32_Process CPU counters use 100 ns units. I/O includes all device classes.
                value = rate * 0.00001 if rate is not None and field == "cpu" else rate
                add(metric, key, at, value, dt, q, why)
        prev = row
    for event in raw["power"]:
        records.append(signal({41:"unclean_boot", 42:"suspend", 107:"resume"}[event["id"]], "host", moment(event["at"]), observed, 1))
    if raw["power_status"] != "ok":
        for metric in (("suspend", "resume", "unclean_boot") if raw.get("boot_events") else ("suspend", "resume")):
            records.append(signal(metric, "host", observed, observed, None, quality="missing", reason=raw["power_status"]))
    return records


def capture(samples, interval):
    if not 2 <= samples <= 60 or not 1 <= interval <= 30 or samples*interval > 180:
        raise ValueError("Capture exceeds bounds.")
    if sys.platform != "win32":
        now = datetime.now(timezone.utc)
        return [signal("cpu", "host", now, now, None, quality="unsupported", reason="not_supported")]
    raw = ps.output("windows-samples.ps1", {"Samples": samples, "Interval": interval},
                    min(300, samples*(interval+8)+20))
    packet = ps.decode(raw)
    try:
        return convert(packet, interval)
    except (ValueError, KeyError, TypeError, IndexError, AttributeError, OverflowError):
        raise ps.ScriptFailure("data_parse_failed") from None


def container_snapshot():
    """A separate opt-in operator observation of the named local Docker Desktop containers."""
    names = {"statusmonitor-api-1":"api", "statusmonitor-worker-1":"worker",
             "statusmonitor-shadow-ai-worker-1":"ai", "statusmonitor-db-1":"db"}
    data = {}
    if sys.platform == "win32":
        try:
            result = subprocess.run(["docker","--host","npipe:////./pipe/dockerDesktopLinuxEngine",
                                     "stats","--no-stream","--format","{{json .}}",*names],
                                    timeout=8,capture_output=True,check=True)
            for line in result.stdout.splitlines():
                row = json.loads(line)
                if row["Name"] in names:
                    data[names[row["Name"]]] = row
        except (OSError,subprocess.SubprocessError,ValueError,KeyError):
            data.clear()
    observed = datetime.now(timezone.utc)
    items = []
    for scope in names.values():
        for metric,key in (("container_cpu","CPUPerc"),("container_memory","MemPerc")):
            try:
                raw = data[scope][key]
                if not raw.endswith("%"):
                    raise ValueError()
                items.append(signal(metric,scope,observed,observed,float(raw[:-1])))
            except (KeyError,ValueError,TypeError,AttributeError):
                items.append(signal(metric,scope,observed,observed,None,quality="missing",reason="unavailable"))
    return items


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", required=True, type=Path, help="New private file outside the checkout")
    parser.add_argument("--samples", type=int, default=4)
    parser.add_argument("--interval", type=int, default=3)
    parser.add_argument("--container-snapshot",action="store_true",help="Include one current Docker Desktop sample")
    args = parser.parse_args()
    try:
        if args.output.resolve().is_relative_to(Path(__file__).resolve().parents[1]):
            raise ValueError("Choose private output.")
        records = capture(args.samples, args.interval)
        if args.container_snapshot:
            records.extend(container_snapshot())
        write_capture(args.output, records)
    except ps.ScriptFailure as error:
        parser.exit(2, f"Host capture incomplete: {error}.\n")
    except (ValueError, OSError, subprocess.SubprocessError, KeyError, OverflowError):
        parser.exit(2, "Host capture incomplete. Check path and local counter access.\n")
    print(f"Saved {len(records)} evidence records.")


if __name__ == "__main__":
    main()
