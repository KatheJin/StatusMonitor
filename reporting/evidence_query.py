"""Versioned, transport-free read contract. The host owns authority and storage."""
from dataclasses import asdict, dataclass, replace
from enum import Enum
from hashlib import sha256
import json
import re
from typing import Callable, Protocol


VERSION = "icmp-window/1"
ROLES = ("gateway", "ref1", "ref2")
FIELDS = ("counts", "latency", "pairs", "events")
ORIGIN = "2026-01-01T00:00:00Z"


class Error(str, Enum):
    DENIED = "authorization_unavailable"
    INVALID = "invalid"
    EMPTY = "no_data"
    GRAIN = "missing_granularity"
    INCOMPARABLE = "incomparable"
    TIMEOUT = "timeout"
    BUSY = "busy"
    LARGE = "too_large"
    INTERNAL = "internal"


@dataclass(frozen=True, slots=True)
class Grant:
    # Trusted host input only. Rotate generation even for an identical regrant.
    generation: int
    session_key: int
    alias: str
    start: int
    end: int
    snapshot: int
    cutoff: int
    expires: int
    roles: tuple[str, ...] = ROLES
    fields: tuple[str, ...] = FIELDS
    finest: int = 1
    revoked: bool = False
    purpose: str = "history"


@dataclass(frozen=True, slots=True)
class Authority:
    selected: Grant
    current: Callable[[], Grant | None]
    now: Callable[[], int]

    def valid(self) -> bool:
        try:
            g = self.selected
            return (g == self.current() and not g.revoked and g.purpose == "history"
                    and self.now() < g.expires and 0 <= g.start < g.end <= g.cutoff
                    and g.finest in (1, 60) and not (g.start % g.finest or g.end % g.finest)
                    and re.fullmatch(r"s[0-9]{1,8}", g.alias) is not None
                    and choices(g.roles, ROLES) and choices(g.fields, FIELDS)
                    and "counts" in g.fields)
        except Exception:
            return False


@dataclass(frozen=True, slots=True)
class Query:
    operation: str
    alias: str = ""
    start: int | None = None
    end: int | None = None
    roles: tuple[str, ...] = ()
    grain: int | None = None
    limit: int = 16


@dataclass(frozen=True, slots=True)
class Window:
    alias: str
    start: int
    end: int
    roles: tuple[str, ...]
    grain: int
    snapshot: int
    zone: str = "UTC"
    origin: str = ORIGIN


@dataclass(frozen=True, slots=True)
class Counts:
    role: str
    reply: int
    timeout: int
    unreachable: int
    unavailable: int
    missing: int
    inactive_s: int = 0
    maximum_ms: int | None = None
    jitter_ms: float | None = None
    observer: str | None = None
    uncertainty_ms: int | None = None

    @property
    def valid(self):
        return self.reply + self.timeout + self.unreachable

    @property
    def planned(self):
        return self.valid + self.unavailable + self.missing


@dataclass(frozen=True, slots=True)
class Pair:
    first_slot: int
    last_slot: int
    replies: int
    rounds: int
    span_s: int
    nominal_s: int
    outage_s: None = None


@dataclass(frozen=True, slots=True)
class Event:
    role: str
    slot: int
    observed_ms: int | None
    status: str


@dataclass(frozen=True, slots=True)
class Data:
    counts: tuple[Counts, ...] = ()
    pair: Pair | None = None
    events: tuple[Event, ...] = ()
    limits: tuple[str, ...] = ()
    truncated: bool = False


@dataclass(frozen=True, slots=True)
class Evidence:
    operation: str
    window: Window
    data: Data
    ref: str = ""
    source: str = "synthetic-icmp"
    version: str = VERSION


class Reader(Protocol):
    def read(self, grant: Grant, window: Window, operation: str, limit: int) -> Data | Error: ...


def choices(items, allowed):
    return (type(items) is tuple and 0 < len(items) <= len(allowed)
            and all(type(v) is str and v in allowed for v in items)
            and len(set(items)) == len(items))


