"""On-demand network triage from local archives. Reads only; no collector or transport is started."""

import argparse
from datetime import datetime, timedelta, timezone
import json
import math
import os
from pathlib import Path, PureWindowsPath
import sqlite3
import sys
from time import monotonic

from reporting.evidence import utc
from reporting.host_history import default_path, read_history, stamp
from reporting.path_history import comparisons, read_paths
from reporting.signals import moment

VERSION = "local-network-diagnostics-v1"
HOST_FRESH = 30
PATH_FRESH = 120
NIC_METRICS = ("link_up", "rx", "tx", "rx_capacity", "tx_capacity", "rx_discards", "tx_discards", "rx_errors", "tx_errors")


def local_file(path):
    """Reject network paths before filesystem access, including redirected Windows ancestors."""
    if str(path).startswith(("//", "\\\\")) or PureWindowsPath(path).drive.startswith("\\\\"):
        raise ValueError("A local archive is required")
    path = Path(path).absolute()
    if os.name == "nt":
        import ctypes

        if ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 6):
            raise ValueError("A local drive is required")
    for part in (*reversed(path.parents), path):
        if part.is_symlink() or (os.name == "nt" and part.is_junction()):
            raise ValueError("Redirected archives are unsupported")
    if path.exists() and not path.is_file():
        raise ValueError("Expected an archive file")
    return path


def adapters(records, end):
    # Pick the most recent reading, including a reset or missing reading.
    latest = {}
    for r in records:
        if r.metric not in NIC_METRICS:
            continue
        series = latest.setdefault(r.scope, {})
        if r.metric not in series or moment(series[r.metric].event_at) < moment(r.event_at):
            series[r.metric] = r
    output = {}
    for scope, series in sorted(latest.items()):
        measurements = {}
        for metric, r in sorted(series.items()):
            age = (end - moment(r.event_at)).total_seconds()
            measurements[metric] = dict(evidence_id=r.id, at=r.event_at, observed=r.observed_at, unit=r.unit,
                                        value=r.value, quality=r.quality, reason=r.reason, interval_s=r.interval_s,
                                        fresh=0 <= age <= HOST_FRESH)
        utilization = {}
        for direction in ("rx", "tx"):
            rate = measurements.get(direction)
            capacity = measurements.get(direction + "_capacity")
            if (rate and capacity and rate["fresh"] and rate["quality"] == capacity["quality"] == "ok"
                    and rate["at"] == capacity["at"] and capacity["value"] > 0):
                # Bytes/s to bits/s, as a percentage of the same direction's nominal link speed.
                pct = (rate["value"] / capacity["value"]) * 8 * 100
                if math.isfinite(pct):
                    utilization[direction] = dict(percent=pct, evidence=[rate["evidence_id"], capacity["evidence_id"]])
        output[scope] = dict(measurements=measurements, utilization=utilization)
    return output


def link_findings(interfaces):
    facts = []
    for nic, info in interfaces.items():
        ms = info["measurements"]
        link = ms.get("link_up")
        if link and link["fresh"] and link["quality"] == "ok" and link["value"] == 0:
            facts.append(dict(code="link_down", scope=nic, evidence=[link["evidence_id"]]))
        for key in ("rx_discards", "tx_discards", "rx_errors", "tx_errors"):
            observation = ms.get(key)
            if observation and observation["fresh"] and observation["quality"] == "ok" and observation["value"] > 0:
                facts.append(dict(code="packet_counter_increased", scope=nic, metric=key,
                                  evidence=[observation["evidence_id"]]))
        for direction, sample in info["utilization"].items():
            rate = ms[direction]
            if (sample["percent"] >= 80 and link and link["quality"] == "ok" and link["value"] == 1
                    and link["at"] == rate["at"]):
                facts.append(dict(code="busy_interface", scope=nic, metric=direction,
                                  evidence=[*sample["evidence"], link["evidence_id"]]))
    return facts


def path_view(path, evidence, end, deadline):
    _, view = read_paths(local_file(path), evidence, deadline=deadline)
    # Keep window counts and the latest measured attempt. Only fresh attempts can support a comparison.
    current = {}
    endpoints = {}
    for role, summary in view["endpoints"].items():
        item = summary["latest"]
        fresh = bool(item and 0 <= (end - moment(item["ended"])).total_seconds() <= PATH_FRESH)
        endpoints[role] = {**summary, "fresh": fresh}
        current[role] = {**summary, "latest": item if fresh else None}
    result = dict(status="loaded", vantage=view["vantage"], endpoints=endpoints)
    paired = comparisons([{**result, "endpoints": current}])
    return result, paired


