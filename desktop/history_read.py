"""Closed-session evidence. No monitor construction, migration, cache or live fallback."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from hashlib import sha256
import json
import math
import os
from pathlib import Path
import re
import sqlite3
import stat
from time import monotonic, sleep, time
import zlib

from desktop.quality_schedule import NO_REPLY, VALID
from desktop.quality_stats import Totals, summarize
from reporting.evidence_query import Authority, Error, FIELDS, Grant, Query, ROLES, resolve


class Unavailable(ValueError):
    """Only closed codes cross the transport boundary."""


def require(condition, code="authorization_unavailable"):
    if not condition:
        raise Unavailable(code)


def digest(obj):
    return sha256(json.dumps(obj, sort_keys=True, allow_nan=False,
                             separators=(",", ":")).encode()).hexdigest()


@dataclass(frozen=True)
class Selection:
    authority: Authority
    origin: float
    stop: float
    cohort: str
    cadence: int
    snapshot: str
    rehearsal: bool
    seal: str | None = None
    synthetic: bool = False

    @property
    def grant(self):
        return self.authority.selected

    @property
    def start(self):
        return self.origin + self.grant.start

    @property
    def end(self):
        return min(self.stop, self.origin + self.grant.end)


class Budget:
    def __init__(self, deadline=None, cancelled=lambda: False):
        self.deadline = min(monotonic()+3, deadline) if deadline is not None else monotonic()+3
        self.cancelled = cancelled
        self.remaining = 64 * 1024**2
        self.inspect_bytes = 96 * 1024**2

    def check(self):
        require(not self.cancelled(), "cancelled")
        require(monotonic() < self.deadline, "read_timeout")

    def unpack(self, data):
        self.check()
        require(type(data) is bytes and len(data) <= 2**20, "too_large")
        decoder = zlib.decompressobj()
        payload = decoder.decompress(data, 2**20)
        self.remaining -= len(payload)
        require(self.remaining >= 0 and decoder.eof and not decoder.unused_data, "too_large")
        return json.loads(payload.decode("utf8"))


@contextmanager
def errors():
    try:
        yield
    except Unavailable:
        raise
    except sqlite3.OperationalError as exc:
        code = getattr(exc, "sqlite_errorcode", 0)
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            raise Unavailable("archive_busy") from None
        if code == sqlite3.SQLITE_INTERRUPT:
            raise Unavailable("read_timeout") from None
        raise Unavailable("archive_unavailable") from None
    except (OSError, sqlite3.Error, ValueError, TypeError, LookupError, AttributeError,
            ArithmeticError, RecursionError, zlib.error):
        raise Unavailable("archive_unavailable") from None


def local_file(path, *, wait=True):
    require(path.is_absolute() and not str(path).startswith(("\\\\", "//")))
    if os.name == "nt":
        import ctypes
        require(ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) in (2, 3, 6))
    for part in (*reversed(path.parents), path):
        info = part.lstat()
        require(not stat.S_ISLNK(info.st_mode) and not
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
    require(stat.S_ISREG(info.st_mode) and info.st_nlink == 1 and 100 <= info.st_size <= 96*1024**2)
    for suffix in ("-journal", "-wal", "-shm"):
        sidecar = path.with_name(path.name+suffix)
        try:
            sidecar.lstat()
        except FileNotFoundError:
            continue
        if wait and suffix == "-journal":
            # Wait for a short rollback-journal commit before acquiring a snapshot.
            # Restart the whole inspection, never reuse a stamp from before the wait.
            for _ in range(4):
                sleep(.003)
                try:
                    sidecar.lstat()
                except FileNotFoundError:
                    return local_file(path, wait=False)
        raise Unavailable("archive_busy")
    with path.open("rb") as source:
        header = source.read(100)
    require(header[:16] == b"SQLite format 3\0" and header[18:20] == b"\1\1")
    return digest([info.st_dev, info.st_ino, info.st_mtime_ns, info.st_size, header.hex()])


def comparable(left, right):
    return (left.cohort == right.cohort and left.cadence == right.cadence
            and left.rehearsal == right.rehearsal)


def selection_seal(db, path, key, meta, start, end, finest, budget):
    """Persist a closed selection across unrelated commits, never across file replacement."""
    info = path.stat()
    require(info.st_ino != 0)
    identity = (info.st_dev, info.st_ino, getattr(info, "st_birthtime_ns", None))
    h = sha256(digest(["closed-window/1", identity, key, meta, start, end, finest]).encode())
    # Hash the entire contributing block at either edge. Never decode or disclose the
    # adjacent observations. Release each statement before hashing its result.
    for pos in range(start//60*60, end, 480):
        budget.check()
        rows = db.execute(
            "SELECT m.slot,m.at,m.data,r.data FROM q_minute m LEFT JOIN q_raw r "
            "ON m.id=r.id AND m.slot=r.slot AND ? WHERE m.id=? AND m.slot>=? AND m.slot<? "
            "ORDER BY m.slot LIMIT 9", (finest == 1, key, pos, min(pos+480, end))).fetchall()
        require(len(rows) <= 8, "archive_unavailable")
        for slot, stamp, data, raw in rows:
            h.update(digest([slot, stamp, raw is not None]).encode())
            for blob in (data,) if raw is None else (data, raw):
                require(type(blob) is bytes and len(blob) <= 2**20, "too_large")
                budget.inspect_bytes -= len(blob)
                require(budget.inspect_bytes >= 0, "too_large")
                h.update(len(blob).to_bytes(4, "big"))
                h.update(blob)
    return h.hexdigest()


def reference_for(g, kind, result):
    return digest([g.generation, g.snapshot, g.session_key, g.start, g.end, g.roles, g.fields, kind, result])


class Archive:
    def __init__(self, path, now=time):
        self.path = Path(path)
        self.now = now

    @contextmanager
    def connect(self, budget, *, pinned=False):
        budget.check()
        token = local_file(self.path)
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro", uri=True, timeout=.04,
                                     isolation_level=None)) as db:
            db.setlimit(sqlite3.SQLITE_LIMIT_LENGTH, 3*1024**2)
            db.set_progress_handler(lambda: int(budget.cancelled() or monotonic() >= budget.deadline), 500)
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            require(db.execute("PRAGMA application_id").fetchone() == (0x534D4354,))
            require(db.execute("PRAGMA user_version").fetchone() == (1,))
            require(db.execute("SELECT count(*) FROM sqlite_schema WHERE type='table' AND "
                               "name IN ('sessions','q_profile','q_minute','q_raw') "
                               "AND sql NOT LIKE 'CREATE VIRTUAL%'").fetchone() == (4,))
            yield db, token
        budget.check()
        # Only sealed windows can be rebound by the sharing layer.
        require(local_file(self.path) == token, "archive_busy" if pinned else "authorization_unavailable")

    @contextmanager
    def _request(self, budget):
        """One checked handle for one result. No transaction spans two block reads."""
        with errors(), self.connect(budget) as (db, token):
            yield _Request(self, db, token, budget)

    def window_result(self, key, kind="summary", *, utc=None, current=lambda: True):
        budget = Budget()
        with self._request(budget) as request:
            selected = request.select(key, utc=utc, current=current, budget=budget)
            result = request.read(selected, kind, budget=budget)
        require(selected.authority.valid())
        return result

    def select(self, key, *, start=0, end=None, roles=ROLES, finest=1, fields=FIELDS,
               generation=1, alias="s1", expires=None, current=lambda: True, budget=None, utc=None, pinned=False):
        """Trusted host only. Bounds are integral slots relative to this session."""
        require(type(key) is str and re.fullmatch("[0-9a-f]{32}", key))
        budget = budget or Budget()
        with errors(), self.connect(budget, pinned=pinned) as (db, token):
            row = db.execute("SELECT s.start,s.end,p.cohort,p.config,s.state FROM sessions s "
                             "JOIN q_profile p USING(id) WHERE s.id=? AND s.scope='quality' "
                             "AND s.end IS NOT NULL AND s.state!='running'", (key,)).fetchone()
            require(row is not None, "selection_changed" if pinned else "authorization_unavailable")
            origin, stop, cohort, config, _ = row
            require(0 < origin < stop <= self.now()+1 and stop-origin <= 366*86400)
            require(re.fullmatch("[0-9a-f]{64}", cohort) and len(config) <= 8192)
            cfg = json.loads(config)
            cadence = cfg["cadence"]
            require(type(cadence) is int and 1 <= cadence <= 5)
            cutoff = math.ceil(stop-origin)
            if utc is not None:
                require(start == 0 and end is None)
                start, end = clip(utc, origin, stop)
            end = cutoff if end is None else end
            require(all(type(n) is int for n in (start, end, finest, generation)))
            require(0 <= start < end <= cutoff and generation > 0)
            if finest == 60:
                require(end <= stop-origin, "missing_granularity")
            seal = selection_seal(db, self.path, key, row, start, end, finest, budget) if pinned else None
            g = Grant(generation, int(key, 16), alias, start, end, int((seal or token)[:12], 16), cutoff,
                      self.now()+60 if expires is None else expires, roles, fields, finest)
            auth = Authority(g, lambda: g if current() else None, self.now)
            require(auth.valid())
            return Selection(auth, origin, stop, cohort, cadence, token, bool(cfg.get("rehearsal")), seal,
                             cfg.get("synthetic") is True)

    def window(self, selected, start, end, **options):
        """Resolve absolute Unix bounds to scheduled slots without rounding outwards."""
        lo, hi = clip((start, end), selected.start, selected.end)
        return self.read(selected, start=lo, end=hi, **options)

    def check(self, selected):
        with errors():
            require(selected.authority.valid() and local_file(self.path) == selected.snapshot)

    def summary(self, selected, **options):
        return self.read(selected, "summary", **options)

    def read(self, selected, kind, *, start=None, end=None, roles=(), limit=16, budget=None,
             distribution=None, joint_sample=None, joint_details=False):
        """Subranges are relative to the visible grant. A reference is never an input."""
        budget = budget or Budget()
        require(selected.authority.valid())
        g = selected.grant
        require(kind in ("summary", "history", "events"), "invalid")
        require(all(i is None or type(i) is int for i in (start, end)), "invalid")
        q = Query("events" if kind == "events" else "summary", g.alias,
                  None if start is None else start+g.start, None if end is None else end+g.start,
                  roles, g.finest, limit)
        w = resolve(g, q)
        if isinstance(w, Error):
            raise Unavailable(w.value)
        require(w.end-w.start <= 31*86400, "narrow_window")
        if joint_sample is not None:
            require(selected.seal and w.roles == ROLES and w.grain == 1 and
                    "pairs" in g.fields and "events" in g.fields and w.end-w.start <= 3600)
        # This opt-in is specific to the assistant. Preserve the versioned evidence
        # shape used by the legacy readers and the local diagnosis verifier.
        joint = None
        if (joint_details and kind == "summary" and selected.seal and w.roles == ROLES
                and w.grain == 1 and "pairs" in g.fields and "events" in g.fields):
            joint = MatchedRounds(w.start - g.start, w.start, selected.cadence)
        with errors():
            # Small pinned reads can release SQLite before decoding. The trusted
            # store still checks the live permission and the seal before delivery.
            cached = None
            with self.connect(budget, pinned=bool(selected.seal)) as (db, token):
                require(token == selected.snapshot, "archive_busy" if selected.seal else "authorization_unavailable")
                if selected.seal and w.end-w.start <= 3600:
                    cached = small_window(db, selected, w, budget)
                if cached is None:
                    result, histograms = collect(chunks(db, selected, w, budget), selected,
                                                 w, kind, limit, budget, distribution is None, joint_sample, joint)
            if cached is not None:
                result, histograms = collect(cached, selected, w, kind, limit, budget,
                                             distribution is None, joint_sample, joint)
                if local_file(self.path) != selected.snapshot:
                    fresh = self.select(f"{g.session_key:032x}", start=g.start, end=g.end,
                                        finest=g.finest, pinned=True, budget=budget)
                    require(fresh.seal == selected.seal)
            if joint is not None:
                result["simultaneous"] = joint.report(result)
            result["reference"] = reference_for(g, kind, result)
        require(selected.authority.valid())
        if distribution is not None:
            require("latency" in g.fields)
            distribution.update(histograms)
        return result


class _Request(Archive):
    """Internal to a single query. Never cache a connection, grant or statement across calls."""

    def __init__(self, source, db, token, budget):
        super().__init__(source.path, source.now)
        self.db, self.token, self.budget = db, token, budget

    @contextmanager
    def connect(self, budget, *, pinned=False):
        require(budget is self.budget)
        budget.check()
        require(not self.db.in_transaction)
        yield self.db, self.token
        budget.check()


def chunks(db, selected, w, budget):
    """Materialize at most eight small compressed blocks before releasing each statement."""
    key = f"{selected.grant.session_key:032x}"
    for pos in range(w.start//60*60, w.end, 8*60):
        budget.check()
        require(selected.authority.valid())
        end = min(w.end, pos+8*60)
        rows = db.execute(
            "SELECT m.slot,m.at,m.data,r.data FROM q_minute m LEFT JOIN q_raw r "
            "ON m.id=r.id AND m.slot=r.slot AND ? WHERE m.id=? AND m.slot>=? AND m.slot<? "
            "ORDER BY m.slot LIMIT 9", (w.grain == 1, key, pos, end)).fetchall()
        require(len(rows) <= 8 and all(type(t) is int and t%60 == 0 and
                at == selected.origin+t for t, at, _, _ in rows), "archive_unavailable")
        blocks = {slot: (data, raw) for slot, _, data, raw in rows}
        for slot in range(pos, end, 60):
            budget.check()
            yield slot, *blocks.get(slot, (None, None))


def small_window(db, selected, window, budget):
    """Keep at most 2 MiB for this call only. Larger selections use checked streaming."""
    total = 0
    blocks = []
    for slot, data, raw in chunks(db, selected, window, budget):
        total += len(data or b"") + len(raw or b"")
        if total > 2**21:
            return None
        blocks.append((slot, data, raw))
    return blocks


class MatchedRounds:
    """Use the desktop's actual matched slots. Never pair independent minute totals."""
    def __init__(self, offset, start, cadence):
        self.base = start - offset
        self.cadence = cadence
        self.rounds = self.replies = self.unknown = self.groups = 0
        self.first = self.last = None
        self.best = 0

    def sample(self, slot, gateway, length):
        self.rounds += 1
        self.replies += gateway == "reply"
        self.unknown += gateway not in VALID
        self.groups += length == 2
        if length == 1:
            self.begin = slot - self.base
        if length >= self.best:
            self.best = length
            self.first, self.last = self.begin, slot - self.base

    def report(self, result):
        if not result["pairing"]:
            return dict(state="unknown", rounds=None, longest=None, source=result["resolution"],
                        reason="raw_window_required", max_detail_seconds=21600)
        longest = None
        if self.best:
            require(result["pair"]["rounds"] == self.best, "archive_unavailable")
            longest = dict(result["pair"], first_offset_s=self.first, last_offset_s=self.last)
        gaps = any(r["missing"] or r["unavailable"] for r in result["roles"].values())
        return dict(state="observed_with_gaps" if gaps else "observed", source="raw",
                    rounds=self.rounds, consecutive_groups=self.groups, longest=longest,
                    gateway_replies=self.replies, gateway_unknown=self.unknown,
                    gateway_no_reply=self.rounds-self.replies-self.unknown,
                    offsets="seconds_from_shared_start", cadence_s=self.cadence,
                    limits=["observed_rounds_only", "not_outage_duration", "cause_unknown"])