def resolve(g: Grant, q: Query) -> Window | Error:
    """Validate the entire request before reading any records."""
    if (type(q) is not Query or type(q.operation) is not str or type(q.alias) is not str
            or type(q.limit) is not int or not 1 <= q.limit <= 32
            or type(q.roles) is not tuple or q.roles and not choices(q.roles, ROLES)):
        return Error.INVALID
    if q.operation == "sessions":
        if q != Query("sessions"):
            return Error.INVALID
    elif q.operation not in ("summary", "events"):
        return Error.INVALID
    elif q.alias != g.alias:
        return Error.DENIED
    start = g.start if q.start is None else q.start
    end = g.end if q.end is None else q.end
    grain = g.finest if q.grain is None else q.grain
    if any(type(v) is not int for v in (start, end, grain)) or start >= end:
        return Error.INVALID
    if start < g.start or end > g.end or not set(q.roles) <= set(g.roles):
        return Error.DENIED
    if q.operation == "events" and "events" not in g.fields:
        return Error.DENIED
    if (grain not in (1, 60) or grain < g.finest or start % grain or end % grain
            or q.operation == "events" and grain != 1):
        return Error.GRAIN
    roles = tuple(role for role in ROLES if role in (q.roles or g.roles))
    return Window(g.alias, start, end, roles, grain, g.snapshot)


def query(auth: Authority, reader: Reader, request: Query) -> Evidence | Error:
    """One shared session per grant. Listing cannot reveal the size of the store."""
    if not auth.valid():
        return Error.DENIED
    g = auth.selected
    window = resolve(g, request)
    if isinstance(window, Error):
        return window
    try:
        data = (Data() if request.operation == "sessions" else
                reader.read(g, window, request.operation, request.limit))
        if type(data) is Data:
            item = Evidence(request.operation, window, data)
            # Scope the content reference without including hidden source records.
            payload = (g.generation, g.session_key, g.fields, g.roles, g.start, g.end,
                       g.finest, g.cutoff, asdict(item))
            digest = sha256(json.dumps(payload, sort_keys=True, allow_nan=False).encode()).hexdigest()
            result = replace(item, ref=digest)
        else:
            result = data if type(data) is Error else Error.INTERNAL
    except TimeoutError:
        result = Error.TIMEOUT
    except Exception:
        result = Error.INTERNAL
    return result if auth.valid() else Error.DENIED


@dataclass(frozen=True, slots=True)
class Fact:
    ref: str
    alias: str
    start: int
    end: int
    role: str
    predicate: str
    value: int | float
    denominator: int | None
    unit: str


def facts(item: Evidence) -> tuple[Fact, ...]:
    """Keep exact ratio operands. Omit unknowns, including zero denominators."""
    w = item.window
    result = []

    def add(role, name, value, unit, denominator=None):
        if value is not None and denominator != 0:
            result.append(Fact(item.ref, w.alias, w.start, w.end, role,
                               name, value, denominator, unit))

    for row in item.data.counts:
        add(row.role, "coverage", row.valid, "ratio", row.planned)
        add(row.role, "no_reply", row.timeout + row.unreachable, "ratio", row.valid)
        add(row.role, "maximum", row.maximum_ms, "ms")
        add(row.role, "jitter", row.jitter_ms, "ms")
    p = item.data.pair
    if p:
        add("gateway", "matched_reply", p.replies, "ratio", p.rounds)
        add("both", "span", p.span_s, "s")
        add("both", "nominal", p.nominal_s, "s")
    return tuple(result)


def verify(item: Evidence, claim: Fact) -> bool:
    """Compare with fresh authorized evidence. A reference alone is never a lookup."""
    return (type(claim) is Fact and item.version == VERSION
            and all(type(v) is str for v in (claim.ref, claim.alias, claim.role,
                                             claim.predicate, claim.unit))
            and type(claim.start) is type(claim.end) is int
            and type(claim.value) in (int, float)
            and (claim.denominator is None or type(claim.denominator) is int)
            and any(type(f.value) is type(claim.value) and f == claim for f in facts(item)))
