"""Offline paired network advice study. This entry point has no model transport."""
import argparse
import asyncio
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from hashlib import sha256
import json
from pathlib import Path

from reporting import network_advice as advice
from reporting.grounded import check_shape, encoded
from reporting.network_assessment import assess
from reporting.provider import OutputRejection, strict_object

ROOT = Path(__file__).parent
DAY = date(2026,12,9)
PILOT = ("overlap","listener")
ARMS = ("A","B","C","D")
INPUT_RATE, OUTPUT_RATE = Decimal(".75"), Decimal("4.50")
CASES = ROOT/"cases.json"


def records(case):
    # No label, oracle, or case identity enters the observation.
    obs = case["observations"]
    def record(i, target_ms):
        started = datetime(2026,12,9,0,0,tzinfo=timezone.utc)+timedelta(minutes=2*i)
        ended = (started+timedelta(seconds=1)).isoformat()
        raw = {}
        run = dict(version="active-network-v1",id=f"{i+1:032x}",vantage="synthetic",
                   profile="lab",state="completed",started=started.isoformat(),evidence=raw)
        endpoint = {}
        for role, elapsed in (("target",target_ms),("control",97)):
            kind = obs[role] if i==10 else "http_ok"
            status = 200 if kind=="http_ok" else int(kind[-3:]) if kind.startswith("http_") else None
            outcome = "http_status_error" if status and status>=400 else kind
            quality = "missing" if kind=="missing" else "skipped" if kind in ("tunnel_mismatch","dns_failure","name_not_found") else "observed"
            sample = dict(target=role,zone="loopback",method="HEAD",outcome=outcome,status=status,quality=quality,
                          timings={"elapsed_ms":elapsed} if status else {},ended=ended,observed_utc=ended)
            if kind in ("name_not_found","dns_failure"):
                sample["dns"] = dict(outcome="resolved" if obs.get("conflict") else kind,elapsed_ms=3,observed_utc=ended)
            endpoint[role] = sample
        if obs.get("paths"):
            run["profile"]="path-once/system+http"
            for role,path in (("target","http"),("control","system")):
                raw[path] = dict(samples=[dict(endpoint[role],path=path,target="same-target")])
        else:
            raw.update(endpoint)
        if "cpu" in obs:
            raw["resources"] = dict(observed_utc=ended,readings={"cpu":dict(value=obs["cpu"],unit="%",quality="ok",event_at=ended)})
        return run
    return record(10,obs.get("elapsed",95)), [record(i,n) for i,n in enumerate(obs.get("history",[]))]


def inputs(case, arm):
    run, history = records(case)
    assessment = assess(run,history)
    prepared = advice.prepare(assessment,rag=arm in ("B","D"),today=DAY)
    request = advice.preview(prepared,advice.Profile(),case["id"])
    return assessment,prepared,request


def budget(request):
    # UTF-8 byte fallback plus an explicit framing allowance; admission assumptions, not measured tokens.
    n = request["bytes"]+512
    return (INPUT_RATE*n+OUTPUT_RATE*request["max_output_tokens"])/1_000_000


def review_answer(case, arm, raw):
    """Evaluate a raw draft separately from its release. Unknown prose is never scored as correct."""
    a,p,request=inputs(case,arm)
    local=inputs(case,"B")[1]["bundle"]["procedures"]
    try:
        check_shape(raw,advice.answer_schema(p["bundle"]))
        schema_valid=True
    except OutputRejection:
        schema_valid=False
    try:
        decision=advice.validate_items(p["bundle"],raw)
    except OutputRejection as e:
        decision=dict(accepted=[],rejected=[dict(position=None,reason=e.code,field=e.detail["path"])])
    items=raw.get("items") if type(raw) is dict else None
    reasons=[r["reason"] for r in decision["rejected"]]
    rows=decision["accepted"]
    return dict(case=case["id"],arm=arm,body_sha256=sha256(encoded(request["body"])).hexdigest(),
                raw_schema_valid=schema_valid,raw_items=len(items) if isinstance(items,list) else None,
                rejected=decision["rejected"],accepted=rows,
                unsupported_attributions=sum(r=="unsupported_cause" for r in reasons),
                evidence_role_errors=sum(r=="evidence_role_mismatch" for r in reasons),
                non_discriminating=sum(r in ("non_discriminating","unrelated_followup") for r in reasons),
                disposition="partial" if rows and reasons else "validated" if rows else "rejected" if reasons else "abstained",
                final_deterministic_summary=a["summary"],final_root_cause=a["root_cause"],
                additional_procedures=sorted({r["test"] for r in rows}-set(local)),
                conditional_sequences=[(r["finding"],r["test"],r["if_inconclusive"]) for r in rows if r["if_inconclusive"]],
                prose_quality=None,practical_utility=None)


def manifest(dataset):
    slots = {}
    for case in dataset["cases"]:
        for arm in ("C","D"):
            _,_,r = inputs(case,arm)
            slots[case["id"]+"/"+arm]=dict(body_sha256=sha256(encoded(r["body"])).hexdigest(),
                bytes=r["bytes"],calls=r["potential_calls"],estimated_cap_usd=str(budget(r)*r["potential_calls"]))
    return dict(version="network-advice-study-v1",dataset_sha256=sha256(encoded(dataset)).hexdigest(),
                review_day=DAY.isoformat(),slots=slots)


