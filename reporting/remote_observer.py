"""One-shot observer over stdin/stdout. No cloud client, listener or background scheduler."""
import argparse
from contextlib import closing
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
import re
import sqlite3
import sys
from urllib.parse import urlsplit

from reporting import network_path
from reporting import remote_contract as contract
from reporting.proxy_paths import probe

APP_ID = 0x534D524F
LAB_URL = re.compile(r"http://(?:path-fixture|path-split):8080/(?:ok|slow|down|timeout)")
HOST = re.compile(r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+[a-z]{2,63}")


class ReservationError(ValueError):
    """A fixed, safe diagnostic for a previously reserved ticket or exhausted budget."""


def file_json(path, limit=contract.MAX_BYTES):
    with path.open("rb") as stream:
        return contract.read_json(stream, limit)


def policy_from(path):
    policy = file_json(path)
    contract.fields(policy, "version scope clock_error_ms targets")
    if policy["version"] != contract.VERSION or policy["scope"] not in {"lab", "external"}:
        raise ValueError("Invalid deployment policy")
    contract.milliseconds(policy["clock_error_ms"], 60000)
    targets = policy["targets"]
    if type(targets) is not dict or not 1 <= len(targets) <= 16:
        raise ValueError("Invalid target count")
    for alias, url in targets.items():
        if not contract.ID.fullmatch(alias) or not isinstance(url, str) or len(url) > 256:
            raise ValueError("Invalid target")
        if policy["scope"] == "lab":
            if not LAB_URL.fullmatch(url):
                raise ValueError("Expected isolated fixture")
        else:
            parts = urlsplit(url)
            if (not re.fullmatch(r"https://[a-z0-9.-]+/[A-Za-z0-9/_-]*", url)
                    or not HOST.fullmatch(parts.netloc) or parts.netloc.endswith(".localhost")):
                raise ValueError("Expected reviewed HTTPS endpoint on port 443")
    return policy


def target_digest(policy, target):
    return contract.digest(dict(version=contract.CONTRACT, scope=policy["scope"], target=target,
                                method="HEAD", path="system", url=policy["targets"][target]))


def reserve(db, plan, observer):
    db.execute("BEGIN IMMEDIATE")
    contract.fresh(plan)
    identity = db.execute("PRAGMA application_id").fetchone()[0]
    if identity == 0 and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
        db.execute(f"PRAGMA application_id={APP_ID}")
        db.execute("CREATE TABLE runs(id TEXT PRIMARY KEY, digest TEXT NOT NULL, observer TEXT NOT NULL, "
                   "issued REAL NOT NULL, receipt TEXT)")
    elif identity != APP_ID:
        raise ValueError("Unexpected ledger")
    fingerprint = contract.digest(plan)
    existing = db.execute("SELECT digest,observer,receipt FROM runs WHERE id=?", (plan["id"],)).fetchone()
    if existing:
        if existing[:2] != (fingerprint, observer):
            raise ReservationError("ticket_conflict")
        if existing[2] is None:
            raise ReservationError("receipt_unconfirmed")
        cached = json.loads(existing[2])
        contract.check_receipt(plan, cached, observer)
        return cached
    ts = contract.now().timestamp()
    db.execute("DELETE FROM runs WHERE issued < ?", (ts - 86400,))
    active = db.execute("SELECT count(*),count(receipt) FROM runs WHERE issued >= ?", (ts - 60,)).fetchone()
    if active[0] >= 6 or active[0] != active[1]:
        raise ReservationError("node_busy_or_limited")
    db.execute("INSERT INTO runs VALUES (?,?,?,?,NULL)",
               (plan["id"], fingerprint, observer, contract.instant(plan["issued"]).timestamp()))
    return None


def observe(policy, plan, observer, state, allow_external=False):
    contract.fresh(plan)
    alias = plan["target"]
    if (observer not in (plan["local"], plan["remote"]) or plan["scope"] != policy["scope"] or alias not in policy["targets"]
            or plan["target_digest"] != target_digest(policy, alias)):
        raise ValueError("Scope mismatch")
    lab = policy["scope"] == "lab"
    if (lab and network_path.vantage() != "docker") or (not lab and not allow_external):
        raise ValueError("Not authorized for this runtime")

    def budget():
        # Leave time for the bounded child and its return before the ticket expires.
        age = contract.now() - contract.instant(plan["issued"])
        if not timedelta(0) <= age < contract.TTL - timedelta(seconds=12):
            raise ValueError("Insufficient time to start a transfer")

    with closing(sqlite3.connect(state, timeout=1)) as db:
        db.execute("PRAGMA trusted_schema=OFF")
        with db:
            previous = reserve(db, plan, observer)
        if previous is not None:
            return previous
        budget()
        url = policy["targets"][alias]
        if lab:
            data = network_path.measure({"zone": "docker", "url": url})
            dns_ms = data["timings"]["dns_ms"]
            outcome = data["outcome"] or data["reason"]
            dns = "resolved" if dns_ms is not None else "unobserved"
            sample = dict(target=alias, zone="docker", path="system", method="HEAD", proxy_peer=None,
                          started=data["started"], ended=data["ended"], outcome=outcome, status=data["status"],
                          quality="observed" if data["outcome"] else "missing", timings=data["timings"],
                          dns=dict(responsibility="os", outcome=dns, elapsed_ms=dns_ms))
        else:
            # The catalog alias is public-safe. Only the node's policy supplies the DNS hostname.
            host = urlsplit(url).hostname
            sample = probe(host, url, "external", "system", None, check_budget=budget)
            sample["target"] = alias
        if sample["outcome"] not in contract.HTTP:
            sample["status"] = None
        receipt = dict(version=contract.VERSION, evidence_version=contract.CONTRACT,
                       ticket_digest=contract.digest(plan), observer=observer,
                       clock_error_ms=policy["clock_error_ms"], sample=sample)
        contract.check_receipt(plan, receipt, observer)
        with db:
            db.execute("UPDATE runs SET receipt=? WHERE id=?", (json.dumps(receipt, allow_nan=False), plan["id"]))
        return receipt


def import_invocation(plan, invocation, command_id, instance_id, document_version):
    """Read a privately retained GetCommandInvocation result from a trusted AWS CLI session."""
    if (not re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", command_id)
            or not re.fullmatch(r"i-(?:[a-f0-9]{8}|[a-f0-9]{17})", instance_id)
            or not re.fullmatch(r"[1-9][0-9]*", document_version)):
        raise ValueError("Invalid dispatch identity")
    required = dict(CommandId=command_id, InstanceId=instance_id, DocumentName="StatusMonitor-ObserveOnce",
                    DocumentVersion=document_version, PluginName="observe", Status="Success", ResponseCode=0)
    if (type(invocation) is not dict or type(invocation.get("ResponseCode")) is not int
            or any(invocation.get(k) != v for k, v in required.items())):
        raise ValueError("No matching successful invocation")
    body = invocation["StandardOutputContent"]
    if not isinstance(body, str):
        raise ValueError("Invalid observer output")
    receipt = contract.read_json(BytesIO(body.encode()))
    contract.check_receipt(plan, receipt, plan["remote"])
    return receipt


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    issue = commands.add_parser("plan", help="Create a short-lived paired ticket without probing")
    issue.add_argument("--policy", type=Path, required=True)
    issue.add_argument("--target", required=True)
    issue.add_argument("--local", required=True)
    issue.add_argument("--remote", required=True)
    node = commands.add_parser("node", help="Read one ticket on stdin")
    node.add_argument("--policy", type=Path, required=True)
    node.add_argument("--observer", required=True)
    node.add_argument("--state", required=True, type=Path)
    node.add_argument("--allow-external", action="store_true")
    pair = commands.add_parser("compare", help="Compare receipts from trusted dispatch slots offline")
    pair.add_argument("--ticket", required=True, type=Path)
    for side in ("local", "remote"):
        pair.add_argument("--" + side, type=Path)
    ssm = commands.add_parser("import-ssm", help="Read an existing AWS CLI invocation file offline")
    for name in ("ticket", "invocation"):
        ssm.add_argument("--" + name, required=True, type=Path)
    for name in ("command-id", "instance-id", "document-version"):
        ssm.add_argument("--" + name, required=True)
    args = parser.parse_args(argv)
    try:
        if args.command == "import-ssm":
            out = import_invocation(file_json(args.ticket), file_json(args.invocation, 32768),
                                    args.command_id, args.instance_id, args.document_version)
        elif args.command == "compare":
            out = contract.compare(file_json(args.ticket), file_json(args.local) if args.local else None,
                                   file_json(args.remote) if args.remote else None)
        else:
            policy = policy_from(args.policy)
            if args.command == "plan":
                out = contract.ticket(args.target, target_digest(policy, args.target), args.local, args.remote, policy["scope"])
            else:
                out = observe(policy, contract.read_json(sys.stdin.buffer, 1024), args.observer,
                              args.state, args.allow_external)
        print(json.dumps(out, allow_nan=False, separators=(",", ":")))
    except ReservationError as exc:
        print(json.dumps(dict(version=contract.VERSION, error=str(exc), retry=False)))
        return 2
    except (OSError, sqlite3.Error, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        print('{"version":"remote-observer-v1","error":"invalid_or_unavailable","retry":false}')
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
