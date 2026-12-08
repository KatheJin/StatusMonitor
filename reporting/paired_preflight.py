"""Private operator preparation. Never resolves names, sends tickets or opens sockets."""
import argparse
from datetime import timedelta
from io import BytesIO
import ipaddress
import json
import os
from pathlib import Path
import stat
import subprocess
import sys

from dashboard.diagnostic_journal import private_root
from reporting.local_network import local_file
from reporting import active_network as net, proxy_paths, remote_contract as contract
from reporting.remote_observer import file_json, import_invocation, policy_from, target_digest


ARCHIVE = ("policy.json", "ticket.json", "parameters.json", "command-id.txt",
           "invocation.json", "remote.json", "comparison.json")
FILES = frozenset({"ticket.json", "parameters.json", "prepared.sha256", "local.intent", "remote.intent",
                   "command-id.txt", "invocation.json", "local.json", "remote.json", "comparison.json"})


def route_evidence(row, candidates):
    if not isinstance(row, dict):
        return {"quality": "unknown", "reason": "data_parse_failed"}
    quality = row.get("quality")
    if quality != "observed" or type(row.get("index")) is not int or row["index"] <= 0:
        result = {"quality": quality if quality in ("not_supplied", "ambiguous") else "unknown"}
        if row.get("reason") in ("system_interface_unavailable", "no_selected_route"):
            result["reason"] = row["reason"]
        elif quality not in ("not_supplied", "ambiguous", "unknown", "missing", "unsupported", None):
            result["reason"] = "data_parse_failed"
        return result
    match = None if candidates is None else any(
        a.get("up") is True and a.get("index") == row["index"] for a in candidates
    )
    return {"quality": "observed", "interface_index": row["index"], "up_tunnel_candidate_match": match}


def inspect_path(path, destination=None):
    if path not in proxy_paths.KINDS:
        raise ValueError("Unknown path")
    if destination is not None:
        destination = str(ipaddress.IPv4Address(destination))
        if path != "system" or not net.usable_public(destination):
            raise ValueError("System observation requires a numeric public IPv4 candidate")
    started = net.now()
    env = proxy_paths.environment()
    candidates = env["vpn_adapters"]
    routes = {}
    reasons = dict(env.get("failure_reasons", {}))
    if sys.platform == "win32" and path == "system":
        try:
            routes = net.windows("paired", *([destination] if destination is not None else []))
            if not {"destination", "dns_quality", "dns_routes"} <= routes.keys():
                raise ValueError()
            if (routes["dns_quality"] not in ("unknown", "enumerated", "truncated") or
                    not isinstance(routes["dns_routes"], list) or len(routes["dns_routes"]) > 6):
                reasons["dns_inventory"] = "data_parse_failed"
                routes.update(dns_quality="unknown", dns_routes=[])
            elif routes["dns_quality"] == "unknown":
                reasons["dns_inventory"] = ("no_configured_resolvers" if routes.get("dns_reason") == "no_configured_resolvers"
                                            else "system_interface_unavailable")
        except net.FAILURES as error:
            routes = {}
            reasons["dns_inventory"] = net.failure_reason(error)
            if destination is not None:
                reasons["destination_route"] = net.failure_reason(error)
    default = env["route"]
    if default.get("reason"):
        reasons["default_route"] = default["reason"]
    return {
        "version": "paired-preflight-v1", "started_utc": started, "ended_utc": net.now(),
        "platform": "windows" if sys.platform == "win32" else "unsupported",
        "path": path, "ticket_path_supported": path == "system",
        "proxy_flags": {k: env[k] for k in ("system_proxy", "pac", "auto_detect", "winhttp")},
        "default_route": route_evidence(
            {"quality": "observed" if default["quality"] == "ok" else default["quality"],
             "index": default.get("interface_index")}, candidates),
        "destination_route": route_evidence(routes.get("destination", {}), candidates),
        "dns_inventory": routes.get("dns_quality", "unknown"),
        "configured_resolver_routes": [route_evidence(r, candidates) for r in routes.get("dns_routes", [])],
        "connected_native_profiles": env["connected_profiles"],
        "vpn_candidates": None if candidates is None else {"observed": len(candidates),
                                                           "up": sum(r["up"] for r in candidates)},
        "failure_reasons": reasons,
        "network_lock": "unverified", "effective_dns_protection": "unverified",
        "application_path": "unknown", "dispatch": "not_authorized",
    }


def pilot_policy(path):
    policy = policy_from(path)
    if (policy["scope"] != "external" or set(policy["targets"]) != {"owned-health"}
            or policy["clock_error_ms"] is not None):
        raise ValueError("Expected current single-target pilot policy with unknown clock bound")
    return policy


def exclusive(path, content):
    with path.open("xb") as f:
        f.write(content.encode("ascii"))
        f.flush()
        os.fsync(f.fileno())


def prepare(policy_path, trial):
    policy = pilot_policy(policy_path)
    root = private_root(trial, create=True, allowed_files=FILES)
    plan = contract.ticket("owned-health", target_digest(policy, "owned-health"),
                           "windows-local", "ec2-observer", "external")
    wire = json.dumps(plan, separators=(",", ":"))
    exclusive(root / "ticket.json", wire)
    exclusive(root / "parameters.json", json.dumps({"Ticket": [wire]}, separators=(",", ":")))
    exclusive(root / "prepared.sha256", contract.digest(plan))
    return {"state": "prepared", "external_requests": 0}


