"""A single operator-initiated observation from this host. All destinations are server-owned."""

from contextlib import ExitStack
from dataclasses import asdict
from datetime import datetime, timezone
import ipaddress
import json
import os
import re
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
from time import monotonic, time

from app.http_status import successful_status
from reporting import host, network_path
from reporting.connection_environment import proxy_settings
from reporting.host_history import stamp
from reporting.local_network import adapters, link_findings
from reporting.network_fixture import service

VERSION = "active-network-v1"
PUBLIC = ("one.one.one.one", "dns.google")
PRIVATE_NETS = tuple(map(ipaddress.ip_network, ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")))
FAILURES = (OSError, subprocess.SubprocessError, ValueError, KeyError, TypeError, IndexError)
RESOURCES = {"cpu", "available_memory", "disk_read", "disk_write", "read_latency", "write_latency"}


def now():
    return stamp(datetime.now(timezone.utc))


def child_env():
    return {k: os.environ[k] for k in ("SystemRoot", "WINDIR", "PATH", "TMP", "TEMP", "LANG") if k in os.environ}


def windows(mode, *args):
    # Use the same installed PowerShell runtime as the existing host sampler.
    shell = shutil.which("pwsh.exe") or Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = Path(__file__).resolve().parents[1] / "scripts/network-route.ps1"
    output = subprocess.run([str(shell), "-NoProfile", "-NonInteractive", "-File", str(script), mode, *args],
                            capture_output=True, timeout=7, check=True, env=child_env())
    return json.loads(output.stdout)


def resources():
    try:
        records = host.capture(2, 1)
        measures = {r.metric: asdict(r) for r in records if r.metric in RESOURCES}
        interfaces = adapters(records, datetime.now(timezone.utc))
        return dict(quality="ok" if any(r["quality"] == "ok" for r in measures.values()) else "missing",
                    readings=measures, interfaces=interfaces, observations=link_findings(interfaces))
    except FAILURES:
        return dict(quality="missing", readings={}, interfaces={}, observations=[])


def route():
    if sys.platform != "win32":
        return {"quality": "unsupported"}
    try:
        row = windows("route")
        if row["quality"] == "ambiguous":
            return {"quality": "ambiguous"}
        gateway = str(ipaddress.IPv4Address(row["gateway"]))
        index = row["interface_index"]
        if type(index) is int and index > 0:
            adapter = row.get("physical_adapter")
            return dict(quality="ok", interface_index=index, gateway=gateway,
                        physical_adapter=adapter if adapter and re.fullmatch(r"nic-[0-9a-f]{12}", adapter) else None)
    except FAILURES:
        pass
    return {"quality": "missing"}


def echo(address):
    if sys.platform != "win32":
        return {"quality": "unsupported"}
    if address is None:
        return {"quality": "missing"}
    if address != "127.0.0.1" and not any(ipaddress.IPv4Address(address) in n for n in PRIVATE_NETS):
        return {"quality": "out_of_scope"}
    try:
        rows = windows("echo", address)
        if len(rows) != 3:
            raise ValueError("Incomplete echo series")
        replies = [r["ms"] for r in rows if r["status"] == "Success"]
        timeouts = sum(r["status"] == "TimedOut" for r in rows)
        unreachable = sum(r["status"].startswith("Destination") for r in rows)
        known = len(replies) + timeouts + unreachable
        return dict(quality="ok" if known == 3 else "partial", attempts=3, replies=len(replies),
                    timed_out=timeouts, unreachable=unreachable, unknown=3-known,
                    echo_loss_pct=round((3-len(replies))*100/3, 2) if known == 3 else None,
                    median_rtt_ms=statistics.median(replies) if replies else None)
    except FAILURES:
        return {"quality": "missing"}


def connection_details():
    """Read configured proxy flags and tunnel candidates without resolving or probing."""
    try:
        flags = proxy_settings()
    except OSError:
        flags = dict(system_proxy=None, pac=None, auto_detect=None, winhttp=None)
    try:
        vpn = windows("vpn") if sys.platform == "win32" else {}
    except FAILURES:
        vpn = {}
    return dict(**flags, vpn_adapters=vpn.get("adapters"),
                connected_profiles=vpn.get("connected_profiles"), application_path="unknown")


def resolve_a(name):
    """Bound libc/Windows resolver latency without leaving work in an unkillable thread."""
    try:
        child = Path(__file__).with_name("network_resolver.py")
        raw = subprocess.run([sys.executable, "-I", "-S", str(child), name], env=child_env(),
                             capture_output=True, timeout=4, check=True)
        return json.loads(raw.stdout)
    except subprocess.TimeoutExpired:
        return dict(outcome="resolver_timeout", address=None, elapsed_ms=None)
    except FAILURES:
        return dict(outcome="unavailable", address=None, elapsed_ms=None)


def usable_public(address):
    if not address:
        return False
    ip = ipaddress.IPv4Address(address)
    return ip.is_global and not ip.is_multicast and not ip.is_reserved


def target_result(identity, url, zone, dns):
    public = zone == "external"
    if public and not usable_public(dns["address"]):
        outcome = "scope_mismatch" if dns["outcome"] == "resolved" else dns["outcome"]
        return dict(target=identity, zone=zone, outcome=outcome, status=None, timings=dict.fromkeys(network_path.STAGES),
                    http_up=None, method="HEAD", started=None, ended=None, quality="skipped")
    sample = network_path.measure({"url": url, "zone": zone}, resolved_ipv4=dns["address"] if public else None)
    return dict(target=identity, zone=zone, method="HEAD", started=sample["started"], ended=sample["ended"],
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


def perform(profile, publish):
    if profile not in {"lab", "gateway", "internet-once"}:
        raise ValueError("Unknown profile")
    begin = monotonic()
    wall_start = time()

    def budget():
        # A sleeping host may resume with an old approval and old DNS/route observations.
        if monotonic() - begin >= 90 or not 0 <= time() - wall_start < 90:
            raise TimeoutError("Run time budget expired")

    def emit(stage, data):
        publish(stage, {**data, "observed_utc": now()})

    emit("resources", resources())
    budget()
    active_route = route()
    emit("route", {**active_route, "connection": connection_details()})
    local_targets = profile != "internet-once"
    address = "127.0.0.1" if profile == "lab" else active_route.get("gateway")
    # An on-link, loopback or public default next hop cannot authorize gateway traffic.
    if profile != "lab" and address == "127.0.0.1":
        address = None
    budget()
    emit("icmp", {**echo(address), "scope": "loopback" if profile == "lab" else "gateway"})
    with ExitStack() as stack:
        if local_targets:
            endpoints = [(role, stack.enter_context(service()), "loopback") for role in ("target", "control")]
        else:
            endpoints = [(name, f"https://{name}/", "external") for name in PUBLIC]
        resolved = {}
        for identity, _, _ in endpoints:
            budget()
            resolved[identity] = (dict(outcome="not_tested", address=None, elapsed_ms=None) if local_targets
                                  else resolve_a(identity + "."))
            resolved[identity]["observed_utc"] = now()
        emit("dns", {"scope": "os_resolver", "targets": {k: {a: b for a, b in v.items() if a != "address"}
                                                         for k, v in resolved.items()}})
        paths = []
        for role, (identity, url, zone) in zip(("target", "control"), endpoints):
            budget()
            outcome = target_result(identity, url, zone, resolved[identity])
            paths.append(outcome)
            emit(role, outcome)
    budget()
    emit("summary", dict(code=conclusion(paths), elapsed_ms=round((monotonic()-begin)*1000, 1)))
