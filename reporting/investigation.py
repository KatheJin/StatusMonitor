"""A conditional investigation plan. Measurements, evidence roles and certainty stay local."""
import json

from reporting import grounded
from reporting.provider import OutputRejection, Reply

PROMPT = "grounded-plan-v4"
OUTPUT_CONTRACT = "diagnostic-plan-v4"

# Tests compare independent observations. They never assert a test has run.
TESTS = {
    "target_failure": ("origin_proxy", "control_path"),
    "external_path": ("control_path", "origin_proxy"),
    "network_contention": ("link_queue", "request_timing", "control_path"),
    "host_contention": ("process_pressure", "request_timing"),
    "sampling_interruption": ("power_cycle", "worker_writes"),
    "insufficient": ("control_path", "origin_proxy"),
}

def probes(relation):
    if relation["candidate"] == "insufficient" and relation["event"] == "slow_success":
        return ("request_timing", "process_pressure", "link_queue")
    return TESTS[relation["candidate"]]


INSTRUCTION = (
    "Design a falsifiable investigation for an operator. All facts, evidence roles, caveats and "
    "candidate explanations are rendered locally, even if you abstain. Do not repeat them. "
    "highlights are optional fact IDs for display. For up to three distinct relevant hypotheses, "
    "compose a first discriminating comparison and a DIFFERENT follow-up comparison to use only "
    "if the first is inconclusive. Use the allowed tests listed in input. When compare_with is available, "
    "you can construct a differential: pick a competing hypothesis for the same event, a first test "
    "specific to the primary hypothesis and a follow-up specific to the competitor. Otherwise choose none. "
    "Use [] when no investigation would add value. None of these tests has been performed. "
    "origin_proxy compares proxy and origin logs; control_path compares same-route control and target; "
    "link_queue compares queue/drop counters with baseline; process_pressure compares per-process "
    "resource demand with a healthy interval; request_timing compares server time with end-to-end time; "
    "power_cycle compares the sampling gap with power events; worker_writes compares worker activity "
    "with database persistence."
)


def rivals(data, relation):
    # The first supporting alias identifies the observed event, even if two
    # different checks happened at the same timestamp.
    own = set(probes(relation))
    return [r["id"] for r in data["relations"] if r["candidate"] != relation["candidate"]
            and r["supporting"][:1] == relation["supporting"][:1] and relation["supporting"]
            and own.difference(probes(r)) and set(probes(r)).difference(own)]


def wire_input(data):
    return dict(evidence=data, allowed_tests={r["id"]: probes(r) for r in data["relations"]},
                same_event_rivals={r["id"]: rivals(data, r) for r in data["relations"]})


def enum(codes):
    return {"type": "string", "enum": list(codes)}


def schema(data):
    properties = {"highlights": {"type": "array", "maxItems": 6, "items": enum(data["facts"])}}
    relations = data["relations"]
    if relations:
        tests = sorted({test for r in relations for test in probes(r)})
        fields = {"relation": enum(r["id"] for r in relations), "first": enum(tests), "if_inconclusive": enum(tests)}
        alternatives = sorted({k for r in relations for k in rivals(data, r)})
        if alternatives:
            fields["compare_with"] = enum(["none", *alternatives])
        properties["investigations"] = {"type": "array", "maxItems": min(3, len(relations)),
                                        "items": grounded.object_schema(fields)}
    return grounded.object_schema(properties)


def checked_plan(data, answer):
    contract = schema(data)
    if type(answer) is not dict or set(answer) != set(contract["properties"]):
        grounded.check_shape(answer, contract)
    lead = answer["highlights"]
    if type(lead) is not list or len(lead) > 6:
        raise OutputRejection("schema_highlights", "output.highlights")
    canonical = []
    repairs = set()
    for item in lead:
        if type(item) is not str:
            raise OutputRejection("schema_type", "output.highlights")
        alias = grounded.alias(item, "output.highlights")
        if alias not in data["facts"]:
            raise OutputRejection("unknown_evidence", "output.highlights")
        if alias != item:
            repairs.add("display_wrapper_or_space")
        if alias in canonical:
            repairs.add("duplicate_display_reference")
        else:
            canonical.append(alias)
    cleaned = {**answer, "highlights": canonical}
    grounded.check_shape(cleaned, contract)
    rows = cleaned.get("investigations", [])
    relations = {r["id"]: r for r in data["relations"]}
    if len(rows) > min(3, len(relations)):
        raise OutputRejection("plan_limit", "output.investigations")
    seen = set()
    for i, row in enumerate(rows):
        path = f"output.investigations[{i}]"
        relation = row["relation"]
        if relation in seen:
            raise OutputRejection("duplicate_investigation", path + ".relation")
        seen.add(relation)
        allowed = set(probes(relations[relation]))
        followup = allowed
        other = row.get("compare_with", "none")
        if other != "none":
            if other not in rivals(data, relations[relation]):
                raise OutputRejection("unrelated_contrast", path + ".compare_with")
            competing = set(probes(relations[other]))
            allowed, followup = allowed - competing, competing - allowed
        for field, options in (("first", allowed), ("if_inconclusive", followup)):
            if row[field] not in options:
                raise OutputRejection("test_relation_mismatch", path + "." + field)
        if row["first"] == row["if_inconclusive"]:
            raise OutputRejection("uninformative_followup", path + ".if_inconclusive")
    return cleaned, sorted(repairs)


def validate(p, answer):
    data = p.data
    plan, repairs = checked_plan(data, answer)
    # Assemble the complete evidence graph locally. Reuse the existing independent
    # coverage and polarity checks, including checks on facts absent from the lead.
    lead = list(dict.fromkeys([data["period_check_reference"], *plan["highlights"]]))[:6]
    canonical = dict(summary=lead, confirmed=list(data["facts"]), candidates=[
        {**{k: r[k] for k in ("id", "candidate", "supporting", "contradictory", "certainty")},
         "layout": "evidence_first"} for r in data["relations"]],
        missing=data["missing"], alternatives=data["alternatives"],
        recommended_checks=data["checks"], limitation=data["limitation"])
    diagnosis = grounded.validate(p, canonical)
    diagnosis["plan"] = dict(version=OUTPUT_CONTRACT, highlights=plan["highlights"],
                             investigations=plan.get("investigations", []),
                             missing=data["missing"], alternatives=data["alternatives"])
    return diagnosis, repairs


class DiagnosticMock:
    async def complete(self, request, config):
        data = json.loads(request)
        answer = {"highlights": [data["period_check_reference"]]}
        if data["relations"]:
            rows = []
            has_comparison = any(rivals(data, r) for r in data["relations"])
            for r in data["relations"][:3]:
                first, second = probes(r)[:2]
                row = dict(relation=r["id"], first=first, if_inconclusive=second)
                if has_comparison:
                    options = rivals(data, r)
                    row["compare_with"] = options[0] if options else "none"
                    if options:
                        other = next(x for x in data["relations"] if x["id"] == options[0])
                        row["first"] = next(t for t in probes(r) if t not in probes(other))
                        row["if_inconclusive"] = next(t for t in probes(other) if t not in probes(r))
                rows.append(row)
            answer["investigations"] = rows
        return Reply(grounded.encoded(answer), 0, 0, 0.0)
