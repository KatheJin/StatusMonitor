"""A single operator-initiated observation from this host. All destinations are server-owned."""

from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
import ipaddress
import json
import math
import re
from pathlib import Path
import statistics
import subprocess
import sys
from time import monotonic, time

from app.http_status import successful_status
from reporting import host, network_path, windows_script as ps
from reporting.connection_environment import proxy_settings
from reporting.host_history import stamp
from reporting.local_network import adapters, link_findings
from reporting.network_fixture import service
from reporting.windows_script import child_env

VERSION = "active-network-v1"
PUBLIC = ("one.one.one.one", "dns.google")
PRIVATE_NETS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
FAILURES = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError)
RESOURCES = {"cpu", "available_memory", "disk_read", "disk_write", "read_latency", "write_latency"}


def now():
    return stamp(datetime.now(timezone.utc))


def windows(mode, *args):
    if sys.platform == "win32" and mode in {"route", "echo", "destination"}:
        from reporting import windows_network
        if mode == "route":
            return windows_network.route()
        if mode == "echo":
            return windows_network.echo(*args)
        return windows_network.destination(*args)
    params = {"Mode": mode}
    if args:
        params["Address"], = args
    value = ps.decode(ps.output("network-route.ps1", params, 12 if mode == "paired" else 7))
    if not isinstance(value, list if mode == "echo" else dict):
        raise ps.ScriptFailure("data_parse_failed")
    return value


def failure_reason(error):
    if isinstance(error, ps.ScriptFailure):
        return str(error)
    if isinstance(error, (subprocess.TimeoutExpired, TimeoutError)):
        return "script_timeout"
    if isinstance(error, (OSError, subprocess.SubprocessError)):
        return "system_interface_unavailable"
    return "data_parse_failed"


def resources():
    try:
        records = host.capture(2, 1)
        measures = {r.metric: asdict(r) for r in records if r.metric in RESOURCES}
        interfaces = adapters(records, datetime.now(timezone.utc))
        return dict(quality="ok" if any(r["quality"] == "ok" for r in measures.values()) else "missing",
                    readings=measures, interfaces=interfaces, observations=link_findings(interfaces))
    except FAILURES as error:
        return dict(quality="missing", reason=failure_reason(error), readings={}, interfaces={}, observations=[])


def route():
    if sys.platform != "win32":
        return {"quality": "unsupported"}
    try:
        row = windows("route")
        if row["quality"] == "ambiguous":
            return {"quality": "ambiguous"}
        if row["quality"] == "missing":
            return {"quality": "missing", "reason": "no_default_route"}
        if row["quality"] != "ok":
            raise ValueError()
        gateway = str(ipaddress.IPv4Address(row["gateway"]))
        index = row["interface_index"]
        if type(index) is int and index > 0:
            adapter = row.get("physical_adapter")
            return dict(quality="ok", interface_index=index, gateway=gateway,
                        physical_adapter=adapter if adapter and re.fullmatch(r"nic-[0-9a-f]{12}", adapter) else None)
    except FAILURES as error:
        return {"quality": "missing", "reason": failure_reason(error)}
    return {"quality": "missing", "reason": "data_parse_failed"}


def echo(address):
    if sys.platform != "win32":
        return {"quality": "unsupported"}
    if address is None:
        return {"quality": "missing"}
    if address != "127.0.0.1" and not any(ipaddress.IPv4Address(address) in n for n in PRIVATE_NETS):
        return {"quality": "out_of_scope"}
    try:
        rows = windows("echo", address)
        if len(rows) != 3 or any(not isinstance(r, dict) or not isinstance(r.get("status"), str) for r in rows):
            raise ValueError("Incomplete echo series")
        replies = [r["ms"] for r in rows if r["status"] == "Success"]
        timeouts = sum(r["status"] == "TimedOut" for r in rows)
        unreachable = sum(r["status"].startswith("Destination") for r in rows)
        known = len(replies) + timeouts + unreachable
        return dict(quality="ok" if known == 3 else "partial", attempts=3, replies=len(replies),
                    timed_out=timeouts, unreachable=unreachable, unknown=3-known,
                    echo_loss_pct=round((3-len(replies))*100/3, 2) if known == 3 else None,
                    median_rtt_ms=statistics.median(replies) if replies else None)
    except FAILURES as error:
        return {"quality": "missing", "reason": failure_reason(error)}


