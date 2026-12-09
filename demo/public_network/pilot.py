"""Sealed OONI research allocation, pre-model controls and offline release review."""
from decimal import Decimal
import json

from demo.ablation_v2 import receipts
from reporting import network_advice as advice
from reporting.grounded import check_shape, encoded
from reporting.provider import OutputRejection, strict_object
from . import benchmark
from .acquire import digest

PROTOCOL = "d66c71b66e50c8eef787778dc316f0340453bf17c1a743ef05746c04f94a9a8a"
NOTICE = "ad14a31abbb5d614af59863f00f44a1d64da3b48d5231b9b8344b75e81e45676"
SLOTS = ("M07/C", "M07/D", "M11/C", "M11/D")
BUDGET = Decimal("0.04")
ORDER = ("tcp_issue", "tls_issue", "timeout_issue")


def ranked(bundle):
    """Primary check for each observed stage, then unique supplementary checks."""
    findings = sorted(bundle["findings"].values(), key=lambda h: ORDER.index(h["rule"]))
    primary = [advice.BASE[h["rule"]] for h in findings]
    additional = [test for h in findings for test in sorted(h["tests"])]
    return list(dict.fromkeys(primary + additional))


def plan():
    corpus, protocol = benchmark.frozen()
    notice = (benchmark.DATA / "NOTICE.md").read_text(encoding="utf-8")
    if (digest(encoded(protocol)) != PROTOCOL or digest(notice.encode()) != NOTICE
            or corpus["license"] != "CC-BY-NC-SA-4.0" or tuple(protocol["slots"]) != SLOTS
            or receipts.URL != "https://" + protocol["destination"]
            or receipts.MODEL != protocol["model"] or receipts.TIMEOUT != protocol["timeout_seconds"]):
        raise ValueError("OONI release, license or transport mismatch")
    controls, bodies = {}, {}
    for key in SLOTS:
        case_id, arm = key.split("/")
        case = next(c for c in corpus["cases"] if c["id"] == case_id)
        prepared = benchmark.prepare(case, arm == "D")
        preview = advice.preview(prepared, advice.Profile(), case_id)
        body = encoded(preview["body"])
        spec = protocol["slots"][key]
        if (digest(body) != spec["body_sha256"] or len(body) != spec["bytes"]
                or preview["authorized_calls"] != 0 or preview["potential_calls"] != 1):
            raise ValueError("Request differs from frozen OONI slot")
        bodies[key] = body
        controls.setdefault(case_id, {})["A" if arm == "C" else "B"] = ranked(prepared["bundle"])
    if sum(Decimal(s["estimated_cap_usd"]) for s in protocol["slots"].values()) > BUDGET:
        raise ValueError("Insufficient cumulative pilot budget")
    contract = dict(mode="openai", version="ooni-live-pilot-01", protocol_sha256=PROTOCOL,
                    destination=receipts.URL, model=receipts.MODEL, reasoning="low", max_output_tokens=1024,
                    max_requests=4, max_usd=str(BUDGET), timeout_seconds=25, retries=0,
                    license="CC-BY-NC-SA-4.0", notice_sha256=NOTICE, purpose="noncommercial research",
                    slots=protocol["slots"], order=list(SLOTS), ranking="stage-first-unique-v1",
                    controls=controls)
    return dict(contract=contract, approval_sha256=digest(encoded(contract)), bodies=bodies)


def review(body, receipt, controls, arm, issue=None):
    """Keep observed facts fixed. Evaluate model items independently; raw text remains private."""
    bundle = json.loads(json.loads(body)["input"])
    result = dict(root_cause="unknown", controls=controls, deterministic_findings=bundle["findings"],
                  facts=bundle["facts"], limitations=bundle["limitations"], schema_valid=None,
                  published=dict(local_checks=controls[{"C":"A", "D":"B"}[arm]], model_steps=[]),
                  accepted=[], rejected=[], disposition="fallback", reason=issue)
    if issue:
        return result
    if not receipt["complete"]:
        result["reason"] = ("incomplete" if receipt["partial"] else
                            "refusal" if any(s["type"] == "refusal" for s in receipt["segments"]) else "unusable_output")
        return result
    try:
        answer = json.loads(receipt["visible_text"], object_pairs_hook=strict_object)
    except (ValueError, RecursionError):
        result.update(schema_valid=False, reason="invalid_json")
        return result
    try:
        check_shape(answer, advice.answer_schema(bundle))
        result["schema_valid"] = True
    except OutputRejection as exc:
        result.update(schema_valid=False, schema_error=exc.detail)
    try:
        result.update(advice.validate_items(bundle, answer))
    except OutputRejection as exc:
        result["rejected"] = [exc.detail]
    items = result["accepted"]
    tests = [s["test"] for s in items]
    steps = [step for s in items for step in (s["test"], s["if_inconclusive"]) if step]
    result["published"]["model_steps"] = [
        {k:s[k] for k in ("finding","test","if_inconclusive","supporting","contrary","knowledge","certainty")}
        for s in items]
    result.update(disposition=("partial" if result["rejected"] else "validated") if items else
                  "fallback" if result["rejected"] else "abstained",
                  reason="item_validation" if result["rejected"] else None,
                  comparison=dict(primary_order=tests, repeated_primary=len(tests)-len(set(tests)),
                      repeated_mentions_including_conditional=len(steps)-len(set(steps)),
                      conditional_pairs=[[s["test"], s["if_inconclusive"]] for s in items if s["if_inconclusive"]],
                      first_matches_B=(tests[0] == controls["B"][0]) if tests else None,
                      checks_beyond_B=sorted(set(steps)-set(controls["B"])),
                      demonstrated_decision_value=None))
    return result
