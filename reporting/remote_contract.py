"""One-target observer tickets, bounded receipts and paired (never causal) conclusions."""
from datetime import datetime, timedelta, timezone
from hashlib import sha256
import json
import math
import re
from uuid import uuid4

from reporting.host_history import stamp
from reporting.network_path import STAGES
from reporting.provider import strict_object
from reporting.proxy_paths import CONTRACT
from reporting.signals import OUTCOMES

VERSION = "remote-observer-v1"
TTL = timedelta(seconds=60)
PAIR_GAP_MS = 5000
MAX_BYTES = 8192
ID = re.compile(r"[a-z][a-z0-9-]{0,31}")
READ_ERRORS = {"unavailable", "scope_mismatch", "resolver_failure", "resolver_timeout",
               "name_not_found", "clock_discontinuity"}
HTTP = {"http_ok", "http_redirect", "http_status_error"}


def now():
    return datetime.now(timezone.utc)


def read_json(stream, limit=MAX_BYTES):
    data = stream.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Document too large")
    return json.loads(data.decode("utf-8-sig"), object_pairs_hook=strict_object)


def digest(data):
    canonical = json.dumps(data, sort_keys=True, separators=(",", ":"), allow_nan=False)
    return sha256(canonical.encode()).hexdigest()


def fields(obj, names):
    if type(obj) is not dict or obj.keys() != set(names.split()):
        raise ValueError("Unexpected document shape")


def instant(value):
    if not isinstance(value, str) or len(value) > 40:
        raise ValueError("Invalid UTC timestamp")
    at = datetime.fromisoformat(value)
    if at.utcoffset() != timedelta(0):
        raise ValueError("UTC required")
    return at


def ticket(target, target_digest, local, remote, scope):
    obj = dict(version=VERSION, id=uuid4().hex, issued=stamp(now()), target=target,
               target_digest=target_digest, local=local, remote=remote, scope=scope)
    check_ticket(obj)
    return obj


def check_ticket(obj):
    fields(obj, "version id issued target target_digest local remote scope")
    if (obj["version"] != VERSION or obj["scope"] not in {"lab", "external"} or not re.fullmatch("[a-f0-9]{32}", obj["id"])
            or not re.fullmatch("[a-f0-9]{64}", obj["target_digest"])
            or not all(ID.fullmatch(obj[k]) for k in ("target", "local", "remote"))
            or obj["local"] == obj["remote"]):
        raise ValueError("Invalid request identity")
    return instant(obj["issued"])


def fresh(obj):
    age = now() - check_ticket(obj)
    if not timedelta(0) <= age < TTL:
        raise ValueError("Ticket expired or not yet valid")


def milliseconds(value, maximum=15000):
    if value is not None and (type(value) not in (int, float) or not math.isfinite(value)
                              or not 0 <= value <= maximum):
        raise ValueError("Invalid millisecond measurement")


def check_receipt(plan, receipt, observer):
    issued = check_ticket(plan)
    fields(receipt, "version evidence_version ticket_digest observer clock_error_ms sample")
    if (receipt["version"] != VERSION or receipt["evidence_version"] != CONTRACT
            or receipt["ticket_digest"] != digest(plan) or receipt["observer"] != observer
            or observer not in (plan["local"], plan["remote"])):
        raise ValueError("Unmatched receipt")
    milliseconds(receipt["clock_error_ms"], 60000)
    s = receipt["sample"]
    fields(s, "target zone path method started ended outcome status timings quality proxy_peer dns")
    expected_zone = "docker" if plan["scope"] == "lab" else "external"
    if (s["target"] != plan["target"] or s["zone"] != expected_zone
            or s["path"] != "system" or s["method"] != "HEAD" or s["proxy_peer"] is not None):
        raise ValueError("Unmatched sample")
    start, end = instant(s["started"]), instant(s["ended"])
    if not issued <= start <= end <= issued + TTL or end - start > timedelta(seconds=15):
        raise ValueError("Observation outside ticket interval")
    outcome, status = s["outcome"], s["status"]
    if outcome not in set(OUTCOMES) | READ_ERRORS:
        raise ValueError("Unknown observation")
    if outcome in HTTP:
        if type(status) is not int or not 200 <= status <= 599:
            raise ValueError("Invalid HTTP status")
        expected = "http_ok" if status < 300 else "http_redirect" if status < 400 else "http_status_error"
        if expected != outcome:
            raise ValueError("Inconsistent HTTP result")
    elif status is not None:
        raise ValueError("Transfer did not establish HTTP status")
    quality = s["quality"]
    if ((outcome in OUTCOMES and quality != "observed") or
            (outcome in READ_ERRORS and quality not in {"missing", "skipped"})):
        raise ValueError("Inconsistent observation quality")
    fields(s["timings"], " ".join(STAGES))
    for value in s["timings"].values():
        milliseconds(value)
    fields(s["dns"], "responsibility outcome elapsed_ms")
    if (s["dns"]["responsibility"] != "os" or s["dns"]["outcome"] not in
            {"resolved", "unobserved", "name_not_found", "resolver_failure", "resolver_timeout", "unavailable"}):
        raise ValueError("Invalid resolver evidence")
    milliseconds(s["dns"]["elapsed_ms"])
    if s["zone"] == "external":
        dns = s["dns"]["outcome"]
        if (quality == "observed" and dns != "resolved") or (
                quality == "skipped" and outcome != ("scope_mismatch" if dns == "resolved" else dns)):
            raise ValueError("Inconsistent pinned target resolution")
    return start, end


def compare(plan, local=None, remote=None):
    check_ticket(plan)
    rows = {"local": local, "remote": remote}
    intervals = {}
    evidence = {}
    for side, row in rows.items():
        if row is not None:
            intervals[side] = check_receipt(plan, row, plan[side])
            evidence[side] = dict(id=f"{plan['id']}/{row['observer']}", **row)
    gap = None
    if len(evidence) < 2:
        result = "missing_observer"
    elif any(r["clock_error_ms"] is None for r in rows.values()):
        result = "clock_unverified"
    else:
        starts, ends = zip(*intervals.values())
        gap = round(max(0., (max(starts)-min(ends)).total_seconds()*1000), 3)
        if gap + sum(r["clock_error_ms"] for r in rows.values()) > PAIR_GAP_MS:
            result = "time_unaligned"
        elif any(r["sample"]["quality"] != "observed" for r in rows.values()):
            result = "insufficient_evidence"
        else:
            outcomes = {(r["sample"]["outcome"], r["sample"]["status"]) for r in rows.values()}
            result = ("different_observations" if len(outcomes) != 1 else
                      "both_responded" if local["sample"]["outcome"] in {"http_ok", "http_redirect"}
                      else "same_observed_failure")
    return dict(version=VERSION, ticket=plan["id"], target=plan["target"], scope=plan["scope"], comparison=result,
                interval_gap_ms=gap, max_alignment_ms=PAIR_GAP_MS, evidence=evidence, root_cause="unknown")
