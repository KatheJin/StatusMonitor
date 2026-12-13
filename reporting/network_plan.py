"""Product-only network advice contract. Rebuild every released relation locally."""
import json
import re
from hashlib import sha256

from reporting import network_advice as advice, network_report
from reporting.grounded import encoded, object_schema
from reporting.openai_provider import RATES, URL, approval
from reporting.provider import OutputRejection, strict_object

VERSION = "network-check-selection-v1"
MODELS = (advice.MODEL, "gpt-5.4-2026-03-05")
OUTPUT = 512
TIMEOUT = 25
INSTRUCTIONS = ("Prioritize at most three useful conditional investigations, or abstain. "
                "Select listed option IDs in priority order, at most one per finding and primary test. "
                "A follow-up applies only if the first check is inconclusive. Consider counterevidence and gaps. "
                "Knowledge can guide a check. Root cause remains unknown. Do not execute anything.")


def build(run_id, assessment, model, language=None):
    if model not in MODELS or not re.fullmatch("[0-9a-f]{32}", run_id):
        raise ValueError("Unsupported product selection")
    prepared = advice.prepare(assessment)
    bundle = prepared["bundle"]
    options = {}
    for h, finding in bundle["findings"].items():
        for test in finding["tests"]:
            for follow in ["", *sorted(set(finding["tests"]) - {test})]:
                options[f"P{len(options)+1}"] = [h, test, follow]
    wire = dict(version=VERSION, observation=bundle["observation"], origin=bundle["evidence_origin"],
                mode=bundle["mode"], facts=bundle["facts"], findings=bundle["findings"],
                missing=bundle["missing"], conflicts=bundle["unresolved"], certainty="unknown",
                procedures=bundle["procedures"], knowledge=bundle["knowledge"], options=options)
    schema = object_schema({"plan":dict(type="array", maxItems=3,
                            items=dict(type="string", enum=list(options) or [""]))})
    selection = dict(run=run_id, model=model)
    version, output, instructions, available = VERSION, OUTPUT, INSTRUCTIONS, bool(options)
    if language is not None:
        selection["language"] = language
        prepared["times"] = {alias: assessment["evidence"][ref].get("utc")
                             for alias, ref in prepared["local_refs"].items()}
        version, output = network_report.VERSION, network_report.OUTPUT
        instructions = network_report.INSTRUCTIONS
        if "window" in assessment:
            window = assessment["window"]
            if (set(window) != {"samples","ok","errors","overlap","gap_count","missing","attempts","replied","jumps"}
                    or any(type(n) is not int or not 0 <= n <= 75000 for n in window.values())
                    or window["ok"] + window["errors"] > window["samples"]
                    or window["replied"] > window["attempts"] or window["attempts"] > window["samples"]
                    or max(window["overlap"], window["jumps"]) > window["samples"]):
                raise ValueError("Invalid monitoring evidence")
            bundle["window"] = wire["window"] = window
        summary = assessment["summary"]
        if summary not in {"evidence_conflict", "paths_differ", "multiple_failures", "scoped_failure",
                           "vpn_withheld", "insufficient", "signals_observed", "gateway_unknown", "gateway_all",
                           "icmp_unreachable", "gateway_some", "no_echo", "path_responded", "both_local",
                           "both_responded", "measured_success"}:
            raise ValueError("Unsupported assessment summary")
        wire.update(language=language, version=version, summary=summary)
        report = network_report.contract(prepared, language, summary, options)
        available = bool(prepared["report"]["relations"])
        schema = object_schema({"report": report})
    body = dict(model=model, store=False, service_tier="default", reasoning={"effort":"low"},
                max_output_tokens=output, instructions=instructions, input=encoded(wire).decode(),
                text={"format":dict(type="json_schema",name="network_plan",strict=True,schema=schema)})
    data = encoded(body)
    state = "abstained" if not available else "input_limit" if len(data)>advice.MAX_BYTES else "preview"
    identity = sha256(encoded(assessment)).hexdigest()
    count = int(state == "preview")
    rate, _, output_rate = RATES[model]
    preview = dict(selection=selection, version=version, provider="openai",
                   model=model, destination=URL, body=body if count else None, bytes=len(data),
                   evidence_sha256=identity, status=state, max_requests=count, retries=0,
                   max_output_tokens=output, timeout_seconds=TIMEOUT,
                   estimated_max_usd=round((rate*(len(data)+512)+output_rate*output)/1e6,8) if count else 0,
                   ticket=approval(data,[version,run_id,identity,URL,TIMEOUT,rate,output_rate],count))
    return preview, prepared, options


def publish(raw, prepared, options):
    try:
        result = json.loads(raw, object_pairs_hook=strict_object)
    except (ValueError, RecursionError):
        raise OutputRejection("invalid_json","plan") from None
    if "report" in prepared and isinstance(result, dict) and set(result) == {"report"}:
        result = network_report.compose(result["report"], prepared, options)
    required = {"plan", "report"} if "report" in prepared else {"plan"}
    if not isinstance(result,dict) or set(result)!=required or not isinstance(result["plan"],list) or len(result["plan"])>3:
        raise OutputRejection("invalid_envelope","plan")
    accepted, rejected = [], []
    hypotheses, tests = set(), set()
    for n, option in enumerate(result["plan"], 1):
        if not isinstance(option,str) or option not in options:
            rejected.append(dict(position=n, reason="unknown_option"))
            continue
        h, test, follow = options[option]
        f = prepared["bundle"]["findings"][h]
        if test not in f["tests"] or (follow and (follow not in f["tests"] or follow==test)):
            rejected.append(dict(position=n, reason="inapplicable_check"))
            continue
        selected = {test, follow} if follow else {test}
        if h in hypotheses or tests.intersection(selected):
            rejected.append(dict(position=n, reason="duplicate_check"))
            continue
        hypotheses.add(h)
        tests.update(selected)
        accepted.append(dict(finding=h, candidate=f["candidate"], certainty="possible", test=test,
                             description=advice.CHECKS[test].text(), signals=list(advice.CHECKS[test].signals),
                             supporting=f["supporting"], contrary=f["contrary"], knowledge=f["tests"][test],
                             followup=advice.CHECKS[follow].text() if follow else None,
                             followup_knowledge=f["tests"].get(follow)))
    plan = dict(accepted=accepted, rejected=rejected, root_cause="unknown",
                state=("partial" if rejected else "validated") if accepted else ("fallback" if rejected else "abstained"))
    if "report" in prepared and (result["plan"] or result["report"] is not None):
        plan["report"] = network_report.validate(result["report"], prepared, plan)
        plan["state"] = "validated"
    return plan
