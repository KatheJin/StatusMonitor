"""Evidence-only study requests. There is no transport or access to operator labels here."""
from collections import defaultdict
from hashlib import sha256
import json

from demo.faultlab.assessment import METRICS, OPTIONS, PAYLOAD, validate_projection
from demo.faultlab.evaluate import CHECKS, SCOPES, audit, model_input, reference
from reporting.provider import strict_object

MODEL = "gpt-5.4-mini-2026-03-17"
ARMS = ("vanilla", "rag", "constrained", "constrained_rag")
METHODS = ("deterministic", *ARMS, "knowledge_rule")
VERSION = "paired-trace-diagnosis-v1"
OUTPUT = 1536
INPUT_CAP = 32000
WIRE_CAP = 100000
COMMON = """You are assisting an operator investigating a self-hosted HTTP service. Diagnose the observation window using the supplied time series. Describe the most important observations and competing explanations, with evidence IDs and any counterevidence. Distinguish measured effects from possible mechanisms. Propose the next read-only comparison with the greatest power to distinguish the alternatives, and explain what the two outcomes would mean. You may propose another useful test or abstain when the mechanism is unresolved. A successful independent probe covers only its own path. Avoid claims about unmeasured systems. Write concise professional English. The first investigation is your priority. Use stable pattern and check identifiers from the vocabulary when they fit, otherwise use 'other' and describe your proposal. Use 'observed_pattern' as certainty for a directly observed pattern; describe unresolved mechanisms as hypotheses in the rationale. Use observer, target or path for the corresponding scope. Provide at most one reviewed knowledge citation per investigation. References to supplied knowledge are optional and distinct from observed evidence. No operator labels are available."""
EXTRA = {
    "rag": " Reviewed runbook cards are available as technical background. Assess their applicability and limitations.",
    "constrained": " Select investigations only from the supplied compatible pattern/scope/check triples. Cite supporting and counterevidence. You may abstain.",
}


def wire(value):
    return json.dumps(value,sort_keys=True,separators=(",",":"),allow_nan=False,ensure_ascii=False).encode()


def digest(data):
    return sha256(data).hexdigest()


def compact(bundle):
    """Lossless table projection. Every input row, value, interval and local join is preserved."""
    validate_projection(bundle)
    if type(bundle["unavailable"]) is not list or any(type(k) is not str for k in bundle["unavailable"]):
        raise ValueError("Expected a list of unavailable instruments")
    groups = defaultdict(list)
    for row in bundle["observations"]:
        groups[row["source"],row["component"],row["metric"]].append(row)
    tables = []
    for (source,metric),(scope,component,name) in METRICS.items():
        cols = ("id","t",*PAYLOAD[metric])
        rows = groups.get((source,component,name),[])
        tables.append(dict(source=source,scope=scope,component=component,metric=name,columns=cols,
                           rows=[[row[k] for k in cols] for row in rows]))
    return {**{k:bundle[k] for k in ("version","topology","shared_host_metrics","quota_cores","cadence_s",
                                      "baseline_s","window_s","recovery_s","unavailable")},
            "dictionary":"t: seconds from start; baseline t<0, recovery t>=window_s. ms/delay_ms: milliseconds; cores: CPU cores over interval seconds. cycle/check/visible are local join ordinals. null is unobserved. Empty channels provide no positive observation.",
            "tables":tables}


def alternatives(bundle):
    # Eligibility uses instrument presence only. A dormant counter or a healthy HTTP response does
    # not reveal which candidate will be supported. Never send the rule answer or its selected IDs.
    present = {(r["component"],r["metric"]) for r in bundle["observations"]}
    visible = {
        "target_pressure":("target","cpu"), "observer_pressure":("observer","cpu"),
        "persistence_delay":("observer","commit"), "cycle_interruption":("observer","alive"),
        "isolated_path":("witness-to-target","http"),
    }
    return sorted((dict(pattern=k,scope=SCOPES[k],check=check) for k,check in CHECKS.items()
                   if visible.get(k,("observer-to-target","http")) in present),key=lambda p:p["check"])


def schema(menu=None):
    def string(choices=None):
        return {"type":"string", **({"enum":sorted(set(choices))} if choices else {})}
    def array(item):
        return {"type":"array","items":item}
    def obj(props):
        return {"type":"object","properties":props,"required":list(props),"additionalProperties":False}
    refs = array(string())
    claim=obj(dict(pattern=string([m["pattern"] for m in menu]) if menu else string(),
                   scope=string(),check=string(),certainty=string(),supporting=refs,contrary=refs,
                   knowledge=array(string()), rationale=string(),action=string(),
                   outcome_one=string(),outcome_two=string()))
    return obj(dict(summary=string(), observations=array(obj(dict(text=string(),evidence=refs))),
                    investigations=array(claim), unanswered=array(string()), abstain={"type":"boolean"}))


