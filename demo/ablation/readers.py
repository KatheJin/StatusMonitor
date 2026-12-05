"""Export de-identified reader packets and a separate operator key; never fabricate a reader rating."""
from collections import Counter
from decimal import Decimal
from math import ceil
import csv
from hashlib import sha256
import json
from pathlib import Path
import random
import secrets

from demo.ablation.prepare import blob
from demo.ablation.requests import METHODS, alternatives, schema, schema_valid, verify, wire
from demo.faultlab.review import COUNTS, RATES, STAGES, grounded_counts

TESTS={
    "compare_application_and_path_latency":"Align observer duration with target response time. Slow target timing supports an application delay; fast target timing warrants a path or observer comparison.",
    "compare_status_on_both_paths":"Compare the same target from the two paths. Matching 503s favour a common responder; a healthy witness warrants checking path-specific handling.",
    "compare_paths_to_same_target":"Align both attempts to the same target. A successful witness distinguishes path-specific failure from a failure seen on both paths.",
    "compare_deadlines_and_target_completion":"Compare the observer deadline with target completion and witness timing. A late target completion differs from a timeout confined to one vantage.",
    "compare_target_cpu_and_http":"Compare target cgroup CPU and timed requests across baseline, window and recovery. High CPU with fast responses weakens a claim of observed HTTP degradation.",
    "compare_observer_cpu_and_http":"Compare observer cgroup load, cycle timings and independent target timings. Check whether the delay also appears away from the observer.",
    "compare_http_to_baseline":"Compare observed successful response durations and failures against baseline; high utilization alone leaves the HTTP impact open.",
    "compare_cycle_to_writer":"Align cycle starts and HTTP completions with independent writer heartbeats. A live writer with absent cycles differs from completed probes awaiting visibility.",
    "join_completion_to_visibility":"Join the same cycle's HTTP completion and commit with witness reads. An outstanding completed request differentiates persistence delay from missing execution.",
}
GRADE_FIELDS=(*COUNTS,"insufficient","abstained","appropriate_abstention","novelty","note")
PAIR_GRADES=("left","tie","right","ungradable")


def expand(evidence):
    rows=[]
    for table in evidence["tables"]:
        for cells in table["rows"]:
            rows.append({**{k:table[k] for k in ("source","scope","component","metric")},**dict(zip(table["columns"],cells,strict=True))})
    return {**{k:v for k,v in evidence.items() if k not in ("tables","dictionary")},
            "observations":sorted(rows,key=lambda r:int(r["id"][1:]))}


def describe(report):
    findings=report.get("findings",[])
    lines=[f"{c['pattern']} ({c['scope']}). Support: {', '.join(c['supporting'])}. Counterevidence: {', '.join(c['contrary']) or 'none cited'}."
           + (f" Procedure: {c['knowledge']}" if c.get("knowledge") else "")
           for c in findings]
    if report.get("abstain"):
        lines.append("The available observations do not distinguish a mechanism.")
    check=report.get("priority")
    if check:
        lines.append(TESTS[check])
    if report.get("citation"):
        lines.append("Procedure: "+report["citation"])
    return "\n".join(lines) or "No supported conclusion."


