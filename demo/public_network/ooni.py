"""Allowlisted extraction of Web Connectivity v0.4 observations. Offline only."""
from collections import Counter
from datetime import datetime, timezone
from ipaddress import ip_address
import json
import math
from pathlib import Path
from urllib.parse import urlsplit

from .acquire import LIMIT, MAX_FILE, STRATA, digest, query

SOURCE = "ooni_web_connectivity"
VERSION = "public-network-measurement-v1"
FAILURES = {"generic_timeout_error", "connection_refused", "connection_reset", "address_not_available",
            "dns_nxdomain_error", "dns_server_failure", "tls_invalid_certificate", "host_unreachable"}
BLOCKING = {"dns", "tcp_ip", "http-diff", "http-failure", "tls"}
METHODS = {"dns": {"A", "AAAA"}, "tcp": set(), "tls": set(), "http": {"GET", "HEAD", "POST"}}


def enum(value, allowed):
    return value if isinstance(value, str) and value in allowed else None


def boolean(value):
    return value if type(value) is bool else None


def read(path):
    with path.open("rb") as source:
        data = source.read(MAX_FILE + 1)
    if len(data) > MAX_FILE:
        raise ValueError("Oversize archive member")
    return json.loads(data), {"bytes": len(data), "sha256": digest(data)}


def attempts(parent, key):
    value = parent.get(key)
    if value is None:
        return []
    if not isinstance(value, list) or any(not isinstance(row, dict) for row in value):
        raise ValueError("Unsupported attempt structure")
    return value


def outcome(record, positive):
    failure = record.get("failure")
    if isinstance(failure, str) and failure:
        return ("conflicting" if positive is True else "failed", enum(failure, FAILURES) or "other")
    if "failure" in record and failure is None and positive is True:
        return "completed", None
    return "unknown", None


def validate_observation(row):
    """Only these typed, identifier-free values may enter an advice preview."""
    if set(row) != {"observer", "stage", "state", "error", "method", "status", "count"}:
        raise ValueError("Unexpected public observation fields")
    stage, code = row["stage"], row["status"]
    if (stage not in METHODS or row["observer"] not in {"probe", "helper"}
            or row["state"] not in {"completed", "failed", "conflicting", "unknown"}
            or row["method"] not in METHODS[stage] | {None}
            or row["error"] not in FAILURES | {"other", None}
            or type(row["count"]) is not int or not 1 <= row["count"] <= 10000
            or (code is not None and (stage != "http" or type(code) is not int or not 100 <= code <= 599))
            or (stage == "http" and row["state"] == "completed" and code is None)
            or ((row["state"] in {"failed", "conflicting"}) != (row["error"] is not None))):
        raise ValueError("Unsupported public observation")


def observations(keys):
    counts = Counter()
    def add(role, stage, record, positive, *, method=None, status=None):
        state, failure = outcome(record, positive)
        counts[role, stage, state, failure, method, status] += 1

    for r in attempts(keys, "queries"):
        # A CNAME alone does not establish successful address resolution.
        answers = r.get("answers") or []
        address = any(a.get("answer_type") in ("A", "AAAA") and
                      (a.get("ipv4") or a.get("ipv6")) for a in answers)
        add("probe", "dns", r, address, method=enum(r.get("query_type"), {"A", "AAAA"}))
    for r in attempts(keys, "tcp_connect"):
        status = r.get("status") or {}
        add("probe", "tcp", status, boolean(status.get("success")))
    for r in attempts(keys, "tls_handshakes"):
        add("probe", "tls", r, bool(r.get("tls_version")))
    def http(role, record, code, method=None):
        status = code if type(code) is int and 100 <= code <= 599 else None
        add(role, "http", record, status is not None, method=enum(method, {"GET", "HEAD", "POST"}), status=status)
    for r in attempts(keys, "requests"):
        http("probe", r, (r.get("response") or {}).get("code"), (r.get("request") or {}).get("method"))
    control = keys.get("control") or {}
    if keys.get("control_failure") is None and control:
        dns = control.get("dns") or {}
        if dns:
            add("helper", "dns", dns, bool(dns.get("addrs")))
        for key, stage in (("tcp_connect", "tcp"), ("tls_handshake", "tls")):
            for row in (control.get(key) or {}).values():
                add("helper", stage, row, boolean(row.get("status")))
        if control.get("http_request"):
            h = control["http_request"]
            http("helper", h, h.get("status_code"))
    return [dict(observer=role, stage=stage, state=state, error=error, method=method,
                 status=status, count=count)
            for (role, stage, state, error, method, status), count in counts.items()]


