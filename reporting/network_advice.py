"""Offline, item-level advice for a completed network assessment. No transport or secrets."""
from dataclasses import dataclass
import math
import re

from reporting.grounded import check_shape, encoded, object_schema, string_array
from reporting.knowledge import LOAD_ERRORS
from reporting.network_assessment import VERSION as ASSESSMENT_VERSION, within
from reporting.network_checks import CHECKS
from reporting.openai_provider import approval
from reporting.provider import Config, OutputRejection, ProviderFailure, Reply, assist
from reporting.retrieval import Index, LIBRARY, Query

VERSION = "network-advice-v1"
PROMPT = "network-check-plan-v1"
MODEL = "gpt-5.4-mini-2026-03-17"
MAX_BYTES = 16384
MAX_TOKENS = 1024
DESTINATIONS = {"openai": "api.openai.com/v1/responses",
                "openai-compatible": "operator-configured", "ollama": "operator-local"}
EXAMPLES = {"openai": MODEL, "openai-compatible": "local-instruct", "ollama": "qwen3:4b"}
BASE = {"dns_issue": "resolver_scope", "tcp_issue": "connect_scope", "tls_issue": "handshake_stage",
        "http_issue": "responder_scope", "latency_rise": "response_phases", "timeout_issue": "deadline_stage",
        "host_pressure": "pressure_scope", "path_unverified": "route_binding", "proxy_issue": "proxy_stage",
        "gateway_unreachable": "gateway_control", "echo_incomplete": "gateway_control", "interface_signal": "link_scope"}
# Use paragraph-specific procedures only when that paragraph actually matched.
ADDITIONS = {"K-TRANSPORT@1#phases": "phase_trace", "K-HTTP@1#gateway": "upstream_wait",
             "K-HOST@1#cpu": "process_cpu", "K-HOST@1#memory": "paging_trend", "K-HOST@1#disk": "disk_operations"}
QUERIES = {
    "dns_issue": Query("path", ("dns_error",), ("dns",)),
    "tcp_issue": Query("path", ("tcp_error",), ("tcp",)),
    "tls_issue": Query("path", ("tls_error",), ("tls",)),
    "timeout_issue": Query("path", ("timeout",)),
    "latency_rise": Query("path", ("matched_history",)),
    "path_unverified": Query("path", ("route_gate",)),
    "proxy_issue": Query("path", ("proxy_stage",)),
    "gateway_unreachable": Query("network", ("gateway_echo",)),
    "echo_incomplete": Query("network", ("gateway_echo",)),
}
METRICS = {"transfer", "dns", "tcp", "tls", "destination_route", "elapsed_ms", "cpu", "available_memory", "read_latency",
           "write_latency", "interface", "echo_replies"}
CODES = set("http_ok http_redirect http_status_error name_not_found dns_failure resolver_failure resolver_timeout "
            "tcp_failure tls_failure request_timeout protocol_error tunnel_mismatch route_unconfirmed vpn_not_ready "
            "source_mismatch source_bind_failed scope_mismatch peer_unverified proxy_connect_failed proxy_rejected "
            "proxy_negotiation_failed link_down packet_counter_increased busy_interface".split())
QUALITIES = set("observed ok skipped missing stale unavailable unknown resolved tunnel_matched route_observed "
                "resolver_failure name_not_found resolver_timeout dns_failure".split())
SOURCES = {"system","http","socks5h","os","proxy","windows_route","icmp","windows","ooni_probe","ooni_helper"}
UNITS = {"ms","ms/op","HTTP","outcome","replies","%","B"}
MISSING = {"gateway_evidence","host_evidence","partial_host","adapter_path_unlinked","baseline_insufficient",
           "public_unmeasured","incomplete_run","path_evidence"}
INSTRUCTION = ("Propose up to three useful read-only diagnostic checks, or abstain. For each finding, choose a "
               "permitted test and two competing conditional observations in their specified order. Cite its field "
               "evidence and counterevidence. If the first check is inconclusive you may add a distinct test for "
               "the same finding, otherwise leave if_inconclusive empty. Copy its test citation or an empty string. "
               "A knowledge reference can guide the check, never prove the incident. "
               "Use possible certainty only. Preserve gaps. No root cause or actions. Return the JSON object.")
STRING = {"type": "string"}
ITEM = object_schema({**{k: STRING for k in ("finding","test","if_seen","alternative","certainty","knowledge","if_inconclusive")},
                      "supporting": string_array(), "contrary": string_array()})
