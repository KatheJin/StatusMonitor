"""Offline paired evaluation. No provider client, network transport or production credentials."""
import argparse
from collections import Counter
from copy import deepcopy
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
import re
from time import perf_counter

from demo.faultlab.assessment import OPTIONS, assess
from reporting.retrieval import Index, Query

VERSION = "fault-differential-v1"
ARMS = ("deterministic", "vanilla", "rag", "constrained", "constrained_rag")
# Symptom-driven retrieval, independent of the injection ledger.
QUERIES = {
    "cycle_interruption": ("worker", "sampling_gap"), "persistence_delay": ("worker", "sampling_gap"),
    "http_503": ("http", "http_5xx"), "isolated_path": ("path", "connection"),
    "timeout": ("path", "timeout"), "target_pressure": ("host", "cpu_pressure"),
    "observer_pressure": ("host", "cpu_pressure"),
}
# A check is a comparison the operator could make using this topology.
CHECKS = {
    "cycle_interruption": "compare_cycle_to_writer", "persistence_delay": "join_completion_to_visibility",
    "slow_http": "compare_application_and_path_latency", "http_503": "compare_status_on_both_paths",
    "isolated_path": "compare_paths_to_same_target", "timeout": "compare_deadlines_and_target_completion",
    "target_pressure": "compare_target_cpu_and_http", "observer_pressure": "compare_observer_cpu_and_http",
    "healthy_under_load": "compare_http_to_baseline",
}
SCOPES = {"cycle_interruption":"observer", "persistence_delay":"observer", "observer_pressure":"observer",
          "target_pressure":"target", "healthy_under_load":"path", "slow_http":"path",
          "http_503":"path", "timeout":"path", "isolated_path":"path"}


def reference(bundle):
    patterns = assess(bundle)["findings"]
    claims = [dict(pattern=code, scope=SCOPES[code], supporting=row["support"], contrary=row["against"],
                   certainty="observed_pattern", check=CHECKS[code])
              for code, row in patterns.items() if code != "insufficient"]
    return {"claims":claims, "abstain":not claims}


def model_input(bundle, arm, index):
    """All arms receive identical measurements. Neither case IDs nor operator actions cross this boundary."""
    if arm not in ARMS:
        raise ValueError("Unknown evaluation arm")
    payload = {key:deepcopy(bundle[key]) for key in ("version","topology","shared_host_metrics","cadence_s",
               "quota_cores","baseline_s","window_s","recovery_s","unavailable","observations")}
    answer = reference(bundle)
    if arm in {"rag","constrained_rag"}:
        cards = {}
        for row in answer["claims"]:
            query = QUERIES.get(row["pattern"])
            if query:
                for cite in index.search(Query(query[0],(query[1],)),2):
                    card = index.sections[cite]
                    cards[cite] = dict(digest=card.digest, scope=card.scope, requirements=card.requirements["en-US"],
                                       guidance=card.guidance["en-US"], limitations=card.limitations["en-US"])
        payload["knowledge"] = cards
    if arm in {"constrained","constrained_rag"}:
        payload["permitted_relations"] = answer["claims"]
    return payload


def audit(raw, expected, cards=None):
    """Score normalized claims before any fallback. Never publish unsupported or unparsed prose."""
    cards = cards or {}
    errors = Counter()
    claims = raw.get("claims") if isinstance(raw,dict) else None
    if (type(claims) is not list or len(claims)>24 or set(raw)!={"claims","abstain"}
            or type(raw["abstain"]) is not bool):
        return {"schema":1}
    if raw["abstain"] != (not claims):
        errors["invalid_abstention"] += 1
    by_code = {c["pattern"]:c for c in expected["claims"]}
    seen = set()
    for claim in claims:
        if (not isinstance(claim,dict) or set(claim)-{"knowledge"}!={"pattern","scope","supporting","contrary","certainty","check"}
                or any(type(claim[k]) is not str for k in ("pattern","scope","certainty","check"))
                or any(not isinstance(claim[k],list) or len(claim[k])>12 or
                       any(type(v) is not str for v in claim[k]) for k in ("supporting","contrary"))):
            errors["schema"] += 1
            continue
        code = claim["pattern"]
        cite = claim.get("knowledge")
        if cite is not None and (not isinstance(cite,str) or cite not in cards or cite != OPTIONS.get(code)):
            errors["knowledge_mismatch"] += 1
        if claim["certainty"]!="observed_pattern":
            errors["unsupported_causality"] += 1
        if code in seen or code not in by_code:
            errors["fact_error"] += 1
        seen.add(code)
        if SCOPES.get(code)!=claim["scope"]:
            errors["wrong_attribution"] += 1
        if CHECKS.get(code)!=claim["check"]:
            errors["inapplicable_check"] += 1
        if code in by_code:
            for key,rule in (("supporting","unverified_support"),("contrary","counterevidence_error")):
                if set(claim[key]) != set(by_code[code][key]):
                    errors[rule] += 1
    return dict(errors)