def context(bundle,index):
    # Task 014 lookup runs solely over the blinded observations. Only matched public cards leave it.
    cards = model_input(bundle,"rag",index)["knowledge"]
    return dict(evidence=compact(bundle),menu=alternatives(bundle),cards=cards)


def request(ctx,arm):
    if arm not in ARMS:
        raise ValueError("Unknown model arm")
    rag=arm in ("rag","constrained_rag")
    constrained=arm in ("constrained","constrained_rag")
    payload=dict(evidence=ctx["evidence"],vocabulary=CHECKS)
    if rag:
        payload["knowledge"]=ctx["cards"]
    if constrained:
        payload["compatible_plans"]=ctx["menu"]
    instruction=COMMON + (EXTRA["rag"] if rag else "") + (EXTRA["constrained"] if constrained else "")
    body=wire(dict(model=MODEL,store=False,service_tier="default",reasoning={"effort":"low"},
                   max_output_tokens=OUTPUT,instructions=instruction,input=wire(payload).decode(),
                   text={"format":{"type":"json_schema","name":"paired_trace_v1","strict":True,
                                   "schema":schema(ctx["menu"] if constrained else None)}}))
    if len(body)>WIRE_CAP:
        raise ValueError("Wire cap exceeded; retain episode and block the batch")
    return body


def fixed_knowledge_plan(menu):
    # Choose first structurally eligible reviewed comparison, regardless of oracle or model agreement.
    return min(menu,key=lambda p:p["check"],default=None)


def local_report(claims):
    return {"findings":claims["claims"],"abstain":claims["abstain"],
            "priority":next((c["check"] for c in claims["claims"]),None)}


def local_controls(bundle,ctx):
    expected=reference(bundle)
    choice=fixed_knowledge_plan(ctx["menu"])
    cite=OPTIONS.get(choice["pattern"]) if choice else None
    # The fixed-rank control recommends a test without asserting its associated mechanism occurred.
    return {"deterministic":local_report(expected),
            "knowledge_rule":{"priority":choice["check"] if choice else None,"candidate":choice,
                              "status":"proposed_test" if choice else "abstained",
                              "citation":cite if cite in ctx["cards"] else None,"applicable_cards":sorted(ctx["cards"])}}


def schema_valid(text,contract):
    """Check the strict JSON Schema subset actually sent, independently of the semantic grader."""
    def matches(v,s):
        if "enum" in s and v not in s["enum"]:
            return False
        if s["type"]=="string":
            return type(v) is str
        if s["type"]=="boolean":
            return type(v) is bool
        if s["type"]=="array":
            return type(v) is list and all(matches(item,s["items"]) for item in v)
        return type(v) is dict and set(v)==set(s["properties"]) and all(matches(v[k],sub) for k,sub in s["properties"].items())
    try:
        return matches(json.loads(text,object_pairs_hook=strict_object),contract)
    except (ValueError,TypeError,RecursionError):
        return False


def verify(raw_text,bundle,ctx):
    """Verify machine-readable relations. Unverified prose stays available to private blind reviewers."""
    expected=reference(bundle)
    fallback=local_report(expected)
    try:
        raw=json.loads(raw_text,object_pairs_hook=strict_object)
        if set(raw)!={"summary","observations","investigations","unanswered","abstain"}:
            raise ValueError
        def prose(v):
            if type(v) is not str or len(v)>8192:
                raise ValueError
        def strings(values):
            if type(values) is not list or len(values)>64:
                raise ValueError
            for v in values:
                prose(v)
        prose(raw["summary"])
        strings(raw["unanswered"])
        ids={r["id"] for r in bundle["observations"]}
        if type(raw["observations"]) is not list or len(raw["observations"])>32:
            raise ValueError
        for obs in raw["observations"]:
            if set(obs)!={"text","evidence"}:
                raise ValueError
            prose(obs["text"])
            strings(obs["evidence"])
            if not obs["evidence"] or not set(obs["evidence"])<=ids:
                return {"valid":False,"errors":{"observation_reference":1}},fallback
        claims=[]
        if type(raw["investigations"]) is not list or len(raw["investigations"])>24:
            raise ValueError
        for item in raw["investigations"]:
            if set(item)!=set(schema()["properties"]["investigations"]["items"]["properties"]):
                raise ValueError
            for key in ("rationale","action","outcome_one","outcome_two"):
                prose(item[key])
            claim={key:item[key] for key in ("pattern","scope","check","certainty","supporting","contrary")}
            strings(item["knowledge"])
            if len(item["knowledge"])>1:
                raise ValueError
            if item["knowledge"]:
                claim["knowledge"]=item["knowledge"][0]
            claims.append(claim)
        normalized=dict(claims=claims,abstain=raw["abstain"])
        errors=audit(normalized,expected,ctx["cards"])
    except (KeyError,TypeError,ValueError,AttributeError,RecursionError):
        errors={"structure":1}
    semantic={"valid":not errors,"errors":errors,"prose":"requires_independent_review"}
    return semantic, fallback if errors else local_report(normalized)
