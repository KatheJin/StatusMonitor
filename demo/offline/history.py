"""Small synthetic source, version 1. Nothing here reads installed history."""
from dataclasses import asdict, dataclass, replace
from statistics import median

from reporting.evidence_query import (
    Authority, Counts, Data, Error, Event, Grant, Pair, Query, ROLES, query,
)


@dataclass(frozen=True)
class Slot:
    role: str
    slot: int                # planned, relative UTC seconds
    status: str
    observed_ms: int | None  # actual, relative to the same origin
    rtt_ms: int | None
    observer: str = "o1"
    snapshot: int = 1


@dataclass(frozen=True)
class Session:
    key: int
    rows: tuple[Slot, ...] = ()
    # Legacy fixture retains minute counts only.
    minutes: tuple[tuple[int, Counts], ...] = ()
    label: str = "Example"
    snapshot: int = 1


def series(duration=8, *, key=1, failure=3, refs="timeout", gateway="reply", delay=10):
    rows = []
    for t in range(duration):
        for role in ROLES:
            if role != "gateway" and t % 2:
                continue
            state = ("timeout" if t == failure else gateway) if role == "gateway" else refs
            rtt = (delay if t % 2 else 10) if state == "reply" else None
            at = None if state in ("missing", "inactive") else 1000 * t + 25
            rows.append(Slot(role, t, state, at, rtt))
    return Session(key, tuple(rows))


def legacy():
    return Session(1, minutes=((0, Counts("gateway", 59, 1, 0, 0, 0)),
                               (0, Counts("ref1", 0, 30, 0, 0, 0)),
                               (0, Counts("ref2", 0, 30, 0, 0, 0))))


def scope(**changes):
    return replace(Grant(1, 1, "s1", 0, 8, 1, 3600, 100), **changes)


@dataclass
class Host:
    grant: Grant | None
    time: int = 0

    def bind(self):
        return Authority(self.grant, lambda: self.grant, lambda: self.time)


def count(role, rows, latency, end):
    states = [r.status for r in rows]
    replies = [r.rtt_ms for r in rows if r.status == "reply" and r.rtt_ms is not None]
    deltas = [abs(a.rtt_ms - b.rtt_ms) for a, b in zip(rows, rows[1:])
              if a.status == b.status == "reply" and None not in (a.rtt_ms, b.rtt_ms)
              and b.slot - a.slot == (1 if role == "gateway" else 2)]
    inactive = sum(min(1 if role == "gateway" else 2, end - r.slot)
                   for r in rows if r.status == "inactive")
    return Counts(role, *(states.count(k) for k in
                          ("reply", "timeout", "unreachable", "unavailable", "missing")),
                  inactive, max(replies, default=None) if latency else None,
                  float(median(deltas)) if latency and deltas else None,
                  rows[0].observer if rows else None)


def longest_pair(rows):
    """One fixture cadence. Join planned slots, never marginal minute counts."""
    by_slot = {(r.role, r.slot): r.status for r in rows}
    runs = []
    for t in sorted(r.slot for r in rows if r.role == "ref1"):
        if all(by_slot.get((role, t)) in ("timeout", "unreachable") for role in ROLES[1:]):
            if not runs or t != runs[-1][-1] + 2:
                runs.append([])
            runs[-1].append(t)
    if runs:
        longest = max(runs, key=len)
        matched = [by_slot.get(("gateway", t)) for t in longest]
        unknown = sum(v not in ("reply", "timeout", "unreachable") for v in matched)
        return Pair(longest[0], longest[-1], matched.count("reply"), len(longest),
                    longest[-1] - longest[0], len(longest) * 2, unknown_gateway=unknown)


@dataclass(frozen=True)
class Memory:
    sessions: tuple[Session, ...]

    def read(self, grant, window, operation, limit):
        s = next((s for s in self.sessions if s.key == grant.session_key), None)
        if s is None or s.snapshot != window.snapshot:
            return Error.DENIED
        start, end = window.start, window.end
        if s.minutes:
            if window.grain != 60:
                return Error.GRAIN
            counts = tuple(replace(c, maximum_ms=None, jitter_ms=None) for t, c in s.minutes
                           if start <= t < end and c.role in window.roles)
            return Data(counts, limits=("minute_only", "no_pairing")) if counts else Error.EMPTY

        rows = sorted((r for r in s.rows if start <= r.slot < end and r.role in window.roles),
                      key=lambda r: (r.slot, r.role))
        if not rows:
            return Error.EMPTY
        if any(r.snapshot != window.snapshot for r in rows):
            return Error.DENIED
        if any(r.observed_ms is not None and not start*1000 <= r.observed_ms < end*1000
               for r in rows):
            return Error.INCOMPARABLE
        if len({(r.role, r.slot) for r in rows}) != len(rows):
            return Error.INCOMPARABLE
        if any(r.status not in ("reply", "timeout", "unreachable", "missing",
                                "unavailable", "inactive") for r in rows):
            return Error.INTERNAL
        if operation == "events":
            events = [Event(r.role, r.slot, r.observed_ms, r.status)
                      for r in rows if r.status not in ("reply", "inactive")]
            return Data(events=tuple(events[:limit]), truncated=len(events) > limit,
                        limits=("observed_events_only",))

        counts = []
        for role in window.roles:
            selected = [r for r in rows if r.role == role]
            if len({r.observer for r in selected}) > 1:
                return Error.INCOMPARABLE
            counts.append(count(role, selected, "latency" in grant.fields, end))
        limits = ["icmp_only", "outage_duration_unknown"]
        pair = None
        if window.grain != 1 or "pairs" not in grant.fields or window.roles != ROLES:
            limits.append("no_pairing")
        elif len({r.observer for r in rows}) != 1 or any(not r.observer for r in rows):
            limits.append("different_observers")
        else:
            pair = longest_pair(rows)
        return Data(tuple(counts), pair, limits=tuple(limits))


def project(auth, reader, request):
    """Transport-free example of a narrower independent consumer."""
    item = query(auth, reader, request)
    if isinstance(item, Error):
        return item
    return {k: v for k, v in asdict(item).items() if k != "operation"}


def example(failure=3):
    return query(Host(scope()).bind(), Memory((series(failure=failure),)), Query("summary", "s1"))
