"""Bounded, read-only projection for local reporting and dashboard consumers."""
from contextlib import closing
from datetime import timedelta
import json
import math
from pathlib import Path
import re
import sqlite3
from time import monotonic

from reporting.host_history import stamp
from reporting.network_path import APP_ID, OUTCOMES, ROLES, STAGES, VERSION, ZONES
from reporting.signals import moment, signal


def observation(raw, role, scope, digest):
    row=json.loads(raw)
    outcome=row["outcome"]
    status=row["status"]
    timings=row["timings"]
    if (set(row)!={"outcome","status","timings","started","ended","observed","adapter","reason"}
            or outcome is not None and outcome not in OUTCOMES
            or row["reason"] not in ({"unavailable","clock_discontinuity","scope_mismatch"} if outcome is None else {None})
            or status is not None and (type(status) is not int or not 100<=status<=599)
            or row["adapter"] is not None and not re.fullmatch(r"nic-[0-9a-f]{12}",row["adapter"])
            or set(timings)!=set(STAGES) or any(v is not None and
                (type(v) not in (int,float) or not math.isfinite(v) or not 0<=v<=12000) for v in timings.values())):
        raise ValueError("Invalid path record.")
    ranges = {"http_ok": range(200, 300), "http_redirect": range(300, 400), "http_status_error": range(400, 600)}
    if outcome in ranges and status not in ranges[outcome]:
        raise ValueError("Inconsistent HTTP outcome.")
    t,obs=moment(row["ended"]),moment(row["observed"])
    started=moment(row["started"])
    if (started>t or t>obs or any(row[k]!=stamp(dt) for k,dt in
        (("started",started),("ended",t),("observed",obs)))):
        raise ValueError("Invalid attempt times.")
    component=f"{scope['vantage']}-{scope['zones'][role]}-{digest[:12]}"
    code=OUTCOMES.index(outcome) if outcome is not None else None
    quality="stale" if row["reason"]=="clock_discontinuity" else "ok" if outcome else "missing"
    s=signal(role+"_probe_result",component,t,obs,code,quality=quality,reason=row["reason"])
    return s, {**row,"evidence_id":s.id,"role":role,"zone":scope["zones"][role],"vantage":scope["vantage"]}


def read_paths(path, evidence, *, deadline=None):
    period=evidence["scope"]
    bounds=tuple(stamp(moment(period[k])) for k in ("start","end","snapshot_at"))
    selected={}
    summaries={}
    with closing(sqlite3.connect(Path(path).resolve().as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
        if deadline is not None:
            db.set_progress_handler(lambda: int(monotonic() >= deadline), 4000)
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        if db.execute("PRAGMA application_id").fetchone()[0]!=APP_ID or db.execute("PRAGMA user_version").fetchone()[0]!=1:
            raise ValueError("Wrong archive.")
        (digest,raw),=db.execute("SELECT digest,scope FROM config LIMIT 2")
        scope=json.loads(raw)
        if ((scope["monitor"],scope["revision"])!=(period["monitor"],period["revision"])
                or scope["vantage"] not in {"windows","docker","host"} or not re.fullmatch("[0-9a-f]{64}",digest)
                or not set(scope["zones"])<=ROLES or "target" not in scope["zones"]
                or not set(scope["zones"].values())<=ZONES):
            raise ValueError("Unverified scope.")
        where="ended>=? AND ended<? AND json_extract(record,'$.observed')<=?"
        for role in scope["zones"]:
            counts=dict(db.execute("SELECT coalesce(json_extract(record,'$.outcome'),'unknown'),count(*) FROM attempts "
                                   "WHERE role=? AND "+where+" GROUP BY 1",(role,*bounds)))
            if not set(counts)<=set(OUTCOMES)|{"unknown"}:
                raise ValueError("Unknown outcome.")
            summaries[role]={"zone":scope["zones"][role],"counts":counts,"latest":None}
            def latest(lo,hi):
                hit=db.execute("SELECT ended,record FROM attempts WHERE role=? AND "+where+
                               " AND ended>=? AND ended<=? ORDER BY ended DESC,seq DESC LIMIT 1",
                               (role,*bounds,lo,hi)).fetchone()
                if hit:
                    sig, detail=observation(hit[1],role,scope,digest)
                    if detail["ended"]!=hit[0]:
                        raise ValueError("Inconsistent observation index.")
                    selected[sig.id]=(sig,detail)
                    return detail
            summaries[role]["latest"]=latest(bounds[0],bounds[1])
            for event in evidence["anchors"]["events"]:
                if event["metric"] not in {"gap","incident"}:
                    t=moment(event["event_at"])
                    latest(stamp(t-timedelta(seconds=30)),stamp(t))
    signals=[s for s,_ in selected.values()]
    for s,detail in selected.values():
        if detail["role"]=="target" and s.quality=="ok" and detail["status"] is not None:
            signals.append(signal("target_probe_http_status",s.scope,moment(s.event_at),moment(s.observed_at),detail["status"]))
    return signals, dict(version=VERSION,status="loaded",vantage=scope["vantage"],
                endpoints=summaries,attempts={key:d for key,(_,d) in selected.items()})


def comparisons(paths):
    """Compare only bounded completed observations. Preserve both vantage identities and times."""
    findings=[]
    recent=[]
    def compare(code,a,b):
        if abs((moment(a["ended"])-moment(b["ended"])).total_seconds())<=10:
            findings.append(dict(code=code,evidence=[a["evidence_id"],b["evidence_id"]],
                                 observed_utc=[a["ended"],b["ended"]],certainty="observation_only"))
    failures={"dns_failure","tcp_failure","tls_failure","request_timeout"}
    for p in paths:
        if p["status"]!="loaded":
            continue
        pair={role:e["latest"] for role,e in p["endpoints"].items() if e["latest"]}
        recent.extend(pair.values())
        a,b=pair.get("target"),pair.get("control")
        if a and b and a["outcome"] in failures|{"http_status_error"}:
            if b["outcome"]=="http_ok":
                compare("target_failed_control_ok",a,b)
            elif a["outcome"] in failures and b["outcome"] in failures:
                compare("two_observed_paths_failed",a,b)
    for a in recent:
        if a["zone"] in {"loopback","docker"} and a["outcome"]=="http_ok":
            for b in recent:
                if b["zone"]=="external" and b["outcome"] in failures:
                    compare("local_ok_external_attempt_failed",a,b)
    return findings
