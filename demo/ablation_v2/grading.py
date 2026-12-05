"""Evidence-role checks for research. Free prose has no automatic truth label."""

import json
import re

from demo.ablation.readers import describe, expand
from demo.ablation.requests import schema_valid, verify, wire
from demo.faultlab.assessment import OPTIONS, RULES
from demo.faultlab.evaluate import CHECKS, SCOPES, reference
from demo.ablation_v2.protocol import as_v1, event_key
from reporting.provider import strict_object


def qualifies(pattern, refs, bundle):
    """One complete witness relation, plus only temporally meaningful corroborating rows."""
    end = bundle["window_s"]
    phase = [r for r in refs if 0 <= r["t"] < end]

    def component(row, name, metric):
        return row["component"] == name and row["metric"] == metric

    def healthy(r):
        return (
            component(r, "observer-to-target", "http") and r["status"] == 200 and r["ms"] < RULES["slow_ms"]
        )

    def hot(r, role):
        return component(r, role, "cpu") and r["cores"] >= RULES["hot_cores"]

    if pattern in ("http_503", "timeout", "slow_http"):

        def matches(r):
            if pattern == "timeout":
                return component(r, "observer-to-target", "http") and r["error"] == "timeout"
            permitted = r["metric"] in ("application", "http")
            if pattern == "http_503":
                return permitted and r["status"] == 503
            return permitted and r["status"] == 200 and r.get("ms", 0) >= RULES["slow_ms"]

        # Onset and recovery samples can describe transition context but cannot establish the incident alone.
        primary = any(component(r, "observer-to-target", "http") and matches(r) for r in phase)

        # Follow the same channel across the boundary up to its first recovery.
        # A healthy witness that never saw the fault cannot support a recovery claim.
        previous = {}
        transition_ids = set()
        gap_limit = 2 * bundle["cadence_s"]
        for r in bundle["observations"]:
            if r["metric"] not in ("application", "http"):
                continue
            channel = (r["component"], r["metric"])
            if 0 <= r["t"] < end:
                previous[channel] = r
            elif end <= r["t"] <= end + gap_limit and channel in previous:
                prior = previous.pop(channel)
                if not matches(prior) or r["t"] - prior["t"] > gap_limit:
                    continue
                if matches(r):
                    transition_ids.add(r["id"])
                    previous[channel] = r
                elif r["status"] == 200 and (
                    pattern != "slow_http" or r.get("ms", float("inf")) < RULES["slow_ms"]
                ):
                    transition_ids.add(r["id"])
        return primary and all((0 <= r["t"] < end and matches(r)) or r["id"] in transition_ids for r in refs)
    if pattern in ("target_pressure", "observer_pressure"):
        role = pattern.split("_")[0]
        return len(phase) >= 2 and len(phase) == len(refs) and all(hot(r, role) for r in phase)
    if pattern == "healthy_under_load":
        return (
            len(phase) == len(refs)
            and any(healthy(r) for r in phase)
            and all(healthy(r) or hot(r, "target") or hot(r, "observer") for r in phase)
        )
    if pattern == "isolated_path":
        failures = [r for r in phase if component(r, "observer-to-target", "http") and r["status"] is None]
        controls = [r for r in phase if component(r, "witness-to-target", "http") and r["status"] == 200]
        return (
            bool(failures and controls)
            and len(failures) + len(controls) == len(refs)
            and all(any(abs(r["t"] - c["t"]) <= 2 for c in controls) for r in failures)
            and all(any(abs(r["t"] - c["t"]) <= 2 for r in failures) for c in controls)
        )
    if pattern == "cycle_interruption":
        alive = [r for r in phase if component(r, "observer", "alive")]
        writer = [
            r for r in phase if component(r, "independent-db-writer", "visible") and r["visible"] is not None
        ]
        resumes = [r for r in refs if r["t"] >= end and component(r, "observer", "cycle")]
        return bool(
            writer
            and resumes
            and len(alive) >= 2
            and min(r["t"] for r in alive) <= RULES["guard_seconds"] + 3
            and max(r["t"] for r in alive) >= end - 3.4
            and len(writer) + len(alive) + len(resumes) == len(refs)
        )
    if pattern == "persistence_delay":
        completions = [r for r in refs if -0.5 <= r["t"] < end and component(r, "observer-to-target", "http")]
        commits = [
            r
            for r in refs
            if r["t"] >= end
            and component(r, "observer", "commit")
            and r["delay_ms"] >= RULES["delayed_commit_ms"]
        ]
        visibility = [
            r for r in refs if component(r, "independent-db-writer", "visible") and r["visible"] is not None
        ]
        for h in completions:
            for c in commits:
                prior = [r for r in visibility if h["t"] < r["t"] < end and r["visible"] < c["check"]]
                after = [r for r in visibility if r["t"] >= c["t"] and r["visible"] >= c["check"]]
                if h["cycle"] == c["cycle"] and prior and after and len(refs) == 2 + len(prior) + len(after):
                    return True
    return False


