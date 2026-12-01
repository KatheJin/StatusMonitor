"""Profile committed monitoring history. Run python -m ml.profile [--json]."""
import argparse
from collections import Counter, deque
from datetime import datetime, timedelta, timezone
from itertools import groupby
import json
import math
import sys

import psycopg
from pydantic import ValidationError

from ml import profile_db as sql

MINUTE = 60_000_000
DAY = 1440 * MINUTE
EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
SERIES_KEY = ("scope", "monitor_id", "revision")
SECTIONS = ("snapshot", "schema", "history", "latency_ms", "sampling", "readiness")


def instant(us):
    return (EPOCH + timedelta(microseconds=us)).isoformat() if us is not None else None


def percent(part, total):
    return round(100 * part / total, 2) if total else None


def history(rows, monitor_ids, current):
    statuses, errors, dates, failed_dates = Counter(), Counter(), set(), Counter()
    sources, revisions = Counter(), Counter()
    expected_automatic = Counter()
    missing = dict.fromkeys(("monitor_id", "checked_at", "is_up", "status_code", "error", "response_time_ms"), 0)
    if current:
        missing.update(source=0, config_revision=0, check_url=0)
    ids_with_rows = set()
    first = last = None
    n = up = down = invalid_ms = 0
    for row in rows:
        n += 1
        target, us, ok = row["monitor_id"], row["us"], row["is_up"]
        status, err, ms = row["status_code"], row["error_category"], row["response_time_ms"]
        for key, value in (("monitor_id", target), ("checked_at", us), ("is_up", ok),
                           ("status_code", status), ("error", err), ("response_time_ms", ms)):
            missing[key] += value is None
        if target is not None:
            ids_with_rows.add(target)
        if us is not None:
            first = us if first is None else min(first, us)
            last = us if last is None else max(last, us)
            day = (EPOCH + timedelta(days=us // DAY)).date().isoformat()
            dates.add(day)
            if ok is not None and not ok:
                failed_dates[day] += 1
        up += ok is not None and bool(ok)
        down += ok is not None and not ok
        statuses[str(status) if status is not None else "missing"] += 1
        errors[err if err is not None else "none"] += 1
        invalid_ms += ms is not None and (not math.isfinite(ms) or ms < 0)
        if current:
            source, revision = row["source"], row["config_revision"]
            sources[source if source is not None else "missing"] += 1
            revisions[str(revision) if revision is not None else "missing"] += 1
            if source == "automatic" and revision is not None and revision > 0:
                expected_automatic[target, revision] += 1
            missing["source"] += source is None
            missing["config_revision"] += revision is None
            missing["check_url"] += bool(row["missing_url"])
    without = sorted(monitor_ids - ids_with_rows)
    summary = dict(configured_monitors=len(monitor_ids), monitors_with_history=len(ids_with_rows),
                monitors_without_history=len(without), monitor_ids_without_history=without,
                checks=n, first_utc=instant(first), last_utc=instant(last), utc_dates=len(dates),
                up=up, down=down, up_pct_of_checks=percent(up, n), down_pct_of_checks=percent(down, n),
                status_counts=dict(statuses), error_category_counts=dict(errors), missing=missing,
                invalid_nonnull_latency=invalid_ms,
                failures_by_utc_date={day: {"count": count, "pct_of_all_down": percent(count, down)}
                                      for day, count in sorted(failed_dates.items())},
                source_counts=dict(sources) if current else None,
                revision_counts=dict(revisions) if current else None)
    return summary, expected_automatic


class AutomaticAnchorMismatch(ValueError):
    """The independently counted formal anchors disagree with the sampled groups."""


def reconcile_automatic(series, expected):
    unmatched = dict(expected)
    for group in series:
        if group["scope"] == "automatic":
            key = (group["monitor_id"], group["revision"])
            if unmatched.pop(key, None) != group["anchors"]:
                raise AutomaticAnchorMismatch
    if unmatched:
        raise AutomaticAnchorMismatch


class MinuteWindow:
    """For each live minute retain candidate minima of ID in increasing time order."""
    def __init__(self):
        self.minutes = {}

    def eligible(self, us, check_id):
        cutoff = us - 15 * MINUTE
        for minute, queue in list(self.minutes.items()):
            while queue and queue[0][0] <= cutoff:
                queue.popleft()
            if not queue:
                del self.minutes[minute]
        queue = self.minutes.setdefault(us // MINUTE, deque())
        # A newer point with a smaller ID outlives the old one and admits more anchors.
        while queue and queue[-1][1] >= check_id:
            queue.pop()
        queue.append((us, check_id))
        return sum(q[0][1] <= check_id for q in self.minutes.values()) >= 10


def sampling(rows):
    result = []
    for key, checks in groupby(rows, key=lambda r: tuple(r[k] for k in SERIES_KEY)):
        window = MinuteWindow()
        prev = last_day = None
        count = days = candidates = pairs = dense = gaps = gaps_5m = longest = 0
        for row in checks:
            count += 1
            us = row["us"]
            if us is None:
                continue
            day = us // DAY
            days += day != last_day
            last_day = day
            if prev is None or us - prev > 2 * MINUTE:
                start = us
            if prev is not None:
                delta = us - prev
                pairs += 1
                dense += delta < MINUTE // 2
                gaps += delta > 2 * MINUTE
                gaps_5m += delta > 5 * MINUTE
            longest = max(longest, us - start)
            candidates += window.eligible(us, row["id"])
            prev = us
        result.append(dict(zip(SERIES_KEY, key), anchors=count, utc_dates=days, interval_pairs=pairs,
                           dense_lt30s=dense, gaps_gt120s=gaps, gaps_gt300s=gaps_5m,
                           longest_run_s=longest / 1_000_000 if days else None, windows=candidates,
                           window_pct_of_anchors=percent(candidates, count)))
    return result


def distributions(rows, keys):
    result = {}
    for key, group in groupby(rows, key=lambda r: tuple(r[k] for k in keys)):
        values = {}
        for row in group:
            values[row["k"]] = float(row["value"])
            n = row["n"]
        stats = {"n": n, "min": values[0], "max": values[n - 1]}
        for p in (50, 95, 99):
            lo, fraction = divmod((n - 1) * p, 100)
            high = values[lo + bool(fraction)]
            stats[f"p{p}"] = values[lo] + (high - values[lo]) * (fraction / 100)
        result[key] = stats
    return result


def readiness(summary, series, latency):
    raw = [s for s in series if s["scope"] == "raw"]
    auto = [s for s in series if s["scope"] == "automatic"]
    n = summary["checks"]
    raw_windows = sum(s["windows"] for s in raw)
    sources = summary["source_counts"]
    revisions = summary["revision_counts"]
    auto_anchors = sum(s["anchors"] for s in auto)
    eligible_windows = sum(s["windows"] for s in auto) if sources is not None else None
    valid_latency = sum(s["n"] for s in latency.values() if s)
    checks = [sum(s["anchors"] for s in raw) == n,
              summary["configured_monitors"] == summary["monitors_with_history"] + summary["monitors_without_history"],
              summary["up"] + summary["down"] + summary["missing"]["is_up"] == n,
              sum(summary["status_counts"].values()) == sum(summary["error_category_counts"].values()) == n,
              valid_latency + summary["missing"]["response_time_ms"] + summary["invalid_nonnull_latency"] == n]
    if sources is not None:
        checks.extend([sum(sources.values()) == sum(revisions.values()) == n,
                       sum(s["anchors"] for s in series if s["scope"] == "revision") ==
                       sum(v for k, v in revisions.items() if k != "missing" and int(k) > 0)])
    if not all(checks):
        raise ValueError("Count reconciliation failed.")
    return dict(temporal_anchors=n, temporal_windows=raw_windows, temporal_pct_of_anchors=percent(raw_windows, n),
                source_eligible_automatic=sources.get("automatic", 0) if sources is not None else None,
                configuration_eligible_positive_revision=sum(s["anchors"] for s in series if s["scope"] == "revision")
                if revisions is not None else None,
                formal_anchors=auto_anchors if sources is not None else None, formal_windows=eligible_windows,
                formal_pct_of_formal_anchors=percent(eligible_windows, auto_anchors) if auto_anchors else None,
                provenance="columns_available" if sources is not None else "unverified",
                evaluation_readiness="unverified: independent event labels and held-out coverage have not been assessed")


def assess(connect=sql.snapshot, read_schema=sql.schema, read_metadata=sql.metadata,
           read_rows=sql.stream, queries=sql.Queries):
    report = {"status": "failed", "sections": {}}
    sections = report["sections"]
    connected = False
    try:
        with connect() as db:
            connected = True
            sections["snapshot"] = read_metadata(db)
            versions, columns = read_schema(db)
            version = sql.known_revision(versions)
            report["alembic_versions"] = [version]
            sql.validate_schema(version, columns)
            sections["schema"] = {"revision": version, "provenance_columns": version == sql.CURRENT}
            q = queries(version)
            monitors = {r["id"] for r in read_rows(db, "SELECT id FROM public.monitors")}
            sections["history"], expected_automatic = history(read_rows(db, q.checks()), monitors, q.current)
            keys = ("is_up",)
            latency = distributions(read_rows(db, sql.distribution_query(q.latency(), keys)), keys)
            sections["latency_ms"] = {"up": latency.get((True,)), "down": latency.get((False,))}
            if (None,) in latency:
                sections["latency_ms"]["unknown_outcome"] = latency[(None,)]
            series = sampling(read_rows(db, q.series() + " ORDER BY scope,monitor_id,revision,us,id"))
            reconcile_automatic(series, expected_automatic)
            intervals = distributions(read_rows(db, sql.distribution_query(q.intervals(), SERIES_KEY)), SERIES_KEY)
            for row in series:
                dist = intervals.pop(tuple(row[k] for k in SERIES_KEY), None)
                if (dist["n"] if dist else 0) != row["interval_pairs"]:
                    raise ValueError("Interval reconciliation failed.")
                row["interval_s"] = dist
            if intervals:
                raise ValueError("Unexpected interval distribution.")
            sections["sampling"] = series
            sections["readiness"] = readiness(sections["history"], series, sections["latency_ms"])
        if not sections["history"]["checks"]:
            report["status"] = "empty"
        elif sections["readiness"]["formal_windows"]:
            report["status"] = "candidates_available"
        else:
            report["status"] = "data_available_but_insufficient"
    except sql.SchemaError as exc:
        report.update(status="unsupported_schema", diagnostic=str(exc))
    except (psycopg.Error, ValidationError, ValueError, OverflowError) as exc:
        if not connected and isinstance(exc, (psycopg.OperationalError, ValidationError)):
            report["status"] = "database_unavailable"
        else:
            report["status"] = "partial" if sections else "failed"
        # Exception messages may contain DSNs, credentials or row values. Only expose class and SQLSTATE.
        report["diagnostic"] = {"type": type(exc).__name__, "sqlstate": getattr(exc, "sqlstate", None)}
    report["incomplete_sections"] = [key for key in SECTIONS if key not in sections]
    return report


def render(report):
    lines = [f"Status Monitor data readiness | {report['status']}"]
    for name, section in report["sections"].items():
        lines.append(f"\n[{name}]")
        if name == "sampling":
            lines.append("scope monitor revision anchors days pairs dense<30s gaps>120s gaps>300s longest_s "
                         "interval_p50/p95/max_s windows/anchors")
            for row in section:
                dist = row["interval_s"]
                gap = "/".join(f"{dist[k]:.3f}" for k in ("p50", "p95", "max")) if dist else "n/a"
                fields = ("scope", "monitor_id", "revision", "anchors", "utc_dates", "interval_pairs",
                          "dense_lt30s", "gaps_gt120s", "gaps_gt300s", "longest_run_s")
                lines.append(" ".join(str(row[k]) if row[k] is not None else "-" for k in fields) +
                             f" {gap} {row['windows']}/{row['anchors']}")
        else:
            for key, value in section.items():
                lines.append(f"  {key} = {json.dumps(value, default=str, allow_nan=False)}")
    for key in ("diagnostic", "alembic_versions", "incomplete_sections"):
        if report.get(key):
            lines.append(f"{key} = {report[key]}")
    return "\n".join(lines)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--json", action="store_true", help="print a structured report to stdout")
    args = parser.parse_args(argv)
    report = assess()
    print(json.dumps(report, indent=2, default=str, allow_nan=False) if args.json else render(report))
    return 2 if report["incomplete_sections"] or "diagnostic" in report else 0


if __name__ == "__main__":
    sys.exit(main())
