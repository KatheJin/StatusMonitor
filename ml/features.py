"""Feature contract v1. Pure extraction for committed HTTP checks."""
from collections import deque
from collections.abc import Iterable, Iterator
from dataclasses import dataclass
from itertools import groupby, pairwise
from math import isfinite
from typing import Literal, NamedTuple

from ml.window import MINUTE, WindowAt, formal_source, has_coverage, utc_minute

FEATURE_VERSION = "http-checks-v1"
Scope = Literal["formal", "legacy_diagnostic"]


@dataclass(frozen=True, slots=True)
class Check:
    id: int
    monitor_id: int
    us: int | None  # checked_at as UTC microseconds since the Unix epoch
    source: str | None
    config_revision: int | None
    is_up: bool | None
    status_code: int | None
    response_time_ms: float | None
    error_category: str | None

    def __post_init__(self):
        # Python treats bool as an integer. In particular True must never authorize revision 1.
        if type(self.id) is not int or type(self.monitor_id) is not int:
            raise ValueError("Check and monitor IDs must be integers.")
        for value in (self.us, self.config_revision, self.status_code):
            if value is not None and type(value) is not int:
                raise ValueError("Invalid integer field in check.")
        if self.is_up is not None and type(self.is_up) is not bool:
            raise ValueError("Check outcome must be boolean or null.")
        if self.response_time_ms is not None and type(self.response_time_ms) not in (int, float):
            raise ValueError("Check latency must be numeric or null.")


class FeatureVector(NamedTuple):
    success_latency_p50_ms: float | None
    success_latency_p50_delta_5m_ms: float | None
    failure_fraction: float | None
    http_5xx_fraction: float
    timeout_fraction: float


@dataclass(frozen=True, slots=True)
class WindowQuality:
    checks: int
    covered_minutes: int
    max_gap_seconds: float | None
    known_outcomes: int
    successes: int
    valid_success_latencies: int
    valid_short_success_latencies: int


@dataclass(frozen=True, slots=True)
class FeatureResult:
    monitor_id: int
    config_revision: int | None
    check_id: int
    anchor_us: int | None
    scope: Scope
    status: Literal["ineligible", "insufficient_data", "partial_features", "complete"]
    reason: str | None
    quality: WindowQuality | None
    values: FeatureVector | None
    version: str = FEATURE_VERSION


def _ineligible(check: Check, scope: Scope) -> str | None:
    if scope == "formal":
        if not formal_source(check.source, check.config_revision):
            return "source_not_automatic" if check.source != "automatic" else "unverified_revision"
    elif scope == "legacy_diagnostic":
        if (check.source, check.config_revision) not in ((None, None), ("legacy", 0)):
            return "not_legacy"
    else:
        raise ValueError("Unknown extraction scope.")
    return "missing_timestamp" if check.us is None else None


def _median(values: list[float]) -> float | None:
    if not values:
        return None
    values.sort()
    lo, hi = values[(len(values) - 1) // 2], values[len(values) // 2]
    if lo == hi:
        return lo
    total = lo + hi
    # Sum first to preserve tiny values. Halve first only when the sum overflows.
    return total / 2 if isfinite(total) else lo / 2 + hi / 2


def extract_at(anchor: Check, history: Iterable[Check], *, scope: Scope = "formal") -> FeatureResult:
    """Extract at one anchor. Supply complete context in any order; including the anchor is optional."""
    identity = (anchor.monitor_id, anchor.config_revision, anchor.id, anchor.us, scope)
    reason = _ineligible(anchor, scope)
    if reason:
        return FeatureResult(*identity, "ineligible", reason, None, None)

    bounds = WindowAt(anchor.us, anchor.id)
    members = {anchor.id: anchor}
    for row in history:
        if (row.monitor_id != anchor.monitor_id or row.source != anchor.source
                or row.config_revision != anchor.config_revision or row.us is None
                or not bounds.contains(row.us, row.id) or row.id == anchor.id):
            continue
        if row.id in members:
            raise ValueError("Duplicate check ID in window history.")
        members[row.id] = row

    times = sorted(row.us for row in members.values())
    minutes = len({utc_minute(us) for us in times})
    gap = max((end - start for start, end in pairwise(times)), default=None)
    known = successes = server_errors = timeouts = 0
    latencies, short_latencies = [], []
    for row in members.values():
        known += row.is_up is not None
        if row.is_up is True:
            successes += 1
            ms = row.response_time_ms
            if ms is not None and isfinite(ms) and ms >= 0:
                latencies.append(ms)
                if row.us > anchor.us - 5 * MINUTE:
                    short_latencies.append(ms)
        server_errors += row.status_code is not None and 500 <= row.status_code < 600
        timeouts += row.error_category == "timeout"

    n = len(members)
    quality = WindowQuality(n, minutes, gap / 1_000_000 if gap is not None else None,
                            known, successes, len(latencies), len(short_latencies))
    if not has_coverage(minutes):
        return FeatureResult(*identity, "insufficient_data", "minute_coverage", quality, None)

    median = _median(latencies)
    short = _median(short_latencies)
    delta = short - median if short is not None else None
    values = FeatureVector(median, delta, (n - successes) / n if known == n else None,
                           server_errors / n, timeouts / n)
    if None in values:
        return FeatureResult(*identity, "partial_features", "missing_feature_values", quality, values)
    return FeatureResult(*identity, "complete", None, quality, values)


def replay(checks: Iterable[Check], *, scope: Scope = "formal") -> Iterator[FeatureResult]:
    """Replay one sorted stream (monitor, UTC time, ID), retaining one monitor's active lookback."""
    previous_monitor = None
    for monitor, rows in groupby(checks, key=lambda r: r.monitor_id):
        if previous_monitor is not None and monitor <= previous_monitor:
            raise ValueError("Replay requires ascending monitor order.")
        previous_monitor = monitor
        history = deque()
        last_key = None
        for row in rows:
            if row.us is None:
                yield extract_at(row, (), scope=scope)
                continue
            key = (row.us, row.id)
            if last_key is not None and key <= last_key:
                raise ValueError("Replay requires ascending (time, check ID) within a monitor.")
            last_key = key
            cutoff = WindowAt(row.us, row.id).lower
            while history and history[0].us <= cutoff:
                history.popleft()
            result = extract_at(row, history, scope=scope)
            if result.status != "ineligible":
                history.append(row)
            yield result