READ_FAILURES = (OSError, sqlite3.Error, ValueError, KeyError, IndexError, TypeError, AttributeError,
                 RecursionError, OverflowError)


def diagnose(*, end, minutes=5, host=None, path=None, monitor=None, revision=None):
    end = utc(end)
    if type(minutes) is not int or not 1 <= minutes <= 15:
        raise ValueError("Window must be 1 to 15 minutes")
    if path is not None:
        if any(type(n) is not int or not 0 < n <= 2**31 - 1 for n in (monitor, revision)):
            raise ValueError("Path archive needs a positive monitor and revision")
    elif monitor is not None or revision is not None:
        raise ValueError("Monitor and revision apply to the path archive")
    start = end - timedelta(minutes=minutes)
    scope = dict(start=stamp(start), end=stamp(end), snapshot_at=stamp(end), monitor=monitor, revision=revision)
    evidence = dict(scope=scope, anchors={"events": []})
    host_meta = {"status": "not_supplied"}
    if host is not None:
        try:
            records, host_meta = read_history(local_file(host), evidence, deadline=monotonic() + 3)
            if host_meta["status"] == "archive_loaded":
                if any(not start <= moment(r.event_at) < end or moment(r.observed_at) > end for r in records):
                    raise ValueError("Inconsistent observation index")
                host_meta["interfaces"] = adapters(records, end)
        except READ_FAILURES:
            host_meta = {"status": "unavailable"}
    paths, paired = {"status": "not_supplied"}, []
    if path is not None:
        try:
            paths, paired = path_view(path, evidence, end, monotonic() + 3)
        except READ_FAILURES:
            paths = {"status": "unavailable_or_scope_mismatch"}
    facts = link_findings(host_meta.get("interfaces", {}))
    # A path result describes the archived vantage. Host load is never attributed to this target.
    target = paths.get("endpoints", {}).get("target", {})
    latest = target.get("latest")
    if latest and target["fresh"] and latest["outcome"] is not None:
        next_check = latest["outcome"]
        refs = [latest["evidence_id"]]
    else:
        next_check = "need_path_evidence"
        refs = []
    return dict(version=VERSION, scope=scope, fresh_seconds=dict(host=HOST_FRESH, path=PATH_FRESH),
                host=host_meta, path=paths, link_observations=facts,
                comparisons=paired, next_check=dict(code=next_check, evidence=refs))


def main(argv=None):
    from reporting.local_network_text import render

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--at", help="End of window (exclusive), ISO 8601 with UTC offset. Defaults to now.")
    parser.add_argument("--minutes", type=int, default=5)
    parser.add_argument("--host-history", type=Path, help="Existing Windows host archive. Defaults to the collector's location.")
    parser.add_argument("--path-history", type=Path, help="Optional local path-observer archive for the given scope.")
    parser.add_argument("--monitor", type=int)
    parser.add_argument("--revision", type=int)
    parser.add_argument("--format", choices=("text", "json"), default="text")
    parser.add_argument("--lang", choices=("zh-CN", "ja-JP", "en-US"), default="zh-CN")
    args = parser.parse_args(argv)
    try:
        now = datetime.now(timezone.utc)
        end = moment(args.at) if args.at else now
        if end > now:
            raise ValueError("Future time")
        report = diagnose(end=end, minutes=args.minutes, host=args.host_history or default_path(),
                          path=args.path_history, monitor=args.monitor, revision=args.revision)
    except (ValueError, OverflowError):
        parser.error("Choose a past UTC-offset timestamp, a 1–15 minute window and a matching path scope.")
    print(json.dumps(report, allow_nan=False, indent=2) if args.format == "json" else render(report, args.lang))
    host_status = report["host"]["status"]
    if host_status in {"unavailable", "archive_scope_too_large", "archive_event_neighborhoods"}:
        return 2
    if args.host_history and host_status == "archive_absent":
        return 2
    return 2 if report["path"]["status"] == "unavailable_or_scope_mismatch" else 0


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    raise SystemExit(main())
