"""Explicit, single-run paths. Browser input selects only a server-owned plan."""
from contextlib import ExitStack
from dataclasses import dataclass
import re
import sys
from time import monotonic, time
from urllib.parse import urlsplit

from reporting import active_network as net
from reporting.connection_environment import proxy_settings
from reporting.proxy_fixture import proxy_service

CONTRACT = "observer-path-v1"
KINDS = ("system", "http", "socks5h")


def proxy_endpoint(value):
    match = re.fullmatch(r"(http|socks5h)://127\.0\.0\.1:([1-9][0-9]{0,4})", value)
    if not match or int(match[2]) > 65535:
        raise ValueError("Expected http or socks5h and a numeric loopback endpoint without credentials")
    return match[1], int(match[2])


@dataclass(frozen=True)
class Policy:
    profile: str
    endpoints: tuple[str, ...] = ()
    allow_system: bool = False

    def __post_init__(self):
        schemes = [proxy_endpoint(p)[0] for p in self.endpoints]
        if len(schemes) != len(set(schemes)):
            raise ValueError("Choose one endpoint per proxy protocol")
        if self.profile == "path-once" and not (self.endpoints or self.allow_system):
            raise ValueError("Explicit path authorization required")
        if self.profile != "path-once" and (self.endpoints or self.allow_system):
            raise ValueError("Operator endpoints require path-once mode")

    def choices(self):
        if self.profile == "lab":
            return ["standard", "inspect", *KINDS, "compare"]
        if self.profile != "path-once":
            return ["standard"]
        choices = (["system"] if self.allow_system else []) + [proxy_endpoint(p)[0] for p in self.endpoints]
        return choices + (["compare"] if len(choices) > 1 else [])

    def plan(self, choice):
        choices = self.choices()
        if choice not in choices:
            raise ValueError("Path outside startup scope")
        if choice == "standard":
            return self.profile
        kinds = [k for k in KINDS if k in choices] if choice == "compare" else [choice]
        return self.profile + "/" + "+".join(kinds)


def environment():
    try:
        flags = proxy_settings()
    except OSError:
        flags = dict(system_proxy=None, pac=None, auto_detect=None, winhttp=None)
    try:
        vpn = net.windows("vpn") if sys.platform == "win32" else {}
    except net.FAILURES:
        vpn = {}
    return dict(**flags, route=net.route(), vpn_adapters=vpn.get("adapters"),
                connected_profiles=vpn.get("connected_profiles"), application_path="unknown")


def stages(plan):
    if plan.endswith("/inspect"):
        return ("environment", "summary")
    return ("environment", *plan.split("/")[1].split("+"), "summary")


def probe(target, url, zone, kind, endpoint, *, check_budget=None):
    if kind not in KINDS or (kind == "system" and endpoint is not None):
        raise ValueError("Invalid path")
    if kind != "system" and (not endpoint or proxy_endpoint(endpoint)[0] != kind):
        raise ValueError("Missing or incompatible approved proxy")
    begin = net.now()
    dns = {"outcome": "literal", "elapsed_ms": None}
    if kind == "system":
        if zone == "external":
            dns = net.resolve_a(target + ".")
            if check_budget:
                check_budget()
        result = net.target_result(target, url, zone, dns)
    else:
        sample = net.network_path.measure({"url": url, "zone": zone}, proxy=endpoint)
        outcome = sample["outcome"] or sample["reason"]
        confirmed = sample.get("proxy_peer") and outcome in {"http_ok", "http_redirect", "http_status_error"}
        dns = {"outcome": "delegated" if confirmed else "delegation_unconfirmed", "elapsed_ms": None}
        result = dict(outcome=outcome, status=sample["status"], timings=sample["timings"],
                      quality="observed" if sample["outcome"] else "missing",
                      proxy_peer=sample.get("proxy_peer"))
    return dict(**{k: result.get(k) for k in ("outcome","status","timings","quality","proxy_peer")},
                target=target, zone=zone, method="HEAD", path=kind, started=begin, ended=net.now(),
                dns={"responsibility": "proxy" if kind != "system" else "literal" if zone == "loopback" else "os",
                     "outcome": dns["outcome"], "elapsed_ms": dns["elapsed_ms"]})


def comparison(rows):
    dns_failures = {"name_not_found", "resolver_failure", "resolver_timeout"}
    if not rows or any(r["quality"] != "observed" and r["outcome"] not in dns_failures for r in rows):
        return "insufficient"
    if len({(r["outcome"], r["status"]) for r in rows}) > 1:
        return "paths_differ"
    if all(r["outcome"] in {"http_ok", "http_redirect"} for r in rows):
        return "path_responded"
    return "path_issue"


def perform(policy, plan, publish):
    # Validate the complete plan before opening even a fixture socket.
    if plan not in {policy.plan(c) for c in policy.choices() if c != "standard"}:
        raise ValueError("Unapproved path plan")
    lab = policy.profile == "lab"
    start, wall = monotonic(), time()

    def budget():
        if monotonic() - start >= 90 or not 0 <= time() - wall < 90:
            raise TimeoutError("Path run expired")

    def emit(key, data):
        publish(key, dict(**data, observed_utc=net.now()))

    endpoints = {proxy_endpoint(p)[0]: p for p in policy.endpoints}
    emit("environment", dict(**environment(), endpoints=endpoints, version=CONTRACT,
                             observer=net.network_path.vantage()))
    if plan.endswith("/inspect"):
        emit("summary", dict(code="env_limit", elapsed_ms=round((monotonic() - start) * 1000, 1)))
        return
    with ExitStack() as stack:
        fixture = stack.enter_context(net.service()) if lab else None
        targets = ("fixture",) if lab else net.PUBLIC
        results = {t: [] for t in targets}
        for kind in stages(plan)[1:-1]:
            budget()
            endpoint = endpoints.get(kind)
            if lab and kind != "system":
                endpoint = stack.enter_context(proxy_service(kind, fixture))
            samples = []
            for target in targets:
                budget()
                url = fixture if lab else f"https://{target}/"
                if lab and kind != "system":
                    url = f"http://fixture.invalid:{urlsplit(fixture).port}/"
                row = probe(target, url, "loopback" if lab else "external", kind, endpoint, check_budget=budget)
                samples.append(row)
                results[target].append(row)
            emit(kind, dict(samples=samples))
        budget()
        outcomes = {t: comparison(rows) for t, rows in results.items()}
        code = next(k for k in ("paths_differ", "insufficient", "path_issue", "path_responded") if k in outcomes.values())
        emit("summary", dict(code=code, targets=outcomes, elapsed_ms=round((monotonic() - start) * 1000, 1)))
