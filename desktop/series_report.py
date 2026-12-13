"""Project one immutable selection back into the established evidence and RAG contract."""
from contextlib import closing
from datetime import datetime, timezone
from hashlib import sha256
import re
import struct

from desktop.monitor import APP, connect
from desktop.timeline import failure, pressure, read
from reporting import network_assessment as rules
from reporting import network_advice
from reporting.network_plan import build


def stamp(at):
    return datetime.fromtimestamp(at, timezone.utc).isoformat()


def identity(session, view):
    # Preserve each SQLite REAL boundary bit for bit. Rounding a lower bound up
    # can silently omit the first sample from the separately rebuilt preview.
    bounds = struct.pack(">dd", view["start"], view["end"]).hex()
    return "series." + session["id"] + "." + bounds


def assessment(session, view, rows):
    catalog, findings, missing, baselines = {}, [], [], []
    public = session["scope"] == "public"

    def fact(r, metric, value, unit, source="system", quality="observed"):
        ref = f"point-{round(r['at']*1e6)}/{metric}"
        catalog[ref] = dict(utc=stamp(r["at"]), metric=metric, value=value, unit=unit, quality=quality,
                            source=source, scope="host" if source == "windows" else "path")
        return ref

    def finding(rule, support, candidate, contrary=()):
        findings.append(dict(rule=rule, hypothesis=candidate, supporting=[support], contrary=list(contrary)))

    successes = [r for r in rows if failure(r) == "responded"]
    failed = [r for r in rows if failure(r) not in ("responded", "unmeasured")]
    raised = [r for r in rows if "latency_rise" in r["issues"]]
    pressured = [r for r in rows if pressure(r)]
    anchor = (failed or raised or pressured or successes or rows)[0] if rows else None
    control = min(successes, key=lambda r: abs(r["at"]-anchor["at"])) if successes else None
    if control and (not failed or abs(control["at"] - anchor["at"]) <= 90):
        success = fact(control, "transfer", control["status"], "HTTP")
    else:
        success = None
    if failed:
        row = failed[0]
        kind = failure(row)
        value = row.get("status") if kind == "http_issue" else row.get("dns") if kind == "dns_issue" else row["outcome"]
        ref = fact(row, "transfer", value, "HTTP" if kind == "http_issue" else "outcome",
                   quality="skipped" if kind == "dns_issue" else "observed")
        finding(kind, ref, dict(dns_issue="resolver_or_name", tcp_issue="path_or_listener",
                tls_issue="tls_peer_or_trust", http_issue="http_responder").get(kind, "unknown"),
                [success] if success else [])
    if raised:
        r = raised[0]
        ref = fact(r, "elapsed_ms", r["elapsed_ms"], "ms")
        baselines.append(dict(view["baseline"], state="latency_rise", anchor=ref))
        # Use the same phase reference convention as a one-shot assessment.
        catalog[ref + "#elapsed_ms"] = catalog.pop(ref)
        finding("latency_rise", ref + "#elapsed_ms", "changed_latency")
    if pressured:
        r = next((r for r in pressured if r["at"] == anchor["at"]), pressured[0])
        metric = pressure(r)[0]
        unit = {"cpu":"%", "available_memory":"B"}.get(metric, "ms/op")
        finding("host_pressure", fact(r, metric, r[metric], unit, "windows", "ok"), "local_contention")
    if session["scope"] == "gateway" and view["attempts"] > view["replied"]:
        finding("echo_incomplete", fact(anchor, "echo_replies", view["replied"], "replies", "icmp", "ok"),
                "gateway_or_icmp")
    if not public:
        missing.append("public_unmeasured")
    if view["baseline"]["n"] < 5:
        missing.append("baseline_insufficient")
    if view["gap_count"] or view["missing"] or view["coverage"] < 100:
        missing.append("incomplete_run")
    summary = "signals_observed" if findings else "measured_success" if success and not failed else "insufficient"
    return dict(version=rules.VERSION, origin="local_fixture" if session["scope"] == "loopback" else "local_observation",
                profile="monitoring", evidence=catalog, summary=summary, findings=findings, missing=missing,
                root_cause="unknown", baselines=baselines,
                window={k:view[k] for k in ("samples","ok","errors","overlap","gap_count","missing","attempts","replied")}
                | {"jumps": view["issues"].get("rtt_jump", 0)})


def enrich(session, view, rows):
    data = assessment(session, view, rows)
    local = network_advice.prepare(data)
    view["cards"] = local["cards"]
    if session["state"] in ("complete", "stopped", "interrupted") and rows and (local["bundle"]["findings"] or view["ok"]):
        view["reportId"] = identity(session, view)


def prepare(path, run, model, language):
    match = re.fullmatch(r"series\.([0-9a-f]{32})\.([0-9a-f]{32})", run)
    if not match or not path.is_file():
        raise ValueError("series_selection")
    key, bounds = match.groups()
    start, end = struct.unpack(">dd", bytes.fromhex(bounds))
    with closing(connect(path)) as db:
        db.execute("BEGIN")
        if (db.execute("PRAGMA application_id").fetchone()[0] != APP or
                db.execute("PRAGMA user_version").fetchone()[0] != 1):
            raise ValueError("series_archive")
        cursor = db.execute("SELECT * FROM sessions WHERE id=? AND scope!='quality' AND state IN ('complete','stopped','interrupted')", (key,))
        row = cursor.fetchone()
        if not row:
            raise ValueError("series_missing")
        session = dict(zip([c[0] for c in cursor.description], row))
        view, rows = read(db, session, start=start, end=end)
        if not rows or identity(session, view) != run:
            raise ValueError("series_changed")
    preview, local, options = build(sha256(run.encode()).hexdigest()[:32], assessment(session, view, rows), model, language)
    preview["selection"]["run"] = run
    return preview, local, options
