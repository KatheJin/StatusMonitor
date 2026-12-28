"""One explicitly started, window-owned series. Never resume authority from disk."""
from collections import deque
from contextlib import closing, nullcontext
from hashlib import sha256
from ipaddress import IPv4Address
import json
from pathlib import Path
import shutil
import sqlite3
import threading
from time import monotonic, time
from urllib.parse import urlsplit
from uuid import uuid4

from reporting import active_network as network
from reporting.connection_environment import proxy_settings
from reporting.network_fixture import service
from reporting.observer_gateway import website

APP = 0x534D4354
CAP = 96 * 1024**2
ROWS = 75000
AGE = 7 * 86400
FILES = {"series.db", "series.db-journal"}
COST = {"host": 0, "loopback": 2, "gateway": 1, "public": 3}


HOUR = 3600


class RollingBudget:
    """A non-refundable limit in any trailing hour, measured on the monotonic clock."""
    def __init__(self, maximum):
        self.maximum = maximum
        self.times = deque()

    def take(self, now):
        while self.times and self.times[0] <= now - HOUR:
            self.times.popleft()
        if len(self.times) >= self.maximum:
            return False
        self.times.append(now)
        return True


def validate(spec):
    if not isinstance(spec, dict) or set(spec) != {"scope", "seconds", "cadence", "target", "budget", "consent"}:
        raise ValueError("options")
    scope, duration, cadence, budget = (spec[k] for k in ("scope", "seconds", "cadence", "budget"))
    if (scope not in COST or spec["consent"] is not True or
            any(type(x) is not int for x in (duration, cadence, budget)) or
            duration not in (0, 60, 900, 3600, 86400) or cadence not in (5, 10, 15, 30, 60, 300)
            or cadence > (duration or HOUR) or duration % cadence or (scope == "public" and cadence < 10)
            or (duration != 60 and scope != "host" and cadence < 15)
            or budget != (duration or HOUR) // cadence * COST[scope] or budget > 4320):
        raise ValueError("budget")
    url = website(spec["target"]) if scope == "public" else ""
    if not url and spec["target"] != "":
        raise ValueError("target")
    return dict(spec, target=url)


def connect(path):
    db = sqlite3.connect(path, timeout=2)
    try:
        db.execute("PRAGMA trusted_schema=OFF")
        db.execute("PRAGMA foreign_keys=ON")
        db.execute("PRAGMA secure_delete=ON")
        page = db.execute("PRAGMA page_size").fetchone()[0]
        db.execute(f"PRAGMA max_page_count={CAP // page}")
        return db
    except BaseException:
        db.close()
        raise


def prune(db, now):
    from desktop import quality_store
    quality_store.prune(db, now)
    db.execute("DELETE FROM points WHERE at < ?", (now - AGE,))
    db.execute("DELETE FROM points WHERE seq <= (SELECT MAX(seq)-? FROM points)", (ROWS,))
    # Reclaim space before the hard cap even on hosts with many adapters.
    occupied = db.execute("PRAGMA page_count").fetchone()[0] - db.execute("PRAGMA freelist_count").fetchone()[0]
    if occupied * db.execute("PRAGMA page_size").fetchone()[0] > CAP - 1024**2:
        db.execute("DELETE FROM points WHERE seq IN (SELECT seq FROM points ORDER BY seq LIMIT 256)")
    db.execute("DELETE FROM sessions WHERE state!='running' AND "
               "((COALESCE(end,start) < ? AND NOT EXISTS "
               "(SELECT 1 FROM points WHERE points.id=sessions.id) AND NOT EXISTS "
               "(SELECT 1 FROM q_minute WHERE q_minute.id=sessions.id)) OR rowid IN "
               "(SELECT rowid FROM sessions ORDER BY rowid DESC LIMIT -1 OFFSET 512))", (now - AGE,))


def setup(path):
    if path.exists() and path.stat().st_size > CAP:
        raise ValueError("size")
    with closing(connect(path)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        app = db.execute("PRAGMA application_id").fetchone()[0]
        version = db.execute("PRAGMA user_version").fetchone()[0]
        if app == version == 0 and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
            db.execute(f"PRAGMA application_id={APP}")
            db.execute("PRAGMA user_version=1")
            db.execute("CREATE TABLE sessions(id TEXT PRIMARY KEY, start REAL, scope TEXT, target TEXT, "
                       "cadence INTEGER, seconds INTEGER, budget INTEGER, spent INTEGER, state TEXT, end REAL)")
            db.execute("CREATE TABLE points(seq INTEGER PRIMARY KEY AUTOINCREMENT, id TEXT REFERENCES "
                       "sessions(id) ON DELETE CASCADE, at REAL, kind TEXT, data TEXT)")
            db.execute("CREATE INDEX series_time ON points(id,at)")
            db.execute("CREATE INDEX expiry ON points(at)")
        elif app != APP or version != 1 or db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
            raise ValueError("series_archive")
        from desktop import quality_store
        quality_store.schema(db)
        # A stale session never acquires new authority. Do not count downtime as observation.
        db.execute("UPDATE sessions SET state='interrupted', end=COALESCE(end, "
                   "(SELECT latest FROM q_profile WHERE q_profile.id=sessions.id), "
                   "(SELECT MAX(at) + 0.001 FROM points WHERE points.id=sessions.id),start) "
                   "WHERE state='running'")
        prune(db, time())


def point(db, key, at, kind, data):
    db.execute("INSERT INTO points(id,at,kind,data) VALUES(?,?,?,?)",
               (key, at, kind, json.dumps(data, allow_nan=False, separators=(",", ":"))))


class End(Exception):
    pass


def path_identity(scope, address=None):
    from desktop.counters import physical
    from reporting.windows_network import destination
    route = network.route()
    if route.get("quality") == "missing":
        raise End("offline")
    index = route.get("interface_index")
    identity = physical(identity=True).get(index)
    if not index or not identity:
        raise End("route")
    if scope == "public":
        flags = proxy_settings()
        if (flags["system_proxy"] is not False or flags["pac"] is not False
                or flags["winhttp"] != "direct"):
            raise End("proxy")
    gateway = route["gateway"]
    if scope == "gateway" and not any(IPv4Address(gateway) in subnet for subnet in network.PRIVATE_NETS):
        raise End("route")
    if destination(address or gateway)["index"] != index:
        raise End("route")
    return index, gateway, identity


def echo(address):
    # One echo. The one-shot engine's private-only three-packet policy stays separate.
    from reporting import windows_network as win
    import ctypes as c
    handle = win.open_echo()
    if handle in (None, c.c_void_p(-1).value):
        return {"echo": "unknown", "echo_reason": "permission" if c.get_last_error() == 5 else "unavailable"}
    try:
        payload = c.create_string_buffer(32)
        buf = c.create_string_buffer(256)
        ip = int.from_bytes(IPv4Address(address).packed, "little")
        count = win.send_echo(handle, ip, payload, 32, None, buf, len(buf), 800)
        code = win.dword.from_buffer(buf, 4).value if count else c.get_last_error()
        if count and not code and win.dword.from_buffer(buf).value == ip:
            return dict(echo="reply", rtt=win.dword.from_buffer(buf, 8).value)
        if code == 5:
            return {"echo": "unknown", "echo_reason": "permission"}
        return {"echo": "timeout" if code == 11010 else "unreachable" if code in range(11002, 11006) else "unknown"}
    finally:
        win.close_echo(handle)


def probe(spec, route, spend, fixture):
    scope = spec["scope"]
    data = {}
    if scope == "host":
        return data
    if scope == "gateway":
        spend()
        return echo(route[1])
    if scope == "loopback":
        spend()
        data.update(echo("127.0.0.1"))
        spend()
        sample = network.target_result("local", fixture, "local", {})
    else:
        spend()
        dns = network.resolve_a(urlsplit(spec["target"]).hostname)
        data["dns"] = dns["outcome"]
        data["dns_ms"] = dns["elapsed_ms"]
        if dns["outcome"] != "resolved":
            return data
        address = dns["address"]
        if not network.usable_public(address):
            raise End("scope")
        spend(address)
        data["path"] = sha256(repr((route, address)).encode()).hexdigest()
        data.update(echo(address))
        spend(address)
        sample = network.target_result("site", spec["target"], "external", dns)
        if path_identity(scope, address) != route:
            raise End("route")
    data.update({k: sample[k] for k in ("status", "quality", "outcome", "http_up")})
    data.update({k: v for k, v in sample["timings"].items() if k != "dns_ms"})
    return data


class StopSignal(threading.Event):
    """The first cancellation closes the sampling window, before any flush or joins."""
    def __init__(self):
        super().__init__()
        self.admission = threading.Lock()
        self.requested = None

    def set(self):
        with self.admission:
            if self.requested is None:
                self.requested = monotonic()
            super().set()

    def clear(self):
        with self.admission:
            self.requested = None
            super().clear()


class Monitor:
    def __init__(self, path, counters=None):
        self.path = Path(path)
        setup(self.path)
        self.lock = threading.RLock()
        self.external = None
        self.power_epoch = 0
        self.thread = None
        self.closed = False
        self.stop = StopSignal()
        self.reset = threading.Event()
        self.counters = counters
        self.error = None

    def running(self):
        return self.thread is not None and self.thread.is_alive()

    def start(self, options, *, owner=None, expected_pin=None):
        from desktop import quality, quality_store
        multi = isinstance(options,dict) and options.get("scope") == "quality"
        spec = quality.validate(options) if multi else validate(options)
        with self.lock:
            if self.running() or self.closed:
                raise ValueError("busy")
            if shutil.disk_usage(self.path.parent).free < CAP:
                raise OSError("free_space")
            self.last_report = None
            self.rehearsal = bool(spec.get("rehearsal"))
            if multi:
                self.pin = quality.REHEARSAL if spec.get("rehearsal") else quality.initial_route()
                if owner is not None and self.pin != expected_pin:
                    raise End("reconfirm")
            self.stop.clear()
            self.reset.clear()
            self.error = None
            self.key = uuid4().hex
            self.schedule = None
            self.requested_at = monotonic()
            if owner is not None and self.requested_at >= owner.expires:
                raise End("expired")
            start = time()
            with closing(connect(self.path)) as db, db:
                db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,0,'running',NULL)",
                           (self.key, start, spec["scope"], spec.get("target",spec.get("label","")), spec["cadence"],
                            spec["seconds"], spec["budget"]))
                # Enforce the session cap in the same transaction as insertion.
                prune(db, start)
                if multi:
                    quality_store.register(db,self.key,spec,self.pin,start)
            self.external = owner
            self.thread = threading.Thread(target=self.run, args=(spec, start), daemon=True)
            if owner is not None:
                owner.key, owner.worker, owner.started = self.key, self.thread, self.requested_at
            try:
                self.thread.start()
            except RuntimeError:
                with closing(connect(self.path)) as db, db:
                    db.execute("UPDATE sessions SET state='interrupted',end=start WHERE id=?", (self.key,))
                raise
            return {"session": self.key}

    def request_stop(self, owner=None):
        with self.lock:
            if owner is not None and (self.external is not owner or self.thread is not owner.worker
                                      or self.key != owner.key):
                return False
            if self.running():
                self.stop.set()
            return True

    def power(self, kind):
        with self.lock:
            if kind in ("suspend", "resume"):
                self.power_epoch += 1
            if self.running() and kind in ("suspend", "resume"):
                self.reset.set()
                with closing(connect(self.path)) as db, db:
                    point(db, self.key, time(), kind, {})
            return {}

    def clear(self):
        with self.lock:
            if self.running() or self.closed:
                raise ValueError("busy")
            with closing(connect(self.path)) as db:
                with db:
                    db.execute("DELETE FROM sessions")
                    self.last_report = None
                db.execute("VACUUM")
        return {"cleared": True}

    def close(self):
        with self.lock:
            self.closed = True
            self.stop.set()
        if self.thread:
            self.thread.join(1)

    def run(self, spec, start):
        state = "complete"
        try:
            if self.counters is None:
                from desktop.counters import Counters
                self.counters = Counters
            fixture = service() if spec["scope"] == "loopback" else nullcontext()
            with closing(self.counters()) as host, closing(connect(self.path)) as db, fixture as url:
                if spec["scope"]=="quality":
                    from desktop import quality, quality_store
                    writer = quality_store.Writer(db,self.key,spec,start,self.path)
                    quality.collect(self,spec,host,self.pin,writer)
                else:
                    self.collect(db, spec, host, url, start)
        except End as why:
            state = str(why)
        except (OSError, ValueError, sqlite3.Error, OverflowError):
            state = "unavailable"
        except Exception:
            state = "interrupted"
        finally:
            try:
                with closing(connect(self.path)) as db, db:
                    if self.schedule is not None:
                        # Replies already in flight can complete after the stop boundary.
                        self.schedule.finish(db, self.key)
                        finished = self.schedule.start + self.schedule.active
                        db.execute("UPDATE sessions SET state=?,end=? WHERE id=?", (state, finished, self.key))
                    else:
                        finished = time()
                        if spec["seconds"]:
                            finished = min(finished, start+spec["seconds"])
                        db.execute("UPDATE sessions SET state=?,end=max(?,start) WHERE id=?",
                                   (state, finished, self.key))
            except (OSError, sqlite3.Error):
                self.error = "storage"
            with self.lock:
                if self.external is not None:
                    self.external.finish(state, self.error, self.stop.requested)

    def collect(self, db, spec, host, url, start):
        cadence, duration, scope = spec["cadence"], spec["seconds"], spec["scope"]
        origin = monotonic() - max(0, time() - start)
        deadline = origin + duration if duration else float("inf")
        limit = start + duration if duration else float("inf")
        hourly = RollingBudget(spec["budget"])
        route = path_identity(scope) if scope in ("public", "gateway") else None
        count = 0

        def spend(address=None):
            nonlocal count
            try:
                if route and path_identity(scope, address) != route:
                    raise End("route")
            except (OSError, ValueError):
                raise End("route") from None
            if self.stop.is_set():
                raise End("stopped")
            if self.reset.is_set():
                raise End("power")
            if time() >= limit or monotonic() >= deadline or (duration and count >= spec["budget"]):
                raise End("limit")
            if not duration and not hourly.take(monotonic()):
                raise End("limit")
            # Reserve before dispatch. A crash cannot cause replay or refund.
            count += 1
            with db:
                db.execute("UPDATE sessions SET spent=? WHERE id=?", (count, self.key))
            # A pending write may have waited for a reader. Re-check authority after it commits.
            if self.stop.is_set() or self.reset.is_set():
                raise End("stopped" if self.stop.is_set() else "power")
            if time() >= limit or monotonic() >= deadline:
                raise End("limit")

        slot, previous = 0, None
        while not duration or slot * cadence < duration:
            if self.stop.wait(max(0, origin + slot * cadence - monotonic())):
                raise End("stopped")
            at = time()
            elapsed = monotonic() - origin
            gap = self.reset.is_set() or (previous is not None and
                                         (at <= previous or at - previous > 1.5 * cadence))
            if gap or abs(at - start - elapsed) > 3:
                with db:
                    point(db, self.key, at, "gap", {"since": previous})
                if abs(at - start - elapsed) > 3 or at < start:
                    raise End("clock")
                if route:
                    raise End("power" if self.reset.is_set() else "gap")
                self.reset.clear()
            if at >= limit or elapsed >= duration:
                return
            if shutil.disk_usage(self.path.parent).free < CAP:
                raise End("storage")
            sample = host.sample(cadence, gap)
            try:
                sample["network"] = probe(spec, route, spend, url)
            except End as exc:
                sample["network"] = {"missing": str(exc)}
                if duration or str(exc) != "limit":
                    raise
            except (OSError, ValueError):
                sample["network"] = {"missing": "unavailable"}
            finally:
                sample["ended"] = time()
                if self.reset.is_set() or not 0 <= sample["ended"] - at <= cadence:
                    sample["network"] = {"missing": "gap"}
                with db:
                    point(db, self.key, at, "sample", sample)
                    prune(db, at)
            previous = at
            slot = max(slot + 1, int((monotonic() - origin) // cadence) + 1)
        if self.stop.wait(max(0, deadline - monotonic())):
            raise End("stopped")