CANDIDATES = {"resolver_or_name","path_or_listener","tls_peer_or_trust","http_responder","changed_latency",
              "local_contention","proxy_path","gateway_or_icmp","local_interface","unknown"}


def answer_schema(bundle):
    """Per-request vocabulary. The independent validator checks relations between these fields."""
    def choice(values):
        return dict(type="string",enum=sorted(set(values)) or [""])
    signals={s for v in bundle["procedures"].values() for s in v["signals"]}
    refs=dict(type="array",items=choice(bundle["facts"]))
    item=object_schema(dict(finding=choice(bundle["findings"]),test=choice(bundle["procedures"]),
                            if_seen=choice(signals),alternative=choice(signals),certainty=choice(["possible"]),
                            knowledge=choice(["",*bundle["knowledge"]]),if_inconclusive=choice(["",*bundle["procedures"]]),
                            supporting=refs,contrary=refs))
    return object_schema({"items":dict(type="array",maxItems=3,items=item)})


@dataclass(frozen=True)
class Profile:
    provider: str = "openai"
    model: str = MODEL
    # Reference kind only. Resolution belongs to a future operator-only invoker.
    secret_source: str = "none"

    def __post_init__(self):
        if (self.provider not in DESTINATIONS or self.secret_source not in {"none","operator_secret_store"}
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.:-]{0,63}", self.model)):
            raise ValueError("Invalid preview profile")


def query_for(rule, observation):
    metric, value = observation["metric"], observation["value"]
    if rule == "http_issue" and type(value) is int and 500 <= value < 600:
        return Query("http", ("http_5xx",), ("gateway_status",) if value in (502,504) else ())
    if rule == "host_pressure":
        signal = {"cpu":"cpu_pressure","available_memory":"memory_pressure",
                  "read_latency":"disk_wait","write_latency":"disk_wait"}.get(metric)
        return Query("host",(signal,)) if signal else None
    if rule == "interface_signal" and value == "packet_counter_increased":
        return Query("network", ("link_pressure",))
    return QUERIES.get(rule)


def project_fact(row, scope):
    metric, value = row["metric"], row["value"]
    unit = row["unit"] if row["unit"] in UNITS else "unknown"
    if metric == "destination_route":
        value, unit = None, "withheld"
    elif type(value) in (int,float):
        if not math.isfinite(value) or not 0 <= value <= 2**53:
            value = None
        elif metric == "transfer" and (type(value) is not int or not 100 <= value <= 599):
            value = None
    elif not isinstance(value,str) or value not in CODES:
        value = None
    return dict(scope=scope,source=row["source"] if row["source"] in SOURCES else "unknown",
                metric=metric,unit=unit,value=value,quality=row["quality"] if row["quality"] in QUALITIES else "unknown")