def outcome_summary(manifest,rows,outputs):
    summary={}
    for arm in METHODS:
        cases=[v for (g,a),v in outputs.items() if a==arm]
        attempted=[rows[s["slot"]] for s in manifest["slots"] if s["arm"]==arm and rows[s["slot"]]["status"]!="pending"]
        receipts=[r for r in attempted if r["status"]=="received"]
        assessed=[v for v in cases if v["semantic_valid"] is not None]
        latencies=sorted(r["latency_ms"] for r in receipts if r["latency_ms"] is not None)
        costs=[Decimal(r["cost"]) for r in receipts if r["cost"] is not None]
        def rate(n,d):
            return {"n":n,"d":d,"rate":n/d if d else None}
        valid=sum(v["semantic_valid"] is True for v in assessed)
        nonempty=sum(v["semantic_valid"] is True and bool(v.get("selection")) for v in assessed)
        summary[arm]=dict(allocated=len(cases),reserved_slots=len(attempted),confirmed_responses=len(receipts),
            unavailable_raw=sum(not v["raw"] for v in cases),
            raw_schema_pass=rate(sum(v.get("raw_schema_valid") is True for v in cases),sum(v.get("raw_schema_valid") is not None for v in cases)),
            semantic_pass=rate(valid,len(assessed)),
            effective_selection=rate(nonempty,len(assessed)), effective_per_allocated=rate(nonempty,len(cases)) if assessed else None,
            fallback=rate(sum(v["fallback"] is True for v in assessed),len(assessed)),
            unknown_receipts=sum(r["status"] in ("uncertain","reserved") for r in attempted),
            input_tokens_known=sum(r["input_tokens"] for r in receipts if r["input_tokens"] is not None) if any(r["input_tokens"] is not None for r in receipts) else None,
            output_tokens_known=sum(r["output_tokens"] for r in receipts if r["output_tokens"] is not None) if any(r["output_tokens"] is not None for r in receipts) else None,
            known_cost_usd=str(sum(costs)) if costs else None,cost_unknown_slots=len(attempted)-len(costs),
            p50_ms=latencies[ceil(len(latencies)*.5)-1] if latencies else None,
            p95_ms=latencies[ceil(len(latencies)*.95)-1] if latencies else None)
    return summary


def write_csv(path,columns,rows):
    with path.open("x",encoding="utf-8-sig",newline="") as fp:
        out=csv.DictWriter(fp,fieldnames=columns)
        out.writeheader()
        out.writerows(rows)


def records(dest,manifest,rows):
    local=json.loads(blob(dest/"local-inputs.json"))
    by_pair={(s["group"],s["arm"]):rows[s["slot"]] for s in manifest["slots"]}
    outputs={}
    for group,ctx in local.items():
        bundle=expand(ctx["evidence"])
        for arm in METHODS:
            if arm in ctx["controls"]:
                report=ctx["controls"][arm]
                text=describe(report)
                outputs[group,arm]=dict(raw=text,semantic="Local rule output.",published=text,state="local",
                                         fallback=False,semantic_valid=None)
                continue
            rec=by_pair[group,arm]
            if rec["status"]!="received":
                outputs[group,arm]=dict.fromkeys(STAGES,None)|{"state":rec["status"],"semantic_valid":None,"fallback":None}
                continue
            raw=rec["raw"] or ""
            raw_valid=schema_valid(raw,schema(alternatives(bundle) if arm.startswith("constrained") else None)) if raw else None
            if rec["reason"]:
                decision,shown={"valid":False,"errors":{rec["reason"]:1}},ctx["controls"]["deterministic"]
            elif not raw_valid:
                decision,shown={"valid":False,"errors":{"wire_schema":1}},ctx["controls"]["deterministic"]
            else:
                cards=ctx["cards"] if arm in ("rag","constrained_rag") else {}
                decision,shown=verify(raw,bundle,{"cards":cards})
            outputs[group,arm]=dict(raw=raw or None,semantic=json.dumps(decision,sort_keys=True),
                published=describe(shown),state="received",semantic_valid=decision["valid"],
                raw_schema_valid=raw_valid,selection=shown["priority"] if decision["valid"] else None,fallback=not decision["valid"])
    return local,outputs


