"""Historical contrasts over explicitly selected windows. No implicit session discovery."""
from collections import Counter
from datetime import datetime, time, timedelta, timezone
import math
from statistics import median

from desktop.history_read import Budget, comparable, digest, require
from desktop.quality_stats import quantile
from reporting.evidence_query import ROLES


def bounds(day, hour, zone):
    """Resolve each local wall hour independently. DST gaps and folds are not normal hours."""
    tz = timezone.utc if zone == "UTC" else None
    wall = datetime.combine(day, time(hour), tzinfo=tz)
    start, end = wall.timestamp(), (wall+timedelta(hours=1)).timestamp()
    if end-start != 3600 or datetime.fromtimestamp(start, tz).hour != hour:
        return None
    return start, end


def interval(archive, sessions, span, role, budget):
    if span is None:
        return None
    begin, end = span
    hist, changes = Counter(), Counter()
    planned = valid = missing = unavailable = active = 0
    sources = []
    last = begin
    for s in sessions:
        if s.end <= begin or s.start >= end:
            continue
        lo, hi = max(s.start, begin), min(s.end, end)
        require(lo >= last, "overlapping_windows")
        last = hi
        grain = s.grant.finest
        # Only whole authorized buckets. Never request an adjacent minute for interpolation.
        a = math.ceil((lo-s.start)/grain)*grain
        b = math.floor((hi-s.start)/grain)*grain
        if hi == s.end:
            b = s.grant.end - s.grant.start
        if a >= b:
            continue
        dist = {}
        result = archive.summary(s, start=a, end=b, roles=(role,), budget=budget, distribution=dist)
        stats = result["roles"][role]
        planned += stats["expected"]
        valid += stats["valid"]
        missing += stats["missing"]
        unavailable += stats["unavailable"]
        active += result["active_s"]
        hist.update(dist[role][0])
        changes.update(dist[role][1])
        sources.append(s.grant.alias)
    if not sources:
        return None
    replies = sum(hist.values())
    return dict(start=begin, active=round(active, 3), planned=planned, valid=valid,
                missing=missing, unavailable=unavailable, replies=replies,
                median=quantile(hist, .5), p95=quantile(hist, .95), jitter=quantile(changes, .5),
                sources=sources)


def sufficient(row):
    return bool(row and row["replies"] >= 3 and row["valid"]*2 >= row["planned"])


def daily(archive, focus, references, *, role="ref1", days=7, hour=19, control=18,
          zone="UTC", budget=None):
    """Use complete dates preceding the selected window, never the rest of its day."""
    budget = budget or Budget()
    require(type(days) is int and days in (7, 30) and zone in ("UTC", "local"), "invalid")
    require(all(type(n) is int and 0 <= n <= 23 for n in (hour, control)) and hour != control,
            "invalid")
    require(type(role) is str and role in ROLES and 1 <= len(references) <= 32)
    sessions = sorted(references, key=lambda s: s.start)
    require(len({s.grant.alias for s in sessions}) == len(sessions), "invalid")
    for s in [focus, *sessions]:
        archive.check(s)
        require(role in s.grant.roles and "latency" in s.grant.fields)
        require(comparable(s, focus), "incomparable")
    endpoint = datetime.fromtimestamp(focus.start, timezone.utc if zone == "UTC" else None).date()
    rows, deltas, prior, samples = [], [], [], 0
    for offset in range(days, 0, -1):
        day = endpoint-timedelta(days=offset)
        target = interval(archive, sessions, bounds(day, hour, zone), role, budget)
        other = interval(archive, sessions, bounds(day, control, zone), role, budget)
        delta = None
        if sufficient(target):
            prior.append(target["median"])
            samples += target["replies"]
            if sufficient(other):
                delta = round(target["median"]-other["median"], 2)
                deltas.append(delta)
        rows.append([day.isoformat(), target, other, delta])
    typical = median(prior) if len(prior) >= 3 else None
    result = dict(zone=zone, days=days, role=role, hour=hour, control=control, rows=rows,
                  selected=focus.start, typical=typical, referenceDays=len(prior),
                  samples=samples, validDays=len(deltas), higher=sum(d >= 20 for d in deltas),
                  medianDelta=median(deltas) if deltas else None, threshold_ms=20,
                  method="equal-day-medians-v1", units="ms", cadence_s=focus.cadence)
    return finish(archive, [focus, *sessions], result, budget)


def finish(archive, selections, result, budget):
    result["reference"] = digest([[(s.grant.generation, s.grant.alias, s.snapshot,
                                    s.grant.start, s.grant.end) for s in selections], result])
    for s in selections:
        archive.check(s)
    budget.check()
    return result