def audit_remote_only(trial, expected_instance=None):
    """Verify the seven retained files. This is an offline consistency check of one pilot."""
    for name in ARCHIVE:
        direct = local_file(trial / name)
        info = direct.lstat()
        if (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1 or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT):
            raise ValueError("Expected ordinary archive files")
    if trial.absolute() != trial.resolve():
        raise ValueError("Expected a direct archive path")
    policy = pilot_policy(trial / "policy.json")
    plan = file_json(trial / "ticket.json", 1024)
    contract.check_ticket(plan)  # Historical replay has no freshness requirement.
    if (plan["scope"] != policy["scope"] or plan["target"] != "owned-health"
            or (plan["local"], plan["remote"]) != ("windows-local", "ec2-observer")
            or plan["target_digest"] != target_digest(policy, plan["target"])):
        raise ValueError("Wrong trial policy")
    params = file_json(trial / "parameters.json")
    contract.fields(params, "Ticket")
    tickets = params["Ticket"]
    if not isinstance(tickets, list) or len(tickets) != 1 or not isinstance(tickets[0], str):
        raise ValueError("Expected one ticket")
    sent = contract.read_json(BytesIO(tickets[0].encode("utf-8")), 1024)
    if contract.digest(sent) != contract.digest(plan):
        raise ValueError("Wrong dispatch ticket")
    receipt = saved_invocation(trial, plan, expected_instance)
    comparison = contract.compare(plan, remote=receipt)
    if (receipt["clock_error_ms"] != policy["clock_error_ms"]
            or contract.digest(receipt) != contract.digest(file_json(trial / "remote.json"))
            or contract.digest(comparison) != contract.digest(file_json(trial / "comparison.json"))):
        raise ValueError("Stored results disagree with the pilot")
    sample = receipt["sample"]
    return {"state": "consistent", "external_requests": 0, "instance_cross_checked": expected_instance is not None,
            "comparison": comparison["comparison"], "root_cause": comparison["root_cause"],
            "method": sample["method"], "status": sample["status"], "quality": sample["quality"],
            "started": sample["started"], "ended": sample["ended"], "outcome": sample["outcome"],
            "clock_error_ms": receipt["clock_error_ms"], "timings_ms": sample["timings"],
            "resolver_ms": sample["dns"]["elapsed_ms"]}


def saved_invocation(trial, plan, expected_instance=None):
    with (trial / "command-id.txt").open("rb") as f:
        raw = f.read(129)
    if len(raw) > 128:
        raise ValueError("Invalid command reference")
    invocation = file_json(trial / "invocation.json", 32768)
    if invocation["StandardErrorContent"] != "":
        raise ValueError("Unexpected execution diagnostics")
    instance = invocation["InstanceId"] if expected_instance is None else expected_instance
    return import_invocation(plan, invocation, raw.decode("utf-8-sig").strip(), instance, "1")


def check_start(plan):
    # Match the deployed v1 node's 12-second headroom, including the equality boundary.
    age = contract.now() - contract.check_ticket(plan)
    if not timedelta(0) <= age < contract.TTL - timedelta(seconds=12):
        raise ValueError("Outside observer start window")


def prepared_plan(root, policy):
    plan = file_json(root / "ticket.json", 1024)
    contract.check_ticket(plan)
    fingerprint = contract.digest(plan)
    with (root / "prepared.sha256").open("rb") as f:
        if f.read(65) != fingerprint.encode("ascii"):
            raise ValueError("Ticket differs from original preparation")
    wire = json.dumps(plan, separators=(",", ":"))
    if (plan["target"] != "owned-health" or plan["scope"] != "external"
            or (plan["local"], plan["remote"]) != ("windows-local", "ec2-observer")
            or plan["target_digest"] != target_digest(policy, "owned-health")
            or file_json(root / "parameters.json") != {"Ticket": [wire]}):
        raise ValueError("Ticket or policy mismatch")
    return plan


def reserve(policy_path, trial, side):
    if side not in ("local", "remote"):
        raise ValueError("Unknown slot")
    policy = pilot_policy(policy_path)
    root = private_root(trial, allowed_files=FILES)
    plan = prepared_plan(root, policy)
    check_start(plan)
    fingerprint = contract.digest(plan)
    completed = [side + ".json", "comparison.json"]
    if side == "remote":
        completed.extend(["command-id.txt", "invocation.json"])
    if any((root / name).exists() for name in completed):
        raise ValueError("Prior dispatch evidence")
    exclusive(root / (side + ".intent"), fingerprint)
    # An interruption or deadline crossing after reservation consumes this slot.
    check_start(plan)
    return {"state": "intent_recorded", "side": side, "external_requests": 0}


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    inspect = sub.add_parser("inspect", help="Read local configuration and routing tables only")
    inspect.add_argument("--path", choices=proxy_paths.KINDS, default="system")
    inspect.add_argument("--destination-ip", help="Previously known numeric public IPv4, no lookup")
    audit = sub.add_parser("audit", help="Read the seven retained remote-only pilot files")
    audit.add_argument("--trial", type=Path, required=True)
    audit.add_argument("--expected-instance-id", help="Optional independently retained private reference")
    for name in ("prepare", "reserve"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--policy", type=Path, required=True)
        cmd.add_argument("--trial", type=Path, required=True)
        if name == "reserve":
            cmd.add_argument("--side", choices=("local", "remote"), required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "inspect":
            result = inspect_path(args.path, args.destination_ip)
        elif args.command == "audit":
            result = audit_remote_only(args.trial, args.expected_instance_id)
        elif args.command == "prepare":
            result = prepare(args.policy, args.trial)
        else:
            result = reserve(args.policy, args.trial, args.side)
    except (OSError, ValueError, KeyError, TypeError, subprocess.SubprocessError):
        print('{"state":"refused","external_requests":0,"retry":false}')
        return 2
    print(json.dumps(result, allow_nan=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