def connection_details():
    """Read configured proxy flags and tunnel candidates without resolving or probing."""
    try:
        flags = proxy_settings()
    except OSError:
        flags = dict(system_proxy=None, pac=None, auto_detect=None, winhttp=None)
    adapters_seen = profiles = None
    reasons = {}
    if sys.platform == "win32":
        try:
            vpn = windows("vpn")
            rows, count = vpn["adapters"], vpn["connected_profiles"]
            if rows is None:
                reasons["vpn_adapters"] = "system_interface_unavailable"
            elif isinstance(rows, list) and len(rows) <= 16 and all(isinstance(r, dict) and
                    type(r.get("index")) is int and r["index"] > 0 and type(r.get("up")) is bool for r in rows):
                adapters_seen = [{"index": r["index"], "up": r["up"]} for r in rows]
            else:
                reasons["vpn_adapters"] = "data_parse_failed"
            if count is None:
                reasons["connected_native_profiles"] = "system_interface_unavailable"
            elif type(count) is int and count >= 0:
                profiles = count
            else:
                reasons["connected_native_profiles"] = "data_parse_failed"
        except FAILURES as error:
            reasons = dict.fromkeys(("vpn_adapters", "connected_native_profiles"), failure_reason(error))
    else:
        reasons = dict.fromkeys(("vpn_adapters", "connected_native_profiles"), "unsupported")
    return dict(**flags, vpn_adapters=adapters_seen, connected_profiles=profiles,
                failure_reasons=reasons, application_path="unknown")


def resolve_a(name):
    if sys.platform == "win32":
        try:
            from reporting.windows_resolver import lookup
            return lookup(name)
        except (OSError, ValueError, ImportError):
            return dict(outcome="unavailable", address=None, elapsed_ms=None,
                        backend="winsock_async", reason="resolver_execution_error")
    return process_lookup(name)


def process_lookup(name):
    """Bound libc lookup latency for the separately deployed Linux observer."""
    began = monotonic()
    try:
        child = Path(__file__).with_name("network_resolver.py")
        raw = subprocess.run([sys.executable, "-I", "-S", str(child), name], env=child_env(),
                             capture_output=True, timeout=12, check=True)
        marker, payload = raw.stdout.splitlines()
        if marker != b"lookup-started":
            raise ValueError("Invalid resolver response")
        row = json.loads(payload)
        if not isinstance(row, dict) or row.get("outcome") not in {"resolved", "name_not_found", "resolver_failure", "resolver_timeout"}:
            raise ValueError("Invalid resolver result")
        elapsed = row.get("elapsed_ms")
        if type(elapsed) not in (int, float) or not math.isfinite(elapsed) or elapsed < 0:
            raise ValueError("Invalid resolver duration")
        if row["outcome"] == "resolved":
            if not isinstance(row.get("address"), str):
                raise ValueError("Missing resolver address")
            ipaddress.IPv4Address(row["address"])
        elif "address" not in row or row["address"] is not None:
            raise ValueError("Unexpected resolver address")
        return row
    except subprocess.TimeoutExpired as error:
        entered = (error.stdout or b"").startswith(b"lookup-started")
        return dict(outcome="unavailable", address=None, elapsed_ms=None,
                    reason="resolver_worker_deadline" if entered else "resolver_start_deadline",
                    worker_elapsed_ms=round((monotonic()-began)*1000, 1))
    except (*FAILURES, OverflowError, RecursionError):
        return dict(outcome="unavailable", address=None, elapsed_ms=None, reason="resolver_execution_error")


def usable_public(address):
    if not isinstance(address, str):
        return False
    try:
        ip = ipaddress.IPv4Address(address)
    except ValueError:
        return False
    return ip.is_global and not ip.is_multicast and not ip.is_reserved and str(ip) != "168.63.129.16"


def destination_check(address, expected_index):
    evidence = dict(checked_utc=now(), resolved_ipv4=address, expected_index=expected_index,
                    selected_index=None, result="route_unconfirmed")
    if sys.platform != "win32":
        return evidence, None
    try:
        row = windows("vpn-destination" if expected_index is not None else "destination", address)
        index = row.get("index")
        if row.get("address") != address or row.get("quality") != "observed" or type(index) is not int or index <= 0:
            return evidence, None
        evidence["selected_index"] = index
        if expected_index is None:
            return {**evidence, "result":"route_observed"}, None
        if index != expected_index or row.get("up_tunnel") is not True:
            return {**evidence, "result":"tunnel_mismatch"}, None
        if not isinstance(row.get("source"), str):
            return {**evidence, "reason":"source_bind_unverified"}, None
        source = ipaddress.IPv4Address(row["source"])
        if source.is_unspecified or source.is_loopback or source.is_multicast or source.is_reserved:
            return evidence, None
        return {**evidence, "result":"tunnel_matched"}, str(source)
    except FAILURES as error:
        return {**evidence, "reason":failure_reason(error)}, None


def skipped(identity, zone, reason):
    return dict(target=identity, zone=zone, outcome=reason, status=None, timings=dict.fromkeys(network_path.STAGES),
                http_up=None, method="HEAD", started=None, ended=None, quality="skipped")