def kit(dest,manifest,rows,output,seal):
    """Stages and paired alternatives use independent aliases per reader; the key stays with the operator."""
    if output.resolve().parent!=dest.parent.resolve():
        raise ValueError("Use a new private sibling of the preview")
    output.mkdir(mode=0o700,exist_ok=False)
    local,outputs=records(dest,manifest,rows)
    grader=output/"operator"
    grader.mkdir()
    (grader/"answers.json").write_bytes(blob(dest/"grader"/"answers.json"))
    keys={}
    for reader in ("reader-1","reader-2"):
        rng=random.Random(secrets.randbits(128))
        folder=output/reader
        folder.mkdir()
        (folder/"evidence").mkdir()
        groups=list(local)
        rng.shuffle(groups)
        aliases={g:f"X{i:03}" for i,g in enumerate(groups,1)}
        for group,alias in aliases.items():
            (folder/"evidence"/(alias+".json")).write_bytes(wire({"observations":local[group]["evidence"],"review_library":local[group]["cards"]}))
        tasks=[(g,a,stage,v[stage]) for (g,a),v in outputs.items() for stage in STAGES if v[stage] is not None]
        rng.shuffle(tasks)
        packets=[]
        key={}
        for i,(g,a,stage,text) in enumerate(tasks,1):
            alias=f"R{i:04}"
            key[alias]=[g,a,stage]
            packets.append(dict(id=alias,evidence=aliases[g],output=text))
        (folder/"reports.json").write_bytes(wire(packets))
        write_csv(folder/"ratings.csv",("id",*GRADE_FIELDS),[{"id":p["id"]} for p in packets])
        pairs=[]
        for (g,a),v in outputs.items():
            if a in ("knowledge_rule","deterministic") or v["published"] is None:
                continue
            for control in ("deterministic","knowledge_rule"):
                for stage in ("raw","published"):
                    if not v[stage]:
                        continue
                    pair=[(a,v[stage]),(control,outputs[g,control]["published"])]
                    rng.shuffle(pair)
                    pairs.append((g,stage,pair))
        rng.shuffle(pairs)
        comparisons=[]
        for i,(g,stage,pair) in enumerate(pairs,1):
            alias=f"P{i:04}"
            key[alias]=[g,stage,pair[0][0],pair[1][0]]
            comparisons.append(dict(id=alias,evidence=aliases[g],left=pair[0][1],right=pair[1][1]))
        (folder/"comparisons.json").write_bytes(wire(comparisons))
        write_csv(folder/"preferences.csv",("id","choice","why","actionable_delta"),[{"id":p["id"]} for p in comparisons])
        (folder/"instructions.md").write_text(Path(__file__).with_name("rubric.md").read_text(encoding="utf-8"),encoding="utf-8")
        keys[reader]=key
    (grader/"key.json").write_bytes(wire(keys))
    (grader/"outcomes.json").write_bytes(wire([{"group":g,"arm":a,**{k:v[k] for k in ("state","semantic_valid","fallback")}}
                                                for (g,a),v in outputs.items()]))
    (grader/"system-metrics.json").write_bytes(wire(outcome_summary(manifest,rows,outputs)))
    # Fixed manifests cover the unedited packets, key and private answer sheet, not returned rating forms.
    files={p.relative_to(output).as_posix():sha256(p.read_bytes()).hexdigest() for p in output.rglob("*")
           if p.is_file() and p.suffix!=".csv"}
    (grader/"seal.json").write_bytes(wire(dict(study=seal,files=files)))
    return dict(episode_groups=len(local),reader_packets=len(tasks),blind_comparisons=len(pairs),
                eligible_responses=sum(v["state"]=="received" for v in outputs.values()),human_ratings=0)


def agreement(pairs):
    if not pairs:
        return {"paired":0,"agreement":None,"kappa":None}
    n=len(pairs)
    actual=sum(a==b for a,b in pairs)/n
    left,right=Counter(a for a,_ in pairs),Counter(b for _,b in pairs)
    chance=sum(left[k]*right[k] for k in left)/(n*n)
    return dict(paired=n,agreement=actual,kappa=(actual-chance)/(1-chance) if chance<1 else None)


