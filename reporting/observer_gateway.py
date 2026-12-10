"""Forced-command SSH entry point for one authenticated client and one catalog."""
import argparse
from pathlib import Path
import json
import re
import signal
import sqlite3
from contextlib import closing
from time import time
import sys
from urllib.parse import urlsplit

from reporting import remote_contract as contract
from reporting.remote_observer import HOST, observe, policy_from

PROTOCOL = "statusmonitor-node-v1"
OBSERVER = "remote-node"
LOCAL = "windows-local"


def website(value):
    if not isinstance(value, str) or len(value) > 256 or not re.fullmatch(
            r"https://[A-Za-z0-9.-]+(?:/[A-Za-z0-9/_-]*)?", value):
        raise ValueError("Use an HTTPS website on port 443")
    parts = urlsplit(value)
    host = parts.hostname
    if not host or not HOST.fullmatch(host) or host.endswith((".localhost", ".local", ".internal", ".home.arpa")):
        raise ValueError("Expected a public DNS name")
    return "https://" + host + (parts.path or "/")


def admit_hello(state):
    # Bound authenticated discovery independently of the stricter measurement ledger.
    with closing(sqlite3.connect(state.with_suffix(".discovery.db"), timeout=1)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        db.execute("CREATE TABLE IF NOT EXISTS discovery(at REAL NOT NULL)")
        now = time()
        db.execute("DELETE FROM discovery WHERE at < ?", (now-60,))
        if db.execute("SELECT count(*) FROM discovery").fetchone()[0] >= 12:
            raise ValueError("Discovery limit")
        db.execute("INSERT INTO discovery VALUES (?)", (now,))


def dispatch(request, policy, state):
    if request.get("protocol") != PROTOCOL or policy["scope"] != "external":
        raise ValueError("Incompatible observer")
    if request.get("action") == "hello":
        contract.fields(request, "protocol action nonce")
        if not re.fullmatch("[0-9a-f]{32}", request["nonce"]):
            raise ValueError("Invalid challenge")
        admit_hello(state)
        return dict(protocol=PROTOCOL, nonce=request["nonce"], observer=OBSERVER,
                    utc=contract.now().isoformat(), targets=policy["targets"])
    contract.fields(request, "protocol action ticket")
    ticket = request["ticket"]
    if (request["action"] != "observe" or ticket.get("local") != LOCAL or ticket.get("remote") != OBSERVER
            or ticket.get("target") not in policy["targets"]):
        raise ValueError("Unknown operation or target")
    website(policy["targets"][ticket["target"]])
    return observe(policy, ticket, OBSERVER, state, allow_external=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True)
    parser.add_argument("--state", type=Path, required=True)
    args = parser.parse_args()
    signal.alarm(35)
    try:
        request = contract.read_json(sys.stdin.buffer, 2048)
        response = dispatch(request, policy_from(args.policy), args.state)
        print(json.dumps(response, allow_nan=False))
    except (ValueError, TypeError, KeyError, AttributeError, OSError):
        print('{"error":"not_available"}')
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
