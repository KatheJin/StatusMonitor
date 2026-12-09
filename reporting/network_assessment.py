"""Offline interpretation of one active-network-v1 run and its retained predecessors."""
from datetime import timedelta
import math
from statistics import median

from reporting.active_network import VERSION as INPUT_VERSION
from reporting.network_path import STAGES
from reporting.signals import CATALOG, moment


VERSION = "network-assessment-v1"
MIN_HISTORY = 5
WINDOW = timedelta(days=30)
DNS_FAILURES = {"name_not_found", "resolver_failure", "resolver_timeout", "dns_failure"}
PATH_GATES = {"tunnel_mismatch", "route_unconfirmed", "vpn_not_ready", "source_mismatch",
              "source_bind_failed", "scope_mismatch", "peer_unverified"}
PROXY_ERRORS = {"proxy_connect_failed", "proxy_rejected", "proxy_negotiation_failed"}
HTTP = {"http_ok", "http_redirect", "http_status_error"}


def number(value):
    return type(value) in (int, float) and math.isfinite(value) and value >= 0


def within(start, end, seconds):
    try:
        return 0 <= (moment(end) - moment(start)).total_seconds() <= seconds
    except (ValueError, TypeError, OverflowError):
        return False


def phase(sample):
    outcome = sample.get("outcome")
    quality = sample.get("quality")
    if outcome in PATH_GATES and quality in {"missing","skipped"}:
        return "path_unverified"
    if outcome in DNS_FAILURES and quality in {"observed","skipped"}:
        return "dns_issue"
    if sample.get("quality") != "observed":
        return "unmeasured"
    if outcome in HTTP:
        status = sample.get("status")
        if type(status) is not int or not 200 <= status <= 599:
            return "unmeasured"
        expected = "http_ok" if status < 300 else "http_redirect" if status < 400 else "http_status_error"
        if expected != outcome:
            return "unmeasured"
        return "http_issue" if status >= 400 else "responded"
    if outcome in PROXY_ERRORS:
        return "proxy_issue"
    return {"tcp_failure":"tcp_issue", "tls_failure":"tls_issue", "request_timeout":"timeout_issue",
            "protocol_error":"protocol_issue"}.get(outcome, "unmeasured")


def endpoints(run):
    """Each entry maps to one stage or to one target within a multi-path stage."""
    evidence = run["evidence"]
    for key in ("target", "control", "system", "http", "socks5h"):
        stage = evidence.get(key, {})
        if key in ("target", "control"):
            if stage.get("target"):
                yield key, "system", stage, stage
        else:
            for i, sample in enumerate(stage.get("samples", ())):
                if sample.get("path") == key:
                    yield f"{key}#samples/{i}", key, sample, stage


def dns_reading(run, row):
    return row.get("dns") or run["evidence"].get("dns", {}).get("targets", {}).get(row["target"], {})


def conflicts(run, row):
    dns_outcome = dns_reading(run,row).get("outcome")
    if row.get("outcome") in DNS_FAILURES and row.get("quality")=="skipped" and dns_outcome=="resolved":
        return True
    if row.get("quality") != "observed" or row.get("outcome") not in HTTP:
        return False
    return (phase(row) == "unmeasured" or row.get("peer_matches_pin") is False or
            row.get("source_matches_bind") is False or row.get("proxy_peer") is False or
            dns_outcome in DNS_FAILURES)


def comparison_key(run, path, sample):
    """Only compare the measured protocol and identifiable transport context."""
    if (run.get("version") != INPUT_VERSION or sample.get("method") != "HEAD" or phase(sample) != "responded"
            or conflicts(run,sample) or not within(run["started"],sample.get("ended"),90)):
        return None
    zone = sample.get("zone")
    key = (run["vantage"], run["profile"], zone, path, sample["target"], sample["method"], sample["status"])
    if zone == "loopback":
        return key
    if zone != "external":
        return None
    if path in ("http", "socks5h"):
        proxy = run["evidence"].get("environment", {}).get("endpoints", {}).get(path)
        return (*key, proxy) if proxy and sample.get("proxy_peer") is True else None
    route = sample.get("route_check") or {}
    index = route.get("selected_index")
    if type(index) is not int or index <= 0 or sample.get("peer_matches_pin") is not True:
        return None
    vpn = run["profile"] == "vpn-once"
    if route.get("result") != ("tunnel_matched" if vpn else "route_observed"):
        return None
    if vpn and (route.get("expected_index") != index or sample.get("source_matches_bind") is not True):
        return None
    default = run["evidence"].get("route", {})
    return (*key, default.get("gateway"), default.get("physical_adapter"), index,
            route.get("resolved_ipv4")) if route.get("resolved_ipv4") else None