def read_ratings(root):
    key=json.loads(blob(root/"operator/key.json"))
    ratings={}
    preferences={}
    for reader,mapping in key.items():
        for name in ("ratings","preferences"):
            seen=set()
            with (root/reader/(name+".csv")).open(encoding="utf-8-sig",newline="") as f:
                for r in csv.DictReader(f):
                    alias=r["id"]
                    if alias in seen or alias not in mapping or alias.startswith("P")!=(name=="preferences"):
                        raise ValueError("Unexpected or duplicate reader row")
                    seen.add(alias)
                    k=tuple(mapping[alias])
                    if name=="preferences":
                        if r["choice"]:
                            if r["choice"] not in PAIR_GRADES or not r["why"].strip():
                                raise ValueError("Incomplete comparative review")
                            g,stage,left,right=k
                            choice={"left":left,"right":right}.get(r["choice"],r["choice"])
                            preferences.setdefault((g,stage,*sorted((left,right))),{})[reader]=dict(choice=choice,why=r["why"],delta=r["actionable_delta"])
                    elif any(r.get(v) for v in GRADE_FIELDS):
                        counts=grounded_counts({v:int(r[v]) for v in COUNTS})
                        if any(r[q] not in ("yes","no") for q in ("insufficient","abstained")) or r["novelty"] not in ("useful","none","harmful","ungradable"):
                            raise ValueError("Incomplete diagnostic rating")
                        if r["appropriate_abstention"] not in (("yes","no") if r["abstained"]=="yes" else ("na",)):
                            raise ValueError("Invalid abstention denominator")
                        ratings.setdefault(k,{})[reader]={**counts,**{q:r[q] for q in GRADE_FIELDS if q not in COUNTS}}
            if seen!={a for a in mapping if a.startswith("P")== (name=="preferences")}:
                raise ValueError("Reader form lost rows")
    return ratings,preferences


def summarize(root):
    seal=json.loads(blob(root/"operator/seal.json"))
    for name,sha in seal["files"].items():
        path=(root/name).resolve()
        if not path.is_relative_to(root.resolve()) or digest_file(path)!=sha:
            raise ValueError("Blinded materials changed")
    ratings,prefs=read_ratings(root)
    paired=[(v["reader-1"],v["reader-2"]) for v in ratings.values() if len(v)==2]
    metrics={}
    for (group,arm,stage),reviewers in ratings.items():
        for reader,r in reviewers.items():
            acc=metrics.setdefault("/".join((reader,arm,stage)),Counter())
            acc.update({k:r[k] for k in COUNTS})
            acc["graded"]+=1
            acc["abstentions"]+=r["abstained"]=="yes"
            acc["appropriate"]+=r["appropriate_abstention"]=="yes"
            acc["insufficient"]+=r["insufficient"]=="yes"
            acc["justified_insufficient"]+=r["appropriate_abstention"]=="yes" and r["insufficient"]=="yes"
    def rate(n,d):
        return dict(n=n,d=d,rate=n/d if d else None)
    graded={k:{**{metric:rate(v[n],v[d]) for metric,(n,d) in RATES.items()},
               "graded":v["graded"],"appropriate_abstention":rate(v["appropriate"],v["abstentions"]),
               "abstention_on_insufficient":rate(v["justified_insufficient"],v["insufficient"])} for k,v in metrics.items()}
    both={k:v for k,v in prefs.items() if len(v)==2}
    def preference(v):
        if v in ("tie","ungradable"):
            return v
        return "control" if v in ("deterministic","knowledge_rule") else "model"

    casebook={"improved":[],"unchanged":[],"degraded":[],"ungradable":[],"disagreement":[]}
    for (g,stage,arm1,arm2),votes in both.items():
        values=[preference(v["choice"]) for v in votes.values()]
        category={"model":"improved","control":"degraded","tie":"unchanged","ungradable":"ungradable"}[values[0]] if len(set(values))==1 else "disagreement"
        casebook[category].append(dict(group=g,stage=stage,pair=[arm1,arm2],votes=votes))
    differences=[list(k) for k,v in ratings.items() if len(v)==2 and any(v["reader-1"][q]!=v["reader-2"][q] for q in GRADE_FIELDS if q!="note")]
    return dict(graded=graded,individually_graded=sum(len(v) for v in ratings.values()),
                novelty_agreement=agreement([(a["novelty"],b["novelty"]) for a,b in paired]),
                preference_agreement=agreement([(preference(v["reader-1"]["choice"]),preference(v["reader-2"]["choice"])) for v in both.values()]),
                disagreements=differences,before_after=casebook,comparisons=[dict(pair=k,ratings=v) for k,v in prefs.items()],
                status="awaiting_readers" if not ratings and not prefs else "individual_ratings")


def digest_file(path):
    return sha256(blob(path)).hexdigest()
