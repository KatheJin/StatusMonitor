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
                validRatio=round(valid/planned, 4) if planned else None,
                timeRatio=round(active/(end-begin), 4),
                quality=quality(active, planned, valid, replies),
                missing=missing, unavailable=unavailable, replies=replies,
                median=quantile(hist, .5), p95=quantile(hist, .95), jitter=quantile(changes, .5),
                sources=sources)


def quality(active, planned, valid, replies):
    """Check coverage before reply sufficiency, using unrounded observations.

    Both ok and few_replies support a no-reply trend. Only ok supports RTT.
    """
    if active < 1800:
        return "short"
    if not planned or valid * 5 < planned * 4:
        return "sparse"
    if replies < 3 or replies * 2 < valid:
        return "few_replies"
    return "ok"


def sufficient(row):
    return bool(row and row["quality"] == "ok")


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
                  method="equal-day-medians-v2", units="ms", cadence_s=focus.cadence)
    return finish(archive, [focus, *sessions], result, budget)


def finish(archive, selections, result, budget):
    result["reference"] = digest([[(s.grant.generation, s.grant.alias, s.seal or s.snapshot,
                                    s.grant.start, s.grant.end) for s in selections], result])
    for s in selections:
        archive.check(s)
    budget.check()
    return result

def contrast(archive, focus, reference, *, role="ref1", descriptive=False, budget=None):
    """Only a strictly prior, matched window supplies a delta."""
    budget = budget or Budget()
    require(type(descriptive) is bool and type(role) is str and role in ROLES, "invalid")
    require(focus.grant.alias != reference.grant.alias)
    matched = comparable(focus, reference)
    prior = reference.end <= focus.start
    require(descriptive or (matched and prior), "incomparable")
    views = []
    for s in (focus, reference):
        require(role in s.grant.roles)
        views.append(archive.summary(s, roles=(role,), budget=budget))
    current, previous = [v["roles"][role] for v in views]
    delta = None
    if not descriptive and all(row.get("median") is not None for row in (current, previous)):
        delta = round(current["median"]-previous["median"], 2)
    return finish(archive, [focus, reference],
                  dict(role=role, selected=views[0], referenceWindow=views[1], matched=matched,
                       prior=prior, descriptive=descriptive, medianDelta=delta), budget)


def around(archive, selection, start, end, margin=60, *, budget=None):
    """Offsets inside the grant. Confirm only exact planned slots, never bucket maxima."""
    budget = budget or Budget()
    size = selection.grant.end-selection.grant.start
    require(all(type(t) is int for t in (start, end, margin)) and
            0 <= start < end <= size and 1 <= margin <= 300 and end-start <= 900, "invalid")
    require("events" in selection.grant.fields and selection.grant.finest == 1)
    sections = []
    for a, b in ((max(0, start-margin), start), (start, end), (end, min(size, end+margin))):
        if a == b:
            sections.append(None)
            continue
        view = archive.read(selection, "events", start=a, end=b, limit=32, budget=budget)
        # A detail cap or a summary-only interval cannot prove absence of shared peaks.
        aligned = None
        if (not view["truncated"] and view["pairing"] and "latency" in selection.grant.fields
                and not view["sources"]["minute"]):
            slots = [{event["slot"] for event in view["detail"]
                      if event["role"] == role and event["status"] == "high_rtt"} for role in ROLES]
            aligned = len(set.intersection(*slots))
        view["sameSlotHigh"] = aligned
        view["eventsShown"] = len(view.pop("detail"))
        sections.append(view)
    return finish(archive, [selection],
                  dict(before=sections[0], during=sections[1], after=sections[2],
                       clipped=[start < margin, end+margin > size], margin=margin), budget)

def matching(focus, refs, days, hour, control, zone):
    """Desktop-only metadata preview. Input order determines priority for overlaps."""
    require(days in (7, 30) and zone in ("UTC", "local")
            and 0 <= hour <= 23 and 0 <= control <= 23 and hour != control, "invalid")
    day = datetime.fromtimestamp(focus.start, timezone.utc if zone == "UTC" else None).date()
    spans = [bounds(day-timedelta(days=n), h, zone) for n in range(1, days+1)
             for h in (hour, control)]
    taken, reasons = [], []
    for ref in refs:
        segments = [(max(ref.start, s[0]), min(ref.end, s[1])) for s in spans
                    if s and s[0] < ref.end and s[1] > ref.start]
        if not comparable(focus, ref):
            reasons.append("path")
        elif not segments:
            reasons.append("outside")
        elif any(lo < b and hi > a for lo, hi in segments for a, b in taken):
            reasons.append("overlap")
        else:
            reasons.append("match")
            taken.extend(segments)
    return {"reasons": reasons}


def desktop_analysis(path, *, key, start, end, mode, keys="", role="ref1", days=7, hour=19,
                     control=18, zone="local", descriptive=False, offset=0, duration=1, margin=60):
    """Window-only route. Resolve only keys the owner explicitly selected in the history view."""
    from base64 import b64decode
    from desktop.history_read import Archive, selected_slots

    archive = Archive(path)
    budget = Budget()
    with archive._request(budget) as archive:
        selected = selected_slots(archive, key, start, end, alias="s0", budget=budget)
        if mode == "context":
            return around(archive, selected, offset, offset+duration, margin, budget=budget)
        require(type(keys) is str and len(keys) <= 700, "invalid")
        raw = b64decode(keys, altchars=b"-_", validate=True)
        require(0 < len(raw) <= 32*16 and len(raw)%16 == 0, "invalid")
        ids = [raw[i:i+16].hex() for i in range(0,len(raw),16)]
        require(len(set(ids)) == len(ids), "invalid")
        refs = [archive.select(k, alias=f"s{i+1}", budget=budget) for i,k in enumerate(ids)]
        if mode == "match":
            return matching(selected, refs, days, hour, control, zone)
        if mode == "compare":
            require(len(refs)==1, "invalid")
            return contrast(archive, selected, refs[0], role=role, descriptive=descriptive, budget=budget)
        require(mode == "days", "invalid")
        return daily(archive, selected, refs, role=role, days=days, hour=hour, control=control,
                     zone=zone, budget=budget)
