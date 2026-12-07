"""Paired real HEAD measurements across two disposable, internal-only Docker networks."""
from concurrent.futures import ThreadPoolExecutor
import argparse
from io import BytesIO
import json
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory
from uuid import uuid4

from reporting import remote_contract as contract
from reporting.remote_observer import policy_from, target_digest
from scripts.shadow_lifecycle import network_overlay

ROOT = Path(__file__).resolve().parents[1] / "deploy" / "remote-observer"


def run(folder, export=None):
    project = "sm-remote-lab-" + uuid4().hex[:16]
    overlay = network_overlay(folder, project, "remote_path")
    compose = ["docker", "compose", "-p", project, "-f", str(ROOT / "compose.yaml"), "-f", overlay]
    policy = policy_from(ROOT / "lab-policy.json")
    cases = []

    def dispatch(side, plan):
        cmd = [*compose, "exec", "-T", side, "python", "-m", "reporting.remote_observer", "node",
               "--observer", side, "--policy", "/opt/observer/policy.json", "--state", "/tmp/receipts.db"]
        result = subprocess.run(cmd, input=json.dumps(plan).encode(), capture_output=True, timeout=25, check=True)
        return contract.read_json(BytesIO(result.stdout))

    try:
        subprocess.run([*compose, "up", "-d", "--wait", "--wait-timeout", "45"], check=True, timeout=65)
        # Check the actual Docker isolation, in addition to the declarative Compose fixture.
        for side in ("default", "remote_path"):
            internal = subprocess.check_output(["docker", "network", "inspect", "--format", "{{.Internal}}",
                                                f"{project}_{side}"], timeout=8)
            if internal.strip() != b"true":
                raise RuntimeError("Lab network is not internal")
        for alias, expected, statuses in (
            ("healthy", ("http_ok", "http_ok", "both_responded"), [200, 200]),
            ("slow", ("http_ok", "http_ok", "both_responded"), [200, 200]),
            ("unavailable", ("http_status_error", "http_status_error", "same_observed_failure"), [503, 503]),
            ("timeout", ("request_timeout", "request_timeout", "same_observed_failure"), [None, None]),
            ("split", ("tcp_failure", "http_ok", "different_observations"), [None, 200]),
        ):
            plan = contract.ticket(alias, target_digest(policy, alias), "local", "remote", "lab")
            with ThreadPoolExecutor(max_workers=2) as pool:
                local, remote = list(pool.map(lambda side: dispatch(side, plan), ("local", "remote")))
            pair = contract.compare(plan, local, remote)
            samples = [r["sample"] for r in (local, remote)]
            actual = (*[s["outcome"] for s in samples], pair["comparison"])
            if actual != expected or [s["status"] for s in samples] != statuses:
                raise RuntimeError(f"Unexpected {alias} results: {actual}")
            if alias == "slow" and any(s["timings"]["first_byte_ms"] < 500 for s in samples):
                raise RuntimeError("Slow response was not observed by both nodes")
            if alias == "healthy":
                if dispatch("remote", plan) != remote or contract.compare(plan, local)["comparison"] != "missing_observer":
                    raise RuntimeError("Replay or missing observer check failed")
            cases.append(dict(ticket=plan, local=local, remote=remote))
            print(json.dumps(dict(target=alias, result=actual, status=[s["status"] for s in samples],
                                  elapsed_ms=[s["timings"]["elapsed_ms"] for s in samples],
                                  interval_gap_ms=pair["interval_gap_ms"])), flush=True)
        if export is not None:
            from dashboard.network_reference import STUDY_VERSION
            # The last view deliberately withholds a receipt from the same healthy event.
            cases.append({**cases[0], "remote": None})
            with export.open("x", encoding="utf-8") as stream:
                json.dump({"version": STUDY_VERSION, "cases": cases}, stream, allow_nan=False)
    finally:
        # This random project owns no named volumes or pre-existing resources.
        subprocess.run([*compose, "down", "--timeout", "2"], check=True, timeout=30)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--export", type=Path, help="Optional new file for isolated lab evidence only")
    args = parser.parse_args()
    with TemporaryDirectory(prefix="sm-remote-lab-") as directory:
        run(Path(directory), args.export)
