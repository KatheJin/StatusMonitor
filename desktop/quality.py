"""Explicit multi-target grants. Independent monotonic lanes, no durable authority."""
from collections import deque
from hashlib import sha256
from ipaddress import IPv4Address
import queue
import re
from statistics import median
from threading import Event, Lock, Thread
from time import monotonic, time
from urllib.parse import urlsplit

from desktop import monitor as m
from reporting import active_network as network
from reporting.observer_gateway import website

REHEARSAL = (0, "127.0.0.1", "rehearsal")
ECHOES = ("gateway", "ref1", "ref2", "custom")
NO_REPLY = ("timeout", "unreachable")
VALID = ("reply", *NO_REPLY)
DURATIONS = (0, 60, 900, 3600, 86400)
OPTIONS = {"scope", "seconds", "cadence", "hostStep", "refs", "custom", "site", "https",
           "budget", "consent", "label"}


def validate(spec):
    if (not isinstance(spec, dict) or set(spec) != OPTIONS or spec["scope"] != "quality"
            or spec["consent"] is not True or type(spec["https"]) is not bool
            or any(type(spec[k]) is not int for k in ("seconds", "cadence", "hostStep", "budget"))
            or spec["seconds"] not in DURATIONS or spec["cadence"] not in (1, 2, 3, 4, 5)
            or spec["hostStep"] not in (5, 10, 15)
            or not isinstance(spec["label"], str) or not re.fullmatch(r"[\w .()\-]{0,32}", spec["label"])
            or not isinstance(spec["refs"], list) or len(spec["refs"]) not in (0, 2)
            or not isinstance(spec["custom"], str) or not isinstance(spec["site"], str)):
        raise ValueError("quality_options")
    if spec["refs"] == [] and not (spec["site"] or spec["custom"] or spec["https"]):
        if spec["seconds"] != 60 or spec["cadence"] != 1 or spec["budget"] != 180:
            raise ValueError("rehearsal")
        return dict(spec, label="", rehearsal=True, refs=["127.0.0.1"] * 2)
    refs = spec["refs"]
    ips = refs + ([spec["custom"]] if spec["custom"] else [])
    if (not all(network.usable_public(ip) and str(IPv4Address(ip)) == ip for ip in ips)
            or len(set(ips)) != len(ips) or refs[0].rsplit(".", 1)[0] == refs[1].rsplit(".", 1)[0]):
        raise ValueError("distinct_public_ipv4")
    site = website(spec["site"]) if spec["site"] else ""
    if spec["https"] and not site:
        raise ValueError("https_site")
    # Each lane has a non-transferable share. Unused budget never accumulates.
    cost = 3600 + len(ips) * (3600 // spec["cadence"]) + (60 * (1 + spec["https"]) if site else 0)
    if spec["budget"] != cost:
        raise ValueError("quality_grant")
    return dict(spec, site=site, label=spec["label"].strip())


def lanes(spec):
    return {"gateway": 1, "ref1": spec["cadence"], "ref2": spec["cadence"],
            **({"custom": spec["cadence"]} if spec["custom"] else {}),
            "host": spec["hostStep"], **({"web": 60} if spec["site"] else {})}


def targets(spec):
    return dict(gateway="gateway", ref1=spec["refs"][0], ref2=spec["refs"][1],
                custom=spec["custom"], web=spec["site"], host="host")


def route_key(pin):
    return sha256(repr(pin).encode()).hexdigest()


def initial_route():
    pin = m.path_identity("public")
    if isinstance(pin[2], tuple) and not any(pin[2][1]):
        raise m.End("route")
    if not any(IPv4Address(pin[1]) in net for net in network.PRIVATE_NETS):
        raise m.End("route")
    return pin


class Baseline:
    """A robust walking reference. Do not train away a persistent step during an incident."""
    def __init__(self, recent=()):
        self.values = deque(recent, maxlen=120)
        self.refresh()

    def refresh(self):
        self.center = self.limit = None
        if len(self.values) >= 10:
            self.center = median(self.values)
            deviation = median(abs(v - self.center) for v in self.values)
            self.limit = self.center + max(8, self.center * .5, 6 * deviation)

    def mark(self, row):
        if row["status"] != "reply":
            return
        rtt = row["rtt"]
        row["baseline"], row["threshold"] = self.center, self.limit
        row["spike"] = self.limit is not None and rtt > self.limit
        if not row["spike"]:
            self.values.append(rtt)
            self.refresh()


class Guard:
    """Block on any identity change. A missing route alone may recover on the exact pin."""
    def __init__(self, pin, stop, reset, deadline):
        self.pin, self.stop, self.reset, self.deadline = pin, stop, reset, deadline
        self.blocked = Event()
        self.lock = Lock()
        self.spent = 0
        self.cancelled = None

    def check(self, address=None):
        if self.pin == REHEARSAL:
            return
        if self.reset.is_set():
            self.blocked.set()
        if self.blocked.is_set():
            raise m.End("reconfirm")
        try:
            current = m.path_identity("public", address)
        except m.End as error:
            if str(error) == "offline":
                raise
            self.blocked.set()
            raise m.End("reconfirm") from None
        except (ValueError, OSError):
            self.blocked.set()
            raise m.End("reconfirm") from None
        if current != self.pin:
            self.blocked.set()
            raise m.End("reconfirm")

    def reserve(self, budget, address=None):
        self.check(address)
        with self.lock:
            now = monotonic()
            if self.stop.is_set() or (self.cancelled and self.cancelled.is_set()) or now >= self.deadline:
                raise m.End("stopped")
            if self.blocked.is_set() or self.reset.is_set():
                raise m.End("reconfirm")
            if not budget.take(now):
                raise m.End("limit")
            self.spent += 1


def measure(role, spec, guard, budget):
    if role != "web":
        ip = guard.pin[1] if role == "gateway" or guard.pin == REHEARSAL else targets(spec)[role]
        guard.reserve(budget, ip)
        result = m.echo(ip)
        guard.check(ip)
        status = result.get("echo_reason") or result["echo"]
        return dict(status="unknown" if status == "unavailable" else status, rtt=result.get("rtt"))
    guard.reserve(budget)
    dns = network.resolve_a(urlsplit(spec["site"]).hostname)
    guard.check()
    row = {"dns": dns["outcome"], "dns_ms": dns.get("elapsed_ms"), "status": "dns"}
    if dns["outcome"] != "resolved" or not spec["https"]:
        return row
    if not network.usable_public(dns["address"]):
        return dict(row, status="scope")
    guard.reserve(budget, dns["address"])
    result = network.target_result("site", spec["site"], "external", dns)
    guard.check(dns["address"])
    return dict(row, status="https", http=result["status"], ok=result["http_up"],
                outcome=result["outcome"], timings=result["timings"])


def next_slot(slot, elapsed, step):
    # Missed deadlines are holes. A slow completion never queues another round.
    return max(slot + step, (int(elapsed // step) + 1) * step)


def run_lane(role, step, spec, origin, start, guard, sink, host=None):
    budget = m.RollingBudget((3600 // step) * (2 if role == "web" and spec["https"] else 1))
    slot, previous = 0, None
    while not spec["seconds"] or slot < spec["seconds"]:
        if guard.stop.wait(max(0, origin + slot - monotonic())):
            return
        began, at = monotonic(), time()
        if began >= guard.deadline:
            return
        if abs(at - start - (began - origin)) > 3:
            guard.blocked.set()
            raise m.End("clock")
        if began - origin - slot >= step:
            slot = int((began - origin) // step) * step
        try:
            if role == "host":
                values = host.sample(step, previous is None or began - previous > step * 1.5)
                row = dict(status="host", **values)
            else:
                row = measure(role, spec, guard, budget)
        except m.End as exc:
            if str(exc) == "stopped":
                return
            row = dict(status=str(exc))
        except PermissionError:
            row = dict(status="permission")
        except (ValueError, OSError):
            row = dict(status="unknown")
        end = time()
        row.update(role=role, slot=slot, at=at, ended=end, elapsed=round((monotonic() - began)*1000, 2))
        sink.put_nowait(row)
        previous = began
        slot = next_slot(slot, monotonic() - origin, step)
        if role != "host" and origin+slot-began < .8*step:
            slot += step


def collect(mon, spec, host, start, pin, write):
    """Only this consumer writes SQLite. Abort rather than lose evidence on overload."""
    origin = monotonic() - max(0, time() - start)
    end = origin + spec["seconds"] if spec["seconds"] else float("inf")
    # A token is never reused by a later session, even if a DNS call is still unwinding.
    guard = Guard(pin, Event(), mon.reset, end)
    guard.cancelled = mon.stop
    inbox = queue.Queue(256)
    errors = queue.SimpleQueue()

    def worker(role, step):
        try:
            run_lane(role, step, spec, origin, start, guard, inbox, host if role == "host" else None)
        except Exception as error:
            errors.put(error)
            guard.stop.set()

    threads = [Thread(target=worker, args=pair, daemon=True) for pair in lanes(spec).items()]
    try:
        for t in threads:
            t.start()
        while not mon.stop.is_set() and monotonic() < end and errors.empty():
            mon.stop.wait(min(1, max(0, end-monotonic())))
            batch = [inbox.get_nowait() for _ in range(inbox.qsize())]
            if batch:
                write(batch, guard.spent)
            if guard.blocked.is_set():
                mon.error = "reconfirm"
    finally:
        guard.stop.set()
        for t in threads:
            if t.ident is not None:
                t.join(1)
        batch = [inbox.get_nowait() for _ in range(inbox.qsize())]
        if batch:
            write(batch, guard.spent)
    if not errors.empty():
        raise errors.get()
    if mon.stop.is_set():
        raise m.End("stopped")