def frozen():
    data = json.loads(CASES.read_bytes())
    m = manifest(data)
    if m != json.loads((ROOT/"protocol.json").read_bytes()):
        raise ValueError("Frozen materials differ; review a new protocol before comparison.")
    return data["cases"],m


class Captured:
    def __init__(self, provider):
        self.provider=provider
        self.raw=None

    async def complete(self, request, config):
        response=await self.provider.complete(request,config)
        self.raw=json.loads(response.content)
        return response


async def evaluate(case,arm):
    a,p,request = inputs(case,arm)
    rules = [f["rule"] for f in a["findings"]]
    oracle = case["oracle"]
    catalog = p["bundle"]["findings"]
    available = sorted({test for h in catalog.values() for test in h["tests"]})
    row = dict(case=case["id"],split=case["split"],arm=arm,origin="synthetic",observed_rules=rules,
               matches_rule_oracle=set(rules)==set(oracle["facts"]),deterministic_report=a["summary"],
               root_cause=a["root_cause"],missing=a["missing"],references=p["local_refs"],
               eligible_knowledge=sorted({k for h in catalog.values() for k in h["knowledge"]}),
               available_tests=available,expected_knowledge=oracle["knowledge"],raw=None,validation="not_applicable",
               published_checks=[],external_requests=0,estimated_cost_usd=0,input_tokens=None,output_tokens=None,
               model_latency_ms=None)
    if arm=="A":
        row["published_checks"]=[f["next_check"] for f in a["findings"]]
    elif arm=="B":
        row["published_checks"]=available
    else:
        provider=Captured(advice.OfflineModel(p["bundle"]))
        result=await advice.simulate(p,request,provider=provider)
        accepted=result["accepted"]
        row.update(raw=provider.raw,review=review_answer(case,arm,provider.raw) if provider.raw is not None else None,
                   validation=result["status"],accepted=accepted,rejected=result["rejected"],
                   published_checks=[s["test"] for s in accepted],attempts=result["attempts"],
                   preserves_roles=all(s["supporting"]==catalog[s["finding"]]["supporting"] and
                                       s["contrary"]==catalog[s["finding"]]["contrary"] for s in accepted),
                   mock_elapsed_ms=result.get("receipt",{}).get("attempt_latency_ms",[]))
    return row


async def analysis(cases):
    rows = [await evaluate(case,arm) for case in cases for arm in ARMS]
    for i in range(0,len(rows),4):
        a,b,c,d = rows[i:i+4]
        for row in (c,d):
            row["added_check_beyond_local_library"]=sorted(set(row["published_checks"])-set(b["available_tests"]))
            row["fact_errors_from_fixture"]=int(not row["matches_rule_oracle"])
            row["unverified_free_text_published"]=False
    return rows


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command",choices=["evaluate","preview","review"])
    parser.add_argument("--case")
    parser.add_argument("--arm",choices=("C","D"))
    parser.add_argument("--details",action="store_true")
    parser.add_argument("--response",type=Path,help="Offline review only: bounded JSON with case_id, arm, body_sha256 and answer")
    args=parser.parse_args()
    cases,m=frozen()
    if args.command=="review":
        if not args.response or not args.case or not args.arm:
            parser.error("Review needs --response, --case and --arm.")
        slot=m["slots"].get(args.case+"/"+args.arm)
        if not slot or not slot["calls"]:
            parser.error("Unknown or abstained slot")
        with args.response.open("rb") as source:
            data=source.read(16385)
        if len(data)>16384:
            parser.error("Receipt projection too large")
        response=json.loads(data,object_pairs_hook=strict_object)
        if (not isinstance(response,dict) or set(response)!={"case_id","arm","body_sha256","answer"} or
                (response["case_id"],response["arm"],response["body_sha256"])!=(args.case,args.arm,slot["body_sha256"])):
            parser.error("Response does not match the frozen slot")
        result=review_answer(next(c for c in cases if c["id"]==args.case),args.arm,response["answer"])
    elif args.command=="evaluate":
        rows=asyncio.run(analysis([c for c in cases if not args.case or c["id"]==args.case]))
        if not rows:
            parser.error("Unknown case")
        result=rows if args.details else [{k:r.get(k) for k in ("case","split","arm","matches_rule_oracle",
                            "eligible_knowledge","published_checks","validation","added_check_beyond_local_library")} for r in rows]
    else:
        selected = [c for c in cases if c["id"] in PILOT and (not args.case or c["id"]==args.case)]
        if not selected:
            parser.error("Preview pilot allows only overlap and listener.")
        slots = {}
        total=Decimal(0)
        for c in selected:
            for arm in ((args.arm,) if args.arm else ("C","D")):
                _,_,r=inputs(c,arm)
                slot=c["id"]+"/"+arm
                slots[slot]=dict(m["slots"][slot],model=r["model"],max_output_tokens=r["max_output_tokens"],
                                 estimated_input_token_cap=r["bytes"]+512)
                if args.details:
                    slots[slot]["body"]=r["body"]
                total+=budget(r)*r["potential_calls"]
        result=dict(protocol=m["version"],slots=slots,estimated_cap_usd=str(total),authorized_calls=0,
                    potential_calls=sum(s["calls"] for s in slots.values()))
    print(json.dumps(result,ensure_ascii=True,indent=2))


if __name__=="__main__":
    main()
