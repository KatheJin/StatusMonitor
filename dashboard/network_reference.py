"""Offline reference cards for the development Dashboard, independent of local run history."""
from pathlib import Path
import subprocess

from dashboard.diagnostic_journal import private_root
from reporting import remote_contract as contract
from reporting.local_network import local_file
from reporting.paired_preflight import FILES, audit_remote_only, pilot_policy, prepared_plan, saved_invocation
from reporting.remote_observer import file_json, policy_from, target_digest


STUDY_VERSION = "network-reference-study-v1"
LAB_POLICY = Path(__file__).resolve().parents[1] / "deploy/remote-observer/lab-policy.json"


def observation(sample, clock_error_ms):
    return {"utc": contract.instant(sample["started"]).isoformat(), "outcome": sample["outcome"],
            "status": sample["status"], "quality": sample["quality"], "clock_error_ms": clock_error_ms,
            "elapsed_ms": sample["timings"]["elapsed_ms"]}


def pilot_card(directory):
    result = audit_remote_only(directory)
    remote = observation({**result, "timings": result["timings_ms"]}, result["clock_error_ms"])
    return {"state": "history", "remote": remote, "local": None, "comparison": result["comparison"]}


def pair_card(pair):
    card = {"target": pair["target"], "comparison": pair["comparison"]}
    for side in ("local", "remote"):
        receipt = pair["evidence"].get(side)
        card[side] = None if receipt is None else observation(receipt["sample"], receipt["clock_error_ms"])
    return card


def selected_trial(paths):
    directory, policy_file = paths
    local_file(directory / "ticket.json")  # Reject redirected/network locations before ACL lookup.
    root = private_root(directory, allowed_files=FILES)
    policy = pilot_policy(local_file(policy_file))
    plan = prepared_plan(root, policy)
    fingerprint = contract.digest(plan).encode("ascii")
    rows = {}
    for side in ("local", "remote"):
        receipt_file = root / (side + ".json")
        receipt = None
        if receipt_file.exists():
            receipt = file_json(receipt_file)
            if not isinstance(receipt, dict):
                raise ValueError("Invalid receipt")
        if side == "remote" and (receipt is not None or (root / "invocation.json").exists()):
            imported = saved_invocation(root, plan)
            if receipt is not None and contract.digest(receipt) != contract.digest(imported):
                raise ValueError("Mismatched remote result")
            receipt = imported
        if receipt is not None:
            with (root / (side + ".intent")).open("rb") as f:
                if f.read(65) != fingerprint or receipt["clock_error_ms"] != policy["clock_error_ms"]:
                    raise ValueError("Unbound slot or clock")
        rows[side] = receipt
    pair = contract.compare(plan, **rows)
    if (root / "comparison.json").exists() and contract.digest(file_json(root / "comparison.json")) != contract.digest(pair):
        raise ValueError("Retained comparison differs")
    issued = contract.instant(plan["issued"])
    return {"state": "selected", "issued": issued.isoformat(), "expires": (issued + contract.TTL).isoformat(),
            **pair_card(pair)}


def study_cards(path):
    path = local_file(path)
    if path.stat().st_nlink != 1:
        raise ValueError("Expected a direct study file")
    bundle = file_json(path, 96 * 1024)
    contract.fields(bundle, "version cases")
    cases = bundle["cases"]
    if bundle["version"] != STUDY_VERSION or not isinstance(cases, list) or not 1 <= len(cases) <= 8:
        raise ValueError("Invalid lab study")
    policy = policy_from(LAB_POLICY)
    cards = []
    for case in cases:
        contract.fields(case, "ticket local remote")
        plan = case["ticket"]
        contract.check_ticket(plan)
        if (plan["scope"] != "lab" or (plan["local"], plan["remote"]) != ("local", "remote")
                or plan["target_digest"] != target_digest(policy, plan["target"])):
            raise ValueError("Unexpected lab ticket")
        cards.append(pair_card(contract.compare(plan, case["local"], case["remote"])))
    return {"state": "lab", "cases": cards}


def load_references(pilot=None, study=None, pair=None):
    # Startup-only, operator-selected files. A failed optional import cannot disable local testing.
    result = {}
    for key, source, load in (("pilot", pilot, pilot_card), ("study", study, study_cards),
                              ("pair", pair, selected_trial)):
        if source is None:
            result[key] = {"state": "not_configured"}
            continue
        try:
            result[key] = load(source)
        except (OSError, ValueError, TypeError, KeyError, RecursionError, OverflowError, subprocess.SubprocessError):
            result[key] = {"state": "unavailable"}
    return result
