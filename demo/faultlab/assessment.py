"""Blinded observation bundles. Diagnosis has no input for injection actions or scenario names."""
from collections import Counter
from datetime import datetime
import math
from statistics import median
import json
from pathlib import Path

# Only measurement criteria are loaded here. The diagnostic path has no access to the injection ledger.
RULES = json.loads(Path(__file__).with_name("criteria.json").read_bytes())
VERSION = "scoped-fault-evidence-v1"
METRICS = {
    ("observer","cycle"): ("observer","observer","cycle"),
    ("observer","http_complete"): ("path","observer-to-target","http"),
    ("observer","committed"): ("observer","observer","commit"),
    ("observer","telemetry_pulse"): ("observer","observer","alive"),
    ("observer","cpu"): ("observer","observer","cpu"),
    ("target","app_response"): ("target","target","application"),
    ("target","cpu"): ("target","target","cpu"),
    ("target","telemetry_pulse"): ("target","target","alive"),
    ("witness","direct"): ("path","witness-to-target","http"),
    ("witness","writer_pulse"): ("observer","independent-db-writer","visible"),
}
PAYLOAD = {"cycle":("cycle",), "http_complete":("cycle","status","ms","error"),
           "committed":("cycle","check","delay_ms"),"cpu":("cores","interval"),
           "app_response":("status","ms"),"direct":("status",),"writer_pulse":("visible",),"telemetry_pulse":()}
OPTIONS = {"cycle_interruption":"K-RUNTIME@1#worker","persistence_delay":"K-RUNTIME@1#worker",
           "slow_http":None,"http_503":"K-HTTP@1#origin","isolated_path":"K-TRANSPORT@1#phases",
           "target_pressure":"K-HOST@1#cpu","observer_pressure":"K-HOST@1#cpu",
           "healthy_under_load":None,"timeout":"K-TRANSPORT@1#timeout","insufficient":None}


def validate_projection(bundle):
    if (bundle["version"]!=VERSION or bundle["topology"]!="shared-physical-host"
            or bundle["shared_host_metrics"]!="not_collected"
            or not set(bundle["unavailable"]) <= {"observer","target","witness","writer"}):
        raise ValueError("Unsupported evidence contract")
    for key in ("quota_cores","cadence_s","baseline_s","window_s","recovery_s"):
        v = bundle[key]
        if type(v) not in (int,float) or not math.isfinite(v) or not 0<v<=900:
            raise ValueError("Invalid measurement window")
    fields = {(role, *values): set(PAYLOAD[metric])
              for (role,metric),values in METRICS.items()}
    metadata = {"id","t","source","scope","component","metric"}
    rows=bundle["observations"]
    if len(rows)>15000:
        raise ValueError("Observation limit")
    for i,r in enumerate(rows,1):
        identity = (r["source"],r["scope"],r["component"],r["metric"])
        if (identity not in fields or set(r)!=metadata|fields[identity] or r["id"]!=f"E{i}"
                or type(r["t"]) not in (float,int) or not math.isfinite(r["t"])
                or not -bundle["baseline_s"]<=r["t"]<bundle["window_s"]+bundle["recovery_s"]
                or (i>1 and r["t"]<rows[i-2]["t"])):
            raise ValueError("Invalid evidence identity or attribution")
        for key in fields[identity]:
            value=r[key]
            if key=="error":
                if value not in (None,"timeout","ConnectError","ReadError","RemoteProtocolError","other"):
                    raise ValueError("Unrecognized error category")
            elif value is None and key in ("status","visible"):
                continue
            elif type(value) not in (int,float) or not math.isfinite(value) or value<0:
                raise ValueError("Invalid numeric observation")


def make_bundle(streams, bounds, withheld=()):
    clock={k:datetime.fromisoformat(v) for k,v in bounds.items()}
    if not clock["baseline"] < clock["start"] < clock["release"] < clock["end"]:
        raise ValueError("Invalid observation boundaries")
    origin=clock["start"]
    rows=[]
    for (role,metric),(scope,component,name) in METRICS.items():
        if role in withheld or (metric=="writer_pulse" and "writer" in withheld):
            continue
        for sample in streams[role]:
            if sample["metric"]!=metric:
                continue
            at=datetime.fromisoformat(sample["at"])
            if not clock["baseline"]<=at<clock["end"]:
                continue
            payload={k:sample[k] for k in PAYLOAD[metric]}
            for key,value in payload.items():
                if key=="error":
                    if value not in {None,"timeout","ConnectError","ReadError","RemoteProtocolError"}:
                        payload[key]="other"
                elif value is not None and (type(value) not in (float,int) or not math.isfinite(value) or value<0):
                    raise ValueError("Invalid measurement")
            rows.append(dict(t=round((at-origin).total_seconds(),6),source=role,scope=scope,
                             component=component,metric=name,**payload))
    rows.sort(key=lambda x:(x["t"],x["source"],x["metric"]))
    # Preserve joins and commit visibility without exposing global IDs or chronological case order.
    for fields in (("cycle",), ("check","visible")):
        values=sorted({r[k] for r in rows for k in fields if r.get(k) is not None})
        aliases={value:i for i,value in enumerate(values,1)}
        for r in rows:
            for k in fields:
                if r.get(k) is not None:
                    r[k]=aliases[r[k]]
    for i,row in enumerate(rows,1):
        row["id"]=f"E{i}"
    return dict(version=VERSION, topology="shared-physical-host", shared_host_metrics="not_collected",
                quota_cores=.5, cadence_s=1, baseline_s=(origin-clock["baseline"]).total_seconds(),
                window_s=(clock["release"]-origin).total_seconds(),recovery_s=(clock["end"]-clock["release"]).total_seconds(),
                unavailable=sorted(withheld), observations=rows)