def prepare(assessment, *, rag=True, today=None, root=LIBRARY):
    if assessment["version"] != ASSESSMENT_VERSION:
        raise ValueError("Unsupported assessment")
    facts, references, scopes, relations, cards = {}, {}, {}, {}, {}
    unresolved = []
    try:
        indexes = [Index.load(root,today=today), Index.load(root/"network",today=today)] if rag else []
    except LOAD_ERRORS:
        indexes = []
    def lookup(query):
        if not query:
            return []
        hits = []
        for index in indexes:
            for cite in index.search(query,2):
                s = index.sections[cite]
                cards[cite] = dict(digest=s.digest,guidance=s.guidance,requires=s.requirements,
                                   limitations=s.limitations,sources=s.sources,comparison=s.comparison)
                hits.append(cite)
        return hits
    def alias(ref):
        if ref not in references:
            row = assessment["evidence"][ref]
            if row["metric"] not in METRICS:
                raise ValueError("Unsupported evidence metric")
            a = f"E{len(references)+1}"
            references[ref] = a
            scope = scopes.setdefault(row["scope"], f"S{len(scopes)+1}")
            facts[a] = project_fact(row,scope)
        return references[ref]
    for finding in assessment["findings"]:
        rule = finding["rule"]
        if rule == "evidence_conflict":
            unresolved.append(dict(rule=rule,supporting=[alias(k) for k in finding["supporting"]],
                                   contrary=[alias(k) for k in finding["contrary"]]))
        if rule not in BASE or not finding["supporting"]:
            continue
        row = assessment["evidence"][finding["supporting"][0]]
        support = [alias(key) for key in finding["supporting"]]
        contrary = [alias(key) for key in finding["contrary"]]
        if rule == "host_pressure":
            # A responding path limits an outage explanation, not the measured host pressure.
            for key, sample in assessment["evidence"].items():
                if (sample["metric"]=="transfer" and sample["quality"]=="observed" and type(sample["value"]) is int
                        and 200 <= sample["value"] < 400 and
                        (within(row["utc"],sample["utc"],90) or within(sample["utc"],row["utc"],90))):
                    contrary.append(alias(key))
        hits = lookup(query_for(rule,row))
        proposals = {BASE[rule]: ""}
        for cite in hits:
            if cite in ADDITIONS:
                proposals[ADDITIONS[cite]] = cite
        candidate = finding["hypothesis"]
        relation = dict(rule=rule,candidate=candidate if candidate in CANDIDATES else "unknown",
                        supporting=support,contrary=contrary,tests=proposals,knowledge=hits)
        if rule == "latency_rise":
            baseline = next((b for b in assessment["baselines"] if
                             b["anchor"]+"#elapsed_ms" == finding["supporting"][0] and b["state"]=="latency_rise"), None)
            if baseline:
                numbers = [baseline[k] for k in ("median_ms","limit_ms","n")]
                if (any(type(n) not in (int,float) or not math.isfinite(n) or not 0<=n<=2**53 for n in numbers)
                        or type(baseline["n"]) is not int):
                    raise ValueError("Invalid reference summary")
                relation["reference_ms"] = dict(zip(("median_ms","limit_ms","n"),numbers))
        relations[f"H{len(relations)+1}"] = relation
    limitations = sorted(set(assessment["missing"]) & MISSING)
    context_cards = []
    if "baseline_insufficient" in limitations:
        context_cards.extend(lookup(Query("path",("matched_history",))))
    if any(v in {"selected","history","lab"} for v in assessment.get("independent_reference",{}).values()):
        context_cards.extend(lookup(Query("path",("independent_reference",))))
    public = assessment["origin"] == "public_measurement"
    # A public measurement can report multiple attempts at independent stages and observers.
    for key, sample in assessment["evidence"].items():
        if sample["metric"]=="transfer" or public:
            alias(key)
    mode = assessment["profile"].partition("/")[0]
    wire = dict(version=VERSION, observation="archived_public_measurement" if public else "bounded_local_run", facts=facts, findings=relations,
                unresolved=unresolved,mode=mode if mode in {"lab","gateway","internet-once","vpn-once","path-once"} else "unknown",
                missing=limitations, certainty="unknown", evidence_origin=assessment["origin"] if
                assessment["origin"] in {"synthetic_fixture","local_observation","gateway_and_loopback",
                                          "local_fixture","configuration","public_measurement"} else "unknown",
                procedures={k:dict(signals=list(CHECKS[k].signals),comparison=CHECKS[k].en)
                            for r in relations.values() for k in r["tests"]},
                knowledge={c:dict(digest=v["digest"],**v["comparison"]) for c,v in cards.items()
                           if any(c in r["knowledge"] for r in relations.values())})
    return dict(bundle=wire,local_refs={v:k for k,v in references.items()},cards=cards,context_cards=context_cards,
                retrieval="disabled" if not rag else "unavailable" if not indexes else "matched" if cards else "no_match")


def preview(prepared, profile, identity):
    bundle = prepared["bundle"]
    prompt = encoded(bundle).decode()
    schema = answer_schema(bundle)
    if profile.provider == "openai":
        body = dict(model=profile.model,store=False,reasoning={"effort":"low"},max_output_tokens=MAX_TOKENS,
                    instructions=INSTRUCTION,input=prompt,text={"format":{"type":"json_schema","name":"network_checks",
                    "strict":True,"schema":schema}})
    else:
        messages = [dict(role="system",content=INSTRUCTION),dict(role="user",content=prompt)]
        if profile.provider == "ollama":
            body = dict(model=profile.model,messages=messages,stream=False,format=schema,options={"num_predict":MAX_TOKENS})
        else:
            body = dict(model=profile.model,messages=messages,max_completion_tokens=MAX_TOKENS,
                        response_format={"type":"json_schema","json_schema":{"name":"network_checks","strict":True,"schema":schema}})
    data = encoded(body)
    available = len(data)<=MAX_BYTES
    return dict(provider=profile.provider,model=profile.model,destination=DESTINATIONS[profile.provider],
                secret_access="disabled",prompt_version=PROMPT,contract=VERSION,body=body if available else None,bytes=len(data),
                status="available" if available else "input_limit",
                digest=approval(data,[PROMPT,identity,profile.provider,DESTINATIONS[profile.provider]],1) if available else None,
                potential_calls=int(bool(bundle["findings"]) and available),authorized_calls=0,max_output_tokens=MAX_TOKENS,
                timeout_seconds=25,retries=0)