def assess_claims(raw, ctx, cards):
    bundle = expand(ctx["evidence"])
    expected = reference(bundle)
    known = {r["pattern"]: r for r in expected["claims"]}
    index = {r["id"]: r for r in bundle["observations"]}
    errors, manual = [], []

    def issue(category, path):
        errors.append({"category": category, "path": path})

    def resolve(ids, path):
        values = []
        for position, i in enumerate(ids):
            if not re.fullmatch(r"E[1-9][0-9]*", i):
                issue("field_type_or_role", f"{path}[{position}]")
            elif i not in index:
                issue("unknown_evidence", f"{path}[{position}]")
            else:
                values.append(index[i])
        return list({r["id"]: r for r in values}.values())

    for j, obs in enumerate(raw["observations"]):
        path = f"observations[{j}].evidence"
        resolve(obs["evidence"], path)
        if not obs["evidence"]:
            issue("insufficient_reference", path)
    if raw["abstain"] and raw["investigations"]:
        issue("field_conflict", "abstain")
    if not raw["abstain"] and not raw["investigations"]:
        issue("field_conflict", "investigations")
    for j, c in enumerate(raw["investigations"]):
        path = f"investigations[{j}]."
        pattern = c["pattern_id"]
        support = resolve(c["supporting_ids"], path + "supporting_ids")
        contrary = resolve(c["counterevidence_ids"], path + "counterevidence_ids")
        if set(c["supporting_ids"]) & set(c["counterevidence_ids"]):
            issue("evidence_role_conflict", path + "counterevidence_ids")
        if c["certainty"] in ("confirmed_cause", "root_cause", "proven_cause"):
            issue("unsupported_causality", path + "certainty")
        elif c["certainty"] not in ("observed_pattern", "hypothesis"):
            issue("vocabulary", path + "certainty")
        if c["scope"] not in ("path", "observer", "target"):
            issue("vocabulary", path + "scope")
        if c["check_id"] not in CHECKS.values() and c["check_id"] != "other":
            issue(
                "field_type_or_role" if c["action_text"] in CHECKS.values() else "vocabulary",
                path + "check_id",
            )
        if len(c["knowledge"]) > 1 or any(k not in cards for k in c["knowledge"]):
            issue("knowledge_reference", path + "knowledge")
        if pattern not in SCOPES:
            if pattern != "other":
                issue("vocabulary", path + "pattern_id")
            manual.append(path + "novel_explanation")
            continue  # No reference scope, fact, check or support can be inferred from an unknown code.
        if c["scope"] in ("path", "observer", "target") and c["scope"] != SCOPES[pattern]:
            issue("wrong_attribution", path + "scope")
        if c["knowledge"] and any(k != OPTIONS.get(pattern) for k in c["knowledge"]):
            issue("knowledge_applicability", path + "knowledge")
        if c["check_id"] != CHECKS[pattern]:
            manual.append(path + "alternative_check")
        if c["certainty"] != "observed_pattern":
            manual.append(path + "hypothesis")
            continue
        if pattern not in known:
            # An unknown/missing channel cannot contradict an observation. For direct HTTP claims
            # distinguish positive contrary measurements from a rule that merely had no finding.
            obs = [
                r
                for r in bundle["observations"]
                if RULES["guard_seconds"] < r["t"] < bundle["window_s"] - 0.4
                and r["component"] == "observer-to-target"
                and r["metric"] == "http"
            ]
            contradicts = (
                pattern in ("http_503", "timeout", "slow_http")
                and obs
                and all(r["status"] == 200 and r["ms"] < RULES["slow_ms"] for r in obs)
            )
            issue(
                "contradicted_observed_pattern" if contradicts else "insufficient_reference",
                path + "pattern_id",
            )
            continue
        if pattern in ("observer_pressure", "target_pressure") and any(
            r["metric"] == "cpu" and r["scope"] != SCOPES[pattern] for r in support
        ):
            issue("wrong_evidence_source", path + "supporting_ids")
        elif not qualifies(pattern, support, bundle):
            issue("insufficient_reference", path + "supporting_ids")

        def counter_role(r):
            return (
                pattern in ("observer_pressure", "target_pressure")
                and 0 <= r["t"] < bundle["window_s"]
                and r["component"] == "observer-to-target"
                and r["metric"] == "http"
                and r["status"] == 200
                and r["ms"] < RULES["slow_ms"]
            )

        if known[pattern]["contrary"] and not any(counter_role(r) for r in contrary):
            issue("missing_counterevidence", path + "counterevidence_ids")
        if any(not counter_role(r) for r in contrary):
            manual.append(path + "alternative_counterevidence")
    return dict(errors=errors, manual_review=manual + ["prose_facts_causality_and_utility"])