def historical_samples(current, history):
    start = moment(current["started"])
    groups = {}
    for previous in history:
        if previous["id"] == current["id"] or previous["state"] != "completed":
            continue
        began = moment(previous["started"])
        if not start - WINDOW <= began < start:
            continue
        for loc, path, row, _ in endpoints(previous):
            key = comparison_key(previous, path, row)
            elapsed = row.get("timings", {}).get("elapsed_ms")
            if (key and number(elapsed) and within(previous["started"], row.get("ended"), 90)
                    and moment(row["ended"]) < start):
                groups.setdefault(key, {})[previous["id"]] = (elapsed, row["ended"], previous["id"] + "/" + loc)
    return groups


def baseline(key, current_ms, history):
    samples = list(history.get(key, {}).values()) if key else []
    times = [s[1] for s in samples]
    result = dict(state="baseline_insufficient", n=len(samples), minimum=MIN_HISTORY, unit="ms",
                  current_ms=current_ms, median_ms=None, mad_ms=None, limit_ms=None,
                  first=min(times, key=moment) if times else None, last=max(times, key=moment) if times else None,
                  refs=[s[2] for s in samples])
    if not key or not number(current_ms) or len(samples) < MIN_HISTORY:
        return result
    values = [s[0] for s in samples]
    center = median(values)
    mad = median(abs(v-center) for v in values)
    limit = center + max(3 * mad, center * .5, 50)
    return dict(result, state="latency_rise" if current_ms > limit else "within_reference",
                median_ms=center, mad_ms=mad, limit_ms=limit)