def block_for(s, w, spec, slot, left, right, data, raw, budget, detail, extended=False):
    if data is None:
        return summarize([], spec, s.origin, left, right), "missing", []
    partial = left != slot or right != slot+60
    details = detail and w.grain == 1 and w.end-w.start <= (21600 if extended else 3600)
    block = None if partial else budget.unpack(data)
    legacy = block is not None and "losses" not in block.get("diagnostic", {})
    if raw is not None and (partial or legacy or details):
        raw = budget.unpack(raw)
        require(type(raw) is list and len(raw) <= 360, "archive_unavailable")
        rows, seen = [], set()
        for r in raw:
            role, t = r["role"], r["slot"]
            if role not in w.roles or not left <= t < right:
                continue
            require(type(t) is int and t % (1 if role == "gateway" else s.cadence) == 0
                    and (role, t) not in seen and math.isfinite(r["at"]), "archive_unavailable")
            seen.add((role, t))
            # Do not carry spikes, host counters or seeded baselines across a grant boundary.
            if r["status"] == "reply":
                require(type(r["rtt"]) in (float, int) and math.isfinite(r["rtt"])
                        and 0 <= r["rtt"] <= 60000, "archive_unavailable")
            rows.append({k: r[k] for k in ("role", "slot", "at", "status", "rtt") if k in r})
        return summarize(rows, spec, s.origin, left, right), "raw", rows
    if partial:
        if left != slot or right != math.ceil(s.stop-s.origin):
            return summarize([], spec, s.origin, left, right), "excluded", []
        block = budget.unpack(data)
        for role in w.roles:
            block["roles"][role]["n"] = math.ceil((right-left)/(1 if role=="gateway" else s.cadence))
    return block, "minute", []