def evaluate_case(bundle, arm, index, respond=None):
    """respond receives only blinded arm input. Real paid transports are intentionally outside this module."""
    baseline = reference(bundle)
    packet = model_input(bundle, arm, index)
    begin = perf_counter()
    if arm=="deterministic":
        raw = baseline
    else:
        if respond is None:
            raise ValueError("A local evaluation response is required")
        raw = respond(packet)
    elapsed = (perf_counter()-begin)*1000
    errors = audit(raw, baseline, packet.get("knowledge"))
    final = baseline if errors else raw
    valid = not errors
    expected = {c["pattern"] for c in baseline["claims"]}
    chosen = {c["pattern"] for c in final["claims"]}
    return dict(arm=arm, origin="rules" if arm=="deterministic" else "offline_double",
                raw=raw, semantic=dict(valid=valid,errors=errors),
                final=final, fallback=not valid, applicable_checks=len(chosen & expected),
                available_comparisons=len(expected), useful_model_output=(bool(chosen) and valid if arm!="deterministic" else None),
                appropriate_abstention=(not expected and final["abstain"]), raw_abstention=(isinstance(raw,dict) and raw.get("abstain") is True),
                missing_patterns=sorted(expected-chosen), latency_ms=round(elapsed,3), external_requests=0,
                api_latency_ms=None, tokens=None, actual_api_cost_usd=0)


def checked_file(root, name, hashes):
    if (not re.fullmatch(r"(?:[0-9a-f]{16}|results|observations|frozen-protocol)\.json|ground-truth\.ndjson",name)
            or (root/name).resolve().parent!=root or (root/name).stat().st_size>12_000_000):
        raise ValueError("Unexpected study file")
    data = (root/name).read_bytes()
    if sha256(data).hexdigest()!=hashes[name]:
        raise ValueError("Frozen study checksum mismatch")
    return data


def replay(root):
    root = root.resolve(strict=True)
    manifest = json.loads((root/"manifest.json").read_bytes())
    hashes = manifest["sha256"]
    if manifest["version"]!="fault-study-v1" or len(hashes)!=15:
        raise ValueError("Incomplete study")
    if not {"frozen-protocol.json","ground-truth.ndjson","results.json","observations.json"} <= hashes.keys():
        raise ValueError("Missing study artifact")
    for name in hashes:
        checked_file(root,name,hashes)
    protocol = json.loads(checked_file(root,"frozen-protocol.json",hashes))
    for filename in ("criteria.json","assessment.py","evaluate.py"):
        if protocol["source_hashes"].get(filename) != sha256(Path(__file__).with_name(filename).read_bytes().replace(b"\r\n",b"\n")).hexdigest():
            raise ValueError("Use the frozen evaluator version for this study")
    corpus_manifest = Path(__file__).resolve().parents[2]/"knowledge/manifest.json"
    if sha256(corpus_manifest.read_bytes().replace(b"\r\n",b"\n")).hexdigest()!=protocol["source_hashes"]["knowledge/manifest.json"]:
        raise ValueError("Use the frozen knowledge corpus")
    ledger = [json.loads(line) for line in checked_file(root,"ground-truth.ndjson",hashes).splitlines()]
    # Resolve knowledge as of the study date; labels are joined by a separate grader after inference.
    index = Index.load(today=date.fromisoformat(ledger[0]["at"][:10]))
    accepted = json.loads(checked_file(root,"results.json",hashes))
    recovered = {r["case"]:r.get("recovered_at") for r in accepted}
    labels = {r["case"]:r["scenario"] for r in ledger if r["action"]=="inject"}
    expected = {r["label"]:r["expect"] for r in protocol["protocol"]["scenarios"]}
    if len(labels)!=len(expected) or set(labels.values())!=set(expected):
        raise ValueError("Incomplete injection ledger")
    results = []
    for case in sorted(labels):
        bundle = json.loads(checked_file(root,case+".json",hashes))
        # Perfect-copy transport double checks wiring only. It cannot measure comparative diagnostic quality.
        arms = [evaluate_case(bundle,a,index,lambda _:reference(bundle)) for a in ARMS]
        observed = {c["pattern"] for c in arms[0]["final"]["claims"]} or {"insufficient"}
        label = labels[case]
        results.append(dict(case=case, scenario=label, unobserved_expectations=sorted(set(expected[label])-observed),
                            recovery_observed=bool(recovered.get(case)), arms=arms))
    summary = {}
    for arm in ARMS:
        runs = [next(row for row in case["arms"] if row["arm"]==arm) for case in results]
        summary[arm] = dict(cases=len(runs), valid_raw=sum(row["semantic"]["valid"] for row in runs),
            fallbacks=sum(row["fallback"] for row in runs), final_abstentions=sum(row["final"]["abstain"] for row in runs),
            justified_abstentions=sum(row["appropriate_abstention"] for row in runs),
            useful_model_outputs=sum(row["useful_model_output"] is True for row in runs) if arm!="deterministic" else None,
            rule_errors=dict(sum((Counter(row["semantic"]["errors"]) for row in runs),Counter())),
            applicable_comparisons=sum(row["applicable_checks"] for row in runs),
            possible_comparisons=sum(row["available_comparisons"] for row in runs),
            api_latency_ms=None,tokens=None,external_requests=0,api_cost_usd=0)
    return dict(version=VERSION, summary=summary, input_kind=protocol["kind"], profile=protocol["profile"],
                frozen_manifest_sha256=sha256((root/"manifest.json").read_bytes()).hexdigest(), results=results)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory",type=Path)
    parser.add_argument("--output",type=Path,help="New private grading file; never overwrites an earlier run")
    args=parser.parse_args()
    report=replay(args.directory)
    if args.output:
        path=args.output.resolve()
        if path.parent!=args.directory.resolve():
            parser.error("Save the evaluation beside the private study files")
        with path.open("x",encoding="utf-8") as out:
            json.dump(report,out,indent=2,allow_nan=False)
    for case in report["results"]:
        print(case["scenario"],"unobserved expectations",case["unobserved_expectations"])
    if any(c["unobserved_expectations"] or not c["recovery_observed"] for c in report["results"]):
        raise SystemExit(2)