def assess(run, history=()):
    """Read-only report. All finding references resolve to this run's evidence catalog."""
    if run.get("version") != INPUT_VERSION:
        raise ValueError("Unsupported network observation version")
    raw = run["evidence"]
    catalog, findings, baselines = {}, [], []
    previous = historical_samples(run, history)
    def observe(location, source, scope, at, quality, metric, value, unit):
        ref = run["id"] + "/" + location
        catalog[ref] = dict(source=source, scope=scope, utc=at, quality=quality, metric=metric, value=value, unit=unit)
        return ref

    def finding(rule, hypothesis, action, support, contrary=()):
        findings.append(dict(rule=rule, hypothesis=hypothesis, next_check=action,
                             supporting=list(support), contrary=list(contrary)))

    ok, failed, missing, checks = [], [], [], []
    for loc, path, row, stage in endpoints(run):
        kind = "evidence_conflict" if conflicts(run,row) else phase(row)
        at = row.get("ended") or stage.get("observed_utc")
        timely = within(run["started"], at, 90)
        if not timely:
            kind = "unmeasured"
        ref = observe(loc, path, row["target"], at, row.get("quality") if timely else "stale", "transfer",
                      row.get("status") if kind in ("responded","http_issue") else row.get("outcome"),
                      "HTTP" if kind in ("responded","http_issue") else "outcome")
        checks.append((kind, ref, row["target"], path))
        dns = dns_reading(run,row)
        if dns:
            observe(loc+"#dns", dns.get("responsibility","os"), row["target"], dns.get("observed_utc") or at,
                             dns["outcome"],"dns",dns.get("elapsed_ms"),"ms")
        route_check = row.get("route_check")
        if route_check:
            observe(loc+"#route", "windows_route", row["target"], route_check["checked_utc"], route_check["result"],
                    "destination_route",route_check["selected_index"],"ifIndex")
        if kind == "responded":
            ok.append(ref)
        elif kind in ("unmeasured", "path_unverified", "evidence_conflict"):
            missing.append("path_evidence")
        else:
            failed.append(ref)
        timing = row.get("timings", {})
        for metric in STAGES:
            if number(timing.get(metric)):
                observe(loc+"#"+metric, path, row["target"], at, row.get("quality"), metric, timing[metric], "ms")
        if kind == "responded":
            elapsed = timing.get("elapsed_ms")
            b = baseline(comparison_key(run,path,row), elapsed if number(elapsed) else None, previous)
            baselines.append(dict(b, target=row["target"], path=path, anchor=ref))
    for kind, ref, target, path in checks:
        if kind in ("responded", "unmeasured"):
            continue
        controls = [r for k,r,t,p in checks if k=="responded" and (t==target or p==path)
                    and (within(catalog[r]["utc"],catalog[ref]["utc"],90)
                         or within(catalog[ref]["utc"],catalog[r]["utc"],90))]
        hypothesis, action = {
            "dns_issue":("resolver_or_name", "advice_dns"), "tcp_issue":("path_or_listener","compare_connect"),
            "tls_issue":("tls_peer_or_trust","check_tls"), "http_issue":("http_responder","check_http"),
            "proxy_issue":("proxy_path","check_proxy"), "path_unverified":("unknown","check_route"),
            "timeout_issue":("unknown","compare_connect"), "protocol_issue":("unknown","compare_connect"),
            "evidence_conflict":("unknown","inspect_records"),
        }[kind]
        supporting = [ref]
        if ref+"#dns" in catalog:
            if kind == "dns_issue":
                supporting.append(ref+"#dns")
            elif kind == "evidence_conflict":
                controls.append(ref+"#dns")
        if kind == "path_unverified" and ref+"#route" in catalog:
            supporting.append(ref+"#route")
        finding(kind,hypothesis,action,supporting,controls)
    for b in baselines:
        if b["state"] == "latency_rise":
            finding("latency_rise","changed_latency","compare_history",[b["anchor"]+"#elapsed_ms"])
    route = raw.get("route") or raw.get("environment", {}).get("route", {})
    if route:
        loc = "route" if "route" in raw else "environment#route"
        observe(loc,"windows_route","observer",route.get("observed_utc") or raw.get("environment",{}).get("observed_utc"),
                route.get("quality"),"default_route",route.get("interface_index"),"ifIndex")
    env = route.get("connection") or raw.get("environment", {})
    for key in ("system_proxy","pac","auto_detect","winhttp","connected_profiles"):
        if key in env:
            observe(("route" if "route" in raw else "environment")+"#"+key, "settings", "observer",
                    (raw.get("route") or env).get("observed_utc"), "configured" if env[key] is not None else "unknown",
                    key,env[key],"profiles" if key=="connected_profiles" else "setting")
    icmp = raw.get("icmp", {})
    if icmp.get("scope") == "gateway":
        timely = within(run["started"],icmp.get("observed_utc"),90)
        ref = observe("icmp","icmp","gateway",icmp.get("observed_utc"),icmp.get("quality") if timely else "stale","echo_replies",
                      icmp.get("replies"),"replies")
        if icmp.get("quality") != "ok" or not icmp.get("attempts") or not timely:
            missing.append("gateway_evidence")
        elif icmp["replies"] < icmp["attempts"]:
            finding("gateway_unreachable" if icmp.get("unreachable") else "echo_incomplete",
                    "gateway_or_icmp","check_gateway",[ref], [r for r in ok if run["profile"]=="internet-once"])
    else:
        missing.append("gateway_evidence")
    host = raw.get("resources", {})
    for metric, signal in host.get("readings", {}).items():
        if metric not in CATALOG:
            continue
        value = signal.get("value")
        at = signal.get("event_at")
        valid = (signal.get("quality") == "ok" and signal.get("unit") == CATALOG[metric][2] and number(value)
                 and within(at, host.get("observed_utc"), 90)
                 and within(run["started"], host.get("observed_utc"), 90))
        ref = observe("resources#"+metric,"windows","observer",at,signal.get("quality") if valid else "unavailable",
                      metric,value if valid else None,signal.get("unit"))
        high = {"cpu":85, "read_latency":20, "write_latency":20}.get(metric)
        if valid and ((high is not None and value >= high) or (metric=="available_memory" and value <= 512*1024**2)):
            finding("host_pressure","local_contention","check_host",[ref])
    host_rules = {"cpu","available_memory","read_latency","write_latency"}
    available = {r["metric"] for r in catalog.values() if r["source"]=="windows" and r["quality"]=="ok"}
    if not host_rules & available:
        missing.append("host_evidence")
    elif host_rules - available:
        missing.append("partial_host")
    for i, fact in enumerate(host.get("observations", ())):
        if (within(run["started"],host.get("observed_utc"),90)
                and fact.get("code") in {"link_down","packet_counter_increased","busy_interface"}):
            ref = observe(f"resources#observations/{i}","windows",fact["scope"],host.get("observed_utc"),
                          "observed","interface",fact["code"],"outcome")
            # An idle secondary NIC being down is common. Its state cannot explain a transfer on another path.
            if route.get("physical_adapter") and fact["scope"] == route["physical_adapter"]:
                finding("interface_signal","local_interface","check_interface",[ref])
            else:
                missing.append("adapter_path_unlinked")
    if not baselines or any(b["state"]=="baseline_insufficient" for b in baselines):
        missing.append("baseline_insufficient")
    external = run["profile"].split("/")[0] in {"internet-once","vpn-once","path-once"}
    if not external:
        missing.append("public_unmeasured")
    if run["state"] != "completed":
        missing.append("incomplete_run")
    affected = {t for k,r,t,p in checks if r in failed}
    if "evidence_conflict" in {f["rule"] for f in findings}:
        summary = "evidence_conflict"
    elif any(t == other_t and p != other_p for k,r,t,p in checks if r in failed
           for _,other_r,other_t,other_p in checks if other_r in ok):
        summary = "paths_differ"
    elif failed:
        summary = "multiple_failures" if len(affected)>1 else "scoped_failure"
    elif any(f["rule"]=="path_unverified" for f in findings):
        summary = "vpn_withheld" if run["profile"]=="vpn-once" else "insufficient"
    elif any(f["rule"] == "latency_rise" for f in findings):
        summary = "signals_observed"
    elif run["profile"] == "gateway" and run["state"] == "completed":
        summary = ("gateway_unknown" if "gateway_evidence" in missing
                   else "gateway_all" if icmp.get("replies")==icmp["attempts"]
                   else "icmp_unreachable" if icmp.get("unreachable") else "gateway_some" if icmp.get("replies") else "no_echo")
    elif ok and len(ok)==len(checks) and run["state"]=="completed" and "/" in run["profile"]:
        summary = "path_responded"
    elif ok and len(ok)==len(checks) and run["state"]=="completed":
        summary = ("both_local" if not external else "both_responded") if len(ok)==2 else "measured_success"
    elif findings:
        summary = "signals_observed"
    else:
        summary = "insufficient"
    symptom_rules = {f["rule"] for f in findings}
    resolver_rows = [r for r in catalog.values() if r["metric"] == "dns"]
    layers = {
        "host": ("resource_signal" if "host_pressure" in symptom_rules else
                 "missing" if "host_evidence" in missing else "sampled_resources"),
        "interface": ("interface_signal" if "interface_signal" in symptom_rules else
                      "interface_sampled" if host.get("interfaces") else "missing"),
        "gateway": ("missing" if "gateway_evidence" in missing else "echo_incomplete"
                    if symptom_rules & {"echo_incomplete","gateway_unreachable"} else "gateway_answered"),
        "dns": ("dns_issue" if "dns_issue" in symptom_rules else "resolved"
                if resolver_rows and all(r["quality"]=="resolved" for r in resolver_rows) else "dns_unconfirmed"),
        "http": ("http_issue" if any(k=="http_issue" for k,*_ in checks) else "partial_response" if ok and len(ok)<len(checks) else
                 "measured_success" if ok else "unmeasured"),
    }
    return dict(version=VERSION, source_version=INPUT_VERSION, observer=run["vantage"], profile=run["profile"],
                origin=("synthetic_fixture" if run["vantage"]=="synthetic" else "local_observation" if external
                        else "gateway_and_loopback" if run["profile"]=="gateway"
                        else "local_fixture" if checks else "configuration"),
                summary=summary, next_check=findings[0]["next_check"] if findings else "advice_ok" if ok else "advice_missing",
                root_cause="unknown", layers=layers, findings=findings, missing=list(dict.fromkeys(missing)), baselines=baselines, evidence=catalog)