def validate_items(bundle, answer):
    if type(answer) is not dict or set(answer)!={"items"} or type(answer["items"]) is not list or len(answer["items"])>3:
        raise OutputRejection("invalid_envelope","output")
    accepted, rejected, seen, comparisons = [], [], set(), set()
    for i, item in enumerate(answer["items"]):
        try:
            check_shape(item, ITEM)
            relation = bundle["findings"].get(item["finding"])
            if not relation or item["test"] not in relation["tests"]:
                raise OutputRejection("inapplicable_check","item.test")
            if item["certainty"]!="possible":
                raise OutputRejection("unsupported_cause","item.certainty")
            test = item["test"]
            if [item["if_seen"],item["alternative"]] != list(CHECKS[test].signals):
                raise OutputRejection("non_discriminating","item.alternative")
            if item["knowledge"] != relation["tests"][test]:
                raise OutputRejection("knowledge_mismatch","item.knowledge")
            follow = item["if_inconclusive"]
            if follow and (follow not in relation["tests"] or follow == test):
                raise OutputRejection("unrelated_followup","item.if_inconclusive")
            cited = item["supporting"]
            if (relation["supporting"][0] not in cited or len(cited)!=len(set(cited))
                    or not set(cited)<=set(relation["supporting"])):
                raise OutputRejection("evidence_role_mismatch","item.supporting")
            if sorted(item["contrary"])!=sorted(relation["contrary"]):
                raise OutputRejection("evidence_role_mismatch","item.contrary")
            key = (item["finding"],test)
            pair = (item["finding"],frozenset((test,follow)))
            if key in seen or pair in comparisons:
                raise OutputRejection("duplicate","item.test")
            seen.add(key)
            comparisons.add(pair)
            accepted.append({**item,"supporting":relation["supporting"],"description":CHECKS[test].text(),
                             "followup":CHECKS[follow].text() if follow else None,
                             "followup_knowledge":relation["tests"].get(follow)})
        except OutputRejection as exc:
            rejected.append(dict(position=i+1,reason=exc.code,field=exc.detail["path"]))
    return dict(accepted=accepted,rejected=rejected)


class OfflineModel:
    def __init__(self, bundle, scenario="standard"):
        self.bundle = bundle
        self.scenario = scenario

    async def complete(self, payload, config):
        if self.scenario == "unavailable":
            raise ProviderFailure("model_unavailable")
        items = []
        for h, r in list(self.bundle["findings"].items())[:3]:
            test = next(reversed(r["tests"]))
            positive,other = CHECKS[test].signals
            items.append(dict(finding=h,test=test,if_seen=positive,alternative=other,certainty="possible",
                              knowledge=r["tests"][test],supporting=r["supporting"],contrary=r["contrary"],
                              if_inconclusive=next((other for other in r["tests"] if other != test),"")))
        if self.scenario == "mixed" and items:
            items = [*items[:2], {**items[0],"contrary":items[0]["supporting"]}]
        return Reply(encoded({"items":items}),None,None,0.0,config.model)


async def simulate(prepared, request, *, provider=None, scenario="standard"):
    bundle = prepared["bundle"]
    if not bundle["findings"] or not request["potential_calls"]:
        return dict(status="abstained",accepted=[],rejected=[],attempts=0,external_requests=0)
    result = await assist({},provider or OfflineModel(bundle, scenario),Config(request["model"],25,0),
                          make_request=lambda _:encoded(request["body"]),apply_answer=lambda out,a:out.update(validate_items(bundle,a)),
                          status="simulated",version=PROMPT,input_limit=MAX_BYTES,output_limit=8192,retry_timeout=False)
    meta = result["provider"]
    accepted, rejected = result.get("accepted",[]),result.get("rejected",[])
    if meta["status"]=="simulated" and meta.get("returned_model")!=request["model"]:
        accepted=[]
        rejected=[dict(position=None,reason="model_mismatch",field="receipt.model")]
    status = ("rejected" if "validation_failure" in meta else "unavailable" if meta["status"]!="simulated" else "partial" if accepted and rejected else
              "validated" if accepted else "rejected" if rejected else "abstained")
    return dict(status=status,accepted=accepted,rejected=rejected,receipt=meta,attempts=meta["attempts"],external_requests=0)