def assess(bundle):
    validate_projection(bundle)
    length=bundle["window_s"]
    rows=bundle["observations"]
    phase=[r for r in rows if RULES["guard_seconds"]<r["t"]<length-.4]
    def select(component,metric,source=phase):
        return [r for r in source if r["component"]==component and r["metric"]==metric]
    http=select("observer-to-target","http")
    direct=select("witness-to-target","http")
    writer=select("independent-db-writer","visible")
    cycles=select("observer","cycle")
    alive=select("observer","alive")
    slow=[r for r in http if r["status"]==200 and r["ms"]>=RULES["slow_ms"]]
    down=[r for r in http if r["status"]!=200]
    healthy=[r for r in http if r["status"]==200 and r["ms"]<RULES["slow_ms"]]
    control=[r for r in direct if r["status"]==200]
    findings={}
    def found(code,support,against=()):
        findings[code]=dict(support=[r["id"] for r in support],against=[r["id"] for r in against],
                            certainty="observed_pattern",knowledge=OPTIONS[code])
    cpus={}
    for role in ("target","observer"):
        vals=select(role,"cpu")
        cpus[role]=round(sum(r["cores"] for r in vals)/len(vals),3) if vals else None
        elevated=[r for r in vals if r["cores"]>=RULES["hot_cores"]]
        if len(elevated)>=2:
            found(role+"_pressure", elevated[:2], healthy[:1])
    if slow:
        found("slow_http",slow[:2])
    if any(r["status"]==503 for r in down):
        found("http_503",[r for r in down if r["status"]==503][:2])
    if any(r["error"]=="timeout" for r in down):
        found("timeout",[r for r in down if r["error"]=="timeout"][:2])
    unreachable=[r for r in down if r["status"] is None]
    aligned=[(r,c) for r in unreachable for c in control if abs(r["t"]-c["t"])<=2]
    if aligned:
        r,c=aligned[0]
        found("isolated_path",[r,c])
    if healthy and not down and not slow and ("target_pressure" in findings or "observer_pressure" in findings):
        found("healthy_under_load",healthy[:2])
    before=[r for r in rows if r["t"]<0]
    after=[r for r in rows if r["t"]>=length]
    post_cycles=select("observer","cycle",after)
    # A completion with no observed commit in the intervention could be waiting on storage.
    # The absence of a cycle alone is ambiguous, particularly if visibility samples are lost.
    completed = select("observer-to-target","http",[r for r in rows if r["t"]<length])
    committed = {r["cycle"] for r in select("observer","commit",[r for r in rows if r["t"]<length])}
    open_cycles = {r["cycle"] for r in select("observer","cycle",[r for r in rows if r["t"]<length])} - committed
    pending = bool(open_cycles) or any(r["cycle"] not in committed for r in completed)
    def continuously_sampled(samples):
        times=[RULES["guard_seconds"], *(r["t"] for r in samples), length-.4]
        return all(b-a<=3 for a,b in zip(times,times[1:]))
    if (not pending and continuously_sampled(alive) and continuously_sampled(writer) and not cycles and not select("observer-to-target","http",phase) and len(alive)>=3 and len(writer)>=2
            and len({r["visible"] for r in writer})==1 and select("observer","cycle",before) and post_cycles):
        # A pending completed HTTP probe with subsequent delayed commit is discriminating evidence for B.
        found("cycle_interruption",[alive[0],alive[-1],writer[0],post_cycles[0]])
    for c in select("observer","commit",after):
        match=next((r for r in rows if r["component"]=="observer-to-target" and r["cycle"]==c["cycle"]
                    and -.5<=r["t"]<length-RULES["guard_seconds"]),None)
        unseen=[r for r in writer if match and r["t"]>match["t"] and (r["visible"] or 0)<c["check"]]
        visible=next((r for r in select("independent-db-writer","visible",after) if (r["visible"] or 0)>=c["check"]),None)
        if c["delay_ms"]>=RULES["delayed_commit_ms"] and unseen and visible:
            findings.pop("cycle_interruption",None)
            found("persistence_delay",[match,unseen[-1],c,visible])
    if not findings:
        found("insufficient",[])
    restarted_cycles = {r["cycle"] for r in post_cycles}
    post_ok=[r for r in select("observer-to-target","http",after)
             if r["cycle"] in restarted_cycles and r["status"]==200 and r["ms"]<RULES["slow_ms"]]
    recovered=next((r for r in select("observer","commit",after) if any(h["cycle"]==r["cycle"] for h in post_ok)),None)
    delay=[r["delay_ms"] for r in select("observer","commit",rows)]
    times=[r["t"] for r in rows if r["component"]=="observer" and r["metric"]=="commit"]
    intervals = {}
    for name, segment in (("baseline",before), ("intervention",phase), ("recovery",after)):
        attempts = select("observer-to-target","http",segment)
        successes = [r["ms"] for r in attempts if r["status"]==200]
        intervals[name] = dict(observed_attempts=len(attempts), successes=len(successes),
                               success_median_ms=round(median(successes),2) if successes else None)
    return dict(findings=findings,measurements=dict(intervals=intervals,http_status=dict(Counter(str(r["status"]) for r in http)),
                slow=len(slow),cycles=len(cycles) if alive else None,writer_pulses=len(writer) if writer else None,
                observer_http_samples=len(http), witness_http_samples=len(direct),
                direct_200=len(control) if direct else None,cpu_mean_cores=cpus,commit_wait_max_ms=round(max(delay),1) if delay else None,
                commit_gap_max_s=round(max((b-a for a,b in zip(times,times[1:])),default=0),2) if len(times)>1 else None,
                recovery_commit_s=round(recovered["t"]-length,3) if recovered else None))