def collect(blocks, s, w, kind, limit, budget, sample_detail, joint_sample=None, joint=None):
    g = s.grant
    spec = dict(cadence=s.cadence, custom="", site="", hostStep=10)
    totals = Totals(spec)
    # Optional local consumer of the existing pairing pass. Never emit extra MCP fields.
    totals.findings.loss.joint_sample = joint.sample if joint is not None else joint_sample
    sources = dict(raw=0, minute=0, missing=0, excluded=0)
    detail, clipped, legacy = [], False, False
    start, end = s.origin+w.start, min(s.stop, s.origin+w.end)
    allow_pair = "pairs" in g.fields and w.roles == ROLES and w.grain == 1
    for slot, data, raw in blocks:
        budget.check()
        left, right = max(w.start, slot), min(w.end, slot+60)
        block, source, rows = block_for(s, w, spec, slot, left, right, data, raw, budget,
                                       sample_detail, joint is not None)
        sources[source] += 1
        if source != "raw":
            totals.findings.loss.joint_sample = None
        legacy |= "losses" not in block.get("diagnostic", {})
        for role in w.roles:
            lane = block["roles"][role]
            step = 1 if role == "gateway" else s.cadence
            expected = math.ceil(right/step)-math.ceil(left/step)
            require(all(type(v) in (float, int) and math.isfinite(v) and 0 <= v <= 60000
                        and type(n) is int and 0 < n <= expected
                        for name in ("rtt", "delta") for v, n in lane.get(name, []))
                    and sum(n for _, n in lane.get("rtt", [])) == lane["counts"].get("reply", 0),
                    "archive_unavailable")
            require(lane["n"] == expected and sum(lane["counts"].values()) <= expected
                    and all(type(n) is int and n >= 0 for n in lane["counts"].values()),
                    "archive_unavailable")
        totals.add(block, "selected")
        if kind == "history":
            lane_view = {}
            for role in w.roles:
                lane = block["roles"][role]
                c = lane["counts"]
                lane_view[role] = dict(planned=lane["n"], valid=sum(c.get(k, 0) for k in VALID),
                                       unanswered=sum(c.get(k, 0) for k in NO_REPLY))
            detail.append(dict(start=left-w.start, end=right-w.start, source=source, roles=lane_view))
        if kind == "events":
            if source == "raw":
                points = [(r["slot"], r["role"], r["status"], r["at"]) for r in rows
                          if r["status"] in NO_REPLY or (r["status"] == "reply" and
                          "latency" in g.fields and r["rtt"] >= 150)]
            elif s.seal:
                # A pinned share must not publish individual slots from retained
                # minute diagnostics once the corresponding raw evidence is gone.
                points = []
            else:
                losses = block.get("diagnostic", {}).get("losses", {})
                points = [(t, role, status, stamp) for role in w.roles
                          for t, stamp, status, _ in losses.get(role, ()) if status in NO_REPLY]
            for t, role, status, stamp in sorted(points):
                require(left <= t < right, "archive_unavailable")
                detail.append(dict(slot=t-w.start, role=role, status="high_rtt" if status=="reply" else status,
                                   observed_ms=round((stamp-start)*1000) if start <= stamp < end else None))
        if len(detail) > limit:
            clipped = True
            del detail[limit:]
    stats = totals.finish()
    roles, histograms = {}, {}
    for role in w.roles:
        r = stats["roles"][role]
        counts = {k: r["counts"].get(k, 0) for k in VALID}
        row = {k: r[k] for k in ("valid", "expected", "missing", "unavailable", "coverage", "noReply")}
        row["counts"] = counts
        if "latency" in g.fields:
            row.update({k: r[k] for k in ("median", "p95", "maximum", "jitter")})
            histograms[role] = (totals.roles[role]["rtt"], totals.roles[role]["delta"])
        roles[role] = row
    loss = stats["findings"]["loss"]
    # Mixed or incomplete shared windows cannot prove a whole-window run.
    if s.seal and (sources["minute"] or sources["missing"] or sources["excluded"]):
        allow_pair = False
    run = loss["longest"].get("both") if allow_pair else None
    pair = None
    if run:
        pair = dict(rounds=run["count"], gatewayReplies=run["gateway"].get("reply", 0),
                    unknown=run["count"]-sum(run["gateway"].get(k, 0) for k in VALID),
                    span_s=run["span"], nominal_s=run["coverage"], outage_s=None)
    resolution = ("mixed" if sources["raw"] and sources["minute"] else "raw" if sources["raw"]
                  else "minute" if sources["minute"] else "none")
    return dict(version="quality-window/2", resolution=resolution, source="saved-icmp", alias=g.alias,
                start=start, end=end, zone="UTC", grain_s=w.grain, cadence_s=s.cadence,
                observer="local", clock_uncertainty_ms=None, units="ms", rehearsal=s.rehearsal,
                active_s=end-start, sources=sources, roles=roles, pair=pair,
                pairing=allow_pair and not legacy and not sources["missing"] and not sources["excluded"],
                detail=detail, truncated=clipped, limits=["icmp_only", "cause_unknown"]), histograms


def clip(utc, origin, stop):
    start, end = utc
    require(all(type(v) in (int, float) and math.isfinite(v) for v in utc), "invalid")
    require(origin <= start < end <= stop)
    lo = math.ceil(start-origin)
    hi = math.ceil(stop-origin) if end == stop else math.floor(end-origin)
    require(lo < hi, "missing_granularity")
    return lo, hi


def selected_slots(archive, key, start, end, **options):
    """Resolve UTC bounds in the same statement that checks session identity."""
    return archive.select(key, utc=(start, end), **options)


def review(path, key, start, end):
    return Archive(path).window_result(key, "events", utc=(start, end))