def evaluate(receipt, body, ctx):
    """Keep model output, research classification and the conservative publication projection separate."""
    fallback = describe(ctx["controls"]["deterministic"])
    verdict = dict(
        schema_valid=None,
        contract=None,
        published=fallback,
        fallback=True,
        errors=[],
        manual_review=[],
        raw=receipt.get("visible_text"),
        partial=receipt.get("partial"),
    )
    if not receipt.get("complete"):
        verdict["contract"] = "unscorable"
        return verdict
    text = receipt["visible_text"]
    request = json.loads(body)
    fmt = request["text"]["format"]["schema"]
    verdict["schema_valid"] = schema_valid(text, fmt)

    # Localize enum violations separately from malformed JSON or missing/wrongly typed fields.
    def without_enum(node):
        if isinstance(node, dict):
            return {k: without_enum(v) for k, v in node.items() if k != "enum"}
        return node

    if not verdict["schema_valid"] and not schema_valid(text, without_enum(fmt)):
        verdict.update(contract="rejected", errors=[{"category": "schema_or_field", "path": "output"}])
        return verdict
    raw = json.loads(text, object_pairs_hook=strict_object)
    payload = json.loads(request["input"])
    if raw["evidence_key"] != event_key(ctx["evidence"]) or raw["evidence_key"] != payload["evidence_key"]:
        verdict.update(contract="rejected", errors=[{"category": "event_mismatch", "path": "evidence_key"}])
        return verdict
    cards = payload.get("knowledge", {})
    result = assess_claims(raw, ctx, cards)
    if "compatible_plans" in payload:
        triples = {(p["pattern"], p["scope"], p["check"]) for p in payload["compatible_plans"]}
        for j, c in enumerate(raw["investigations"]):
            if (c["pattern_id"], c["scope"], c["check_id"]) not in triples and not any(
                e["path"].startswith(f"investigations[{j}].") for e in result["errors"]
            ):
                result["errors"].append({"category": "constraint_relation", "path": f"investigations[{j}]"})
    verdict.update(result)
    verdict["contract"] = (
        "rejected"
        if result["errors"]
        else "needs_review"
        if len(result["manual_review"]) > 1
        else "structured_relations_pass"
    )
    if verdict["contract"] == "structured_relations_pass":
        strict, report = verify(wire(as_v1(raw)).decode(), expand(ctx["evidence"]), {"cards": cards})
        if strict["valid"]:
            verdict.update(fallback=False, published=describe(report))
    return verdict