def dns_comparison(raw):
    """Compare answer sets for the input hostname only. No network or exported addresses."""
    keys = raw["test_keys"]
    host = urlsplit(raw["input"]).hostname
    helper = (keys.get("control") or {}).get("dns") or {}
    result = {"A":"unknown", "AAAA":"unknown"}
    if not host or keys.get("control_failure") or helper.get("failure") or "failure" not in helper:
        return result

    def addresses(values, version):
        result = set()
        for value in values:
            if not isinstance(value, str):
                continue
            try:
                addr = ip_address(value)
            except ValueError:
                continue
            if addr.version == version:
                result.add(addr)
        return result

    for family, version, field in (("A", 4, "ipv4"), ("AAAA", 6, "ipv6")):
        remote = addresses(helper.get("addrs") or [], version)
        probe = addresses((a.get(field) for q in attempts(keys, "queries")
                           if (q.get("hostname") or "").lower().rstrip(".") == host.lower().rstrip(".")
                           and q.get("query_type") == family and "failure" in q and q["failure"] is None
                           for a in q.get("answers") or [] if a.get("answer_type") == family), version)
        if remote and probe:
            result[family] = "equal" if remote == probe else "overlap" if remote & probe else "disjoint"
    return result


def adapt(raw, listing, case, group):
    if (raw.get("test_name") != "web_connectivity" or raw.get("data_format_version") != "0.2.0"
            or raw.get("test_version") not in {"0.4.2", "0.4.3"}
            or listing.get("test_name") != raw["test_name"]
            or not raw.get("report_id") or raw["report_id"] != listing.get("report_id")
            or raw.get("input") != listing.get("input")):
        raise ValueError("Unexpected measurement identity or version")
    keys = raw["test_keys"]
    start = datetime.strptime(raw["measurement_start_time"], "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc)
    runtime = raw.get("test_runtime")
    blocking = keys.get("blocking")
    return dict(id=case, group=group, source=SOURCE, format=raw["data_format_version"],
                test_version=raw["test_version"], start_utc=start.isoformat(),
                test_runtime_seconds=runtime if type(runtime) in (float, int) and math.isfinite(runtime) and runtime >= 0 else None,
                dns_address_sets=dns_comparison(raw), observations=observations(keys), ground_truth=None, injected_condition=None,
                dataset_inference=dict(api_anomaly=boolean(listing.get("anomaly")),
                    api_confirmed=boolean(listing.get("confirmed")), accessible=boolean(keys.get("accessible")),
                    blocking=blocking if type(blocking) is bool else enum(blocking, BLOCKING),
                    dns_consistency=enum(keys.get("dns_consistency"), {"consistent","inconsistent"})))


def import_archive(directory: Path):
    groups, cases, pages, seen = {}, [], [], set()
    for i, stratum in enumerate(STRATA):
        page, provenance = read(directory / f"page-{i}.json")
        rows = page["results"]
        if not 0 < len(rows) <= LIMIT:
            raise ValueError("Unexpected selection length")
        pages.append(dict(query=query(stratum), **provenance))
        for j, row in enumerate(rows):
            raw, proof = read(directory / f"raw-{i}-{j}.json")
            uid = row["measurement_uid"]
            if uid in seen or raw.get("probe_cc") != stratum[0]:
                raise ValueError("Unexpected selection membership")
            seen.add(uid)
            group = groups.setdefault(raw["report_id"], f"G{len(groups)+1:02}")
            case = adapt(raw, row, f"M{len(cases)+1:02}", group)
            cases.append(dict(**case, raw=proof))
    return dict(version=VERSION, source=SOURCE, license="CC-BY-NC-SA-4.0", pages=pages, cases=cases)