def target_result(identity, url, zone, dns, *, check_route=False, vpn_index=None, check_budget=None):
    public = zone == "external"
    if vpn_index is not None and not public:
        raise ValueError("VPN checks require a pinned external target")
    if public and (dns["outcome"] != "resolved" or not usable_public(dns["address"])):
        outcome = "scope_mismatch" if dns["outcome"] == "resolved" else dns["outcome"]
        return skipped(identity, zone, outcome)
    details, bind = {}, {}
    if public and (check_route or vpn_index is not None):
        route_sample, source = destination_check(dns["address"], vpn_index)
        details["route_check"] = route_sample
        if vpn_index is not None:
            if source is None:
                return {**skipped(identity, zone, route_sample["result"]), **details}
            bind["source_ipv4"] = source
        if check_budget:
            check_budget()
    sample = network_path.measure({"url": url, "zone": zone}, resolved_ipv4=dns["address"] if public else None, **bind)
    if details:
        details["peer_matches_pin"] = sample.get("peer_matches_pin")
        if bind:
            details["source_matches_bind"] = sample.get("source_matches_bind")
    return dict(**details, target=identity, zone=zone, method="HEAD", started=sample["started"], ended=sample["ended"],
                outcome=sample["outcome"] or sample["reason"], status=sample["status"], timings=sample["timings"],
                quality="observed" if sample["outcome"] else "missing",
                http_up=successful_status(sample["status"]) if sample["outcome"] in
                {"http_ok", "http_redirect", "http_status_error"} else None)


def conclusion(results):
    if len(results) == 2 and all(r["http_up"] is True for r in results):
        return "both_responded"
    if any(r["http_up"] is True for r in results):
        return "different_results"
    if any(r["quality"] == "observed" for r in results):
        return "check_paths"
    return "insufficient"


def check_vpn_profile(profile, vpn_index):
    if profile == "vpn-once":
        if type(vpn_index) is int and 0 < vpn_index < 2**31:
            return
        raise ValueError("VPN mode requires an explicit interface index")
    if vpn_index is not None:
        raise ValueError("The VPN interface option requires VPN mode")


def perform(profile, publish, *, vpn_index=None):
    check_vpn_profile(profile, vpn_index)
    vpn = profile == "vpn-once"
    if profile not in {"lab", "gateway", "internet-once", "vpn-once"}:
        raise ValueError("Unknown profile")
    begin = monotonic()
    wall_start = time()

    def budget():
        # A sleeping host may resume with an old approval and old DNS/route observations.
        if monotonic() - begin >= 90 or not 0 <= time() - wall_start < 90:
            raise TimeoutError("Run time budget expired")

    def emit(stage, data):
        publish(stage, {**data, "observed_utc": now()})

    # Ordinary internet probes do not depend on optional PowerShell counters
    # or a VPN inventory. Collect that context afterwards so cold CIM startup
    # cannot prevent the user from seeing DNS and transport evidence.
    defer_context = profile == "internet-once"
    if not defer_context:
        emit("resources", resources())
    budget()
    active_route = {**route(), "observed_utc": now()}
    connection = {} if defer_context else connection_details()
    publish("route", {**active_route, "connection": connection, **({"expected_vpn_index": vpn_index} if vpn else {})})
    local_targets = profile in {"lab", "gateway"}
    address = "127.0.0.1" if profile == "lab" else active_route.get("gateway")
    # An on-link, loopback or public default next hop cannot authorize gateway traffic.
    if profile != "lab" and address == "127.0.0.1":
        address = None
    budget()
    emit("icmp", {"quality":"skipped", "scope":"vpn_no_echo"} if vpn else
         {**echo(address), "scope": "loopback" if profile == "lab" else "gateway"})
    with ExitStack() as stack:
        if local_targets:
            endpoints = [(role, stack.enter_context(service()), "loopback") for role in ("target", "control")]
        else:
            endpoints = [(name, f"https://{name}/", "external") for name in PUBLIC]
        resolved = {}
        tunnel_ready = any(a["index"] == vpn_index and a["up"] for a in connection.get("vpn_adapters") or ())
        for identity, _, _ in endpoints:
            budget()
            if vpn and not tunnel_ready:
                resolved[identity] = dict(outcome="vpn_not_ready", address=None, elapsed_ms=None)
            else:
                resolved[identity] = (dict(outcome="not_tested", address=None, elapsed_ms=None) if local_targets
                                      else resolve_a(identity + "."))
            resolved[identity]["observed_utc"] = now()
        dns_rows = {}
        for name, answer in resolved.items():
            dns_rows[name] = {field: answer[field] for field in ("outcome", "elapsed_ms", "observed_utc")}
            for field in ("reason", "worker_elapsed_ms", "backend", "native_code"):
                if field in answer:
                    dns_rows[name][field] = answer[field]
            if not local_targets and answer["outcome"] == "resolved" and usable_public(answer["address"]):
                dns_rows[name]["resolved_ipv4"] = answer["address"]
        emit("dns", {"scope": "os_resolver", "targets": dns_rows})
        paths = []
        for role, (identity, url, zone) in zip(("target", "control"), endpoints):
            budget()
            outcome = target_result(identity, url, zone, resolved[identity], check_route=not local_targets,
                                    vpn_index=vpn_index, check_budget=budget)
            paths.append(outcome)
            emit(role, outcome)
    budget()
    if defer_context:
        connection = connection_details()
        publish("route", {**active_route, "connection": connection, "connection_observed_utc": now()})
        emit("resources", resources())
        budget()
    withheld = vpn and any(r["quality"] == "skipped" for r in paths)
    emit("summary", dict(code="vpn_withheld" if withheld else conclusion(paths), elapsed_ms=round((monotonic()-begin)*1000, 1)))
