"""Compile reviewed paragraph comparisons into event-scoped, falsifiable diagnostic choices."""
from dataclasses import dataclass
import json

from reporting import grounded, investigation
from reporting.knowledge import LOAD_ERRORS, citations_for
from reporting.provider import OutputRejection, Reply
from reporting.retrieval import Index
from reporting.signals import OUTCOMES

PROMPT = "grounded-retrieval-v1"
OUTPUT_CONTRACT = "knowledge-differential-v1"
INSTRUCTION = (
    "Design a differential investigation, or abstain with an empty array. E is a field observation; "
    "H is a tentative explanation; K is reviewed technical knowledge, never an observation. "
    "For an observed event, choose a testable mechanism from choices given its supporting AND opposing "
    "observations, alignment and alternative explanations. The comparison inputs are measurements to "
    "request, not results. Prioritize a discriminating signature. If a different comparison could help, "
    "choose the next mechanism for the SAME event and say whether to switch when the predicted signature "
    "is absent or the measurement is unavailable. Otherwise stop with unresolved uncertainty. "
    "At most one differential per event. Omit choices not justified by the observations. No tests have run."
)

# Only these reviewed comparison signatures can introduce a mechanism. A new
# paragraph or changed required measurements needs a corresponding code review.
COMPARISONS = {
    "K-HTTP@1#origin": (("proxy_status", "origin_status"), ("origin_emitter", "proxy_emitter")),
    "K-HTTP@1#gateway": (("gateway_wait", "origin_timing"), ("upstream_wait",)),
    "K-TRANSPORT@1#timeout": (("client_phase", "request_deadline"), ("pool_wait", "response_read_wait")),
    "K-TRANSPORT@1#phases": (("dns_timing", "tcp_timing", "tls_timing"), ("lookup_delay", "connect_delay", "handshake_delay")),
    "K-HOST@1#cpu": (("host_cpu", "process_cpu"), ("competing_cpu_demand",)),
    "K-HOST@1#disk": (("disk_latency", "operation_count", "process_io"), ("competing_io",)),
    "K-LINK@1#queue": (("interface_rate", "discard_count", "queue_depth"), ("interface_queueing",)),
    "K-POWER@1#sleep": (("power_event", "sample_boundary"), ("suspended_sampler",)),
    "K-RUNTIME@1#worker": (("worker_cycle", "commit_timing"), ("persistence_delay", "cycle_interruption")),
}

# Expected observations are prospective discriminators. They never join the E graph.
SIGNATURES = {
    "observer_lookup_failure":"lookup_fails_at_worker", "observer_connect_failure":"connect_fails_at_worker",
    "observer_tls_failure":"tls_fails_at_worker",
    "origin_emitter":"origin_error_before_proxy", "proxy_emitter":"proxy_error_with_healthy_origin",
    "upstream_wait":"gateway_delay_tracks_upstream",
    "pool_wait":"deadline_before_connection_acquired", "response_read_wait":"deadline_after_request_sent",
    "lookup_delay":"slow_lookup_before_connect", "connect_delay":"slow_connect_after_lookup",
    "handshake_delay":"slow_handshake_after_connect", "competing_cpu_demand":"other_process_cpu_above_baseline",
    "competing_io":"concurrent_process_io_and_elevated_wait", "interface_queueing":"queue_or_drops_above_baseline",
    "suspended_sampler":"power_transition_brackets_gap", "persistence_delay":"cycle_completed_before_delayed_commit",
    "cycle_interruption":"no_cycle_across_gap_with_healthy_writer",
}


@dataclass
class Context:
    choices: dict
    cards: dict
    status: str


def retrieve(data):
    grounded.verify_transfer(data)
    choices, cards = {}, {}
    try:
        index = Index.load()
        for r in data["relations"]:
            support, against = r["supporting"], r["contradictory"]
            if len(set(support + against)) != len(support) + len(against):
                raise ValueError("Ambiguous evidence roles.")
            for cite in citations_for(index, r, data["facts"]):
                section = index.sections[cite]
                if cite not in COMPARISONS:
                    continue
                inputs, mechanisms = COMPARISONS[cite]
                if tuple(section.comparison["inputs"]) != inputs:
                    raise ValueError("Incompatible paragraph.")
                cards[cite] = section
                if r["candidate"]=="target_path" and cite=="K-TRANSPORT@1#phases":
                    phase=next(OUTCOMES[data["facts"][e]["value"]] for e in support
                               if data["facts"][e]["metric"]=="target_probe_result")
                    focused={"dns_failure":"observer_lookup_failure","tcp_failure":"observer_connect_failure",
                             "tls_failure":"observer_tls_failure"}
                    if phase in focused:
                        mechanisms=(focused[phase],)
                for mechanism in mechanisms:
                    key = f"{r['id']}/{mechanism}"
                    choices[key] = dict(hypothesis=r["id"], anchor=r["supporting"][0], mechanism=mechanism,
                                        knowledge=cite, comparison=section.comparison, digest=section.digest,
                                        expected_signature=SIGNATURES[mechanism])
    except LOAD_ERRORS:
        return Context({}, {}, "unavailable")
    return Context(choices, cards, "matched" if choices else "no_match")


def verify_synthetic(data, source):
    # Enforce scope at the actual transfer boundary, even for non-CLI callers.
    from reporting.evaluation import dataset, synthetic
    if len(source) != 3 or list(source[:2]) != ["synthetic", dataset()["version"]]:
        raise ValueError("Only frozen synthetic scopes can be transferred.")
    if grounded.packet(synthetic(source[2])).data != data:
        raise ValueError("Transfer scope differs from the frozen case.")


def successors(choices, first):
    primary = choices[first]
    return [key for key, row in choices.items() if row["anchor"] == primary["anchor"]
            and row["knowledge"] != primary["knowledge"]
            and set(row["comparison"]["inputs"]) - set(primary["comparison"]["inputs"])]


def schema(context):
    # The enum binds a branch to a real, distinct comparison on the same event.
    # The model chooses the ordering and the condition independently for each event.
    plans = []
    for first in context.choices:
        plans.append(first)
        for nxt in successors(context.choices, first):
            plans.extend(f"{first}|{condition}|{nxt}" for condition in ("signature_absent", "measurement_missing"))
    if not plans:
        raise ValueError("No reviewed comparisons.")
    return grounded.object_schema({"differentials": {"type": "array", "maxItems": 3,
                                                     "items": investigation.enum(plans)}})


def validate(p, answer, context):
    grounded.check_shape(answer, schema(context))
    relations = {r["id"]: r for r in p.data["relations"]}
    seen, rows = set(), []
    def expand(key):
        option = context.choices[key]
        r = relations[option["hypothesis"]]
        return {**option, "supporting": r["supporting"], "contradictory": r["contradictory"],
                "alignment": r["alignment"], "status": "untested"}

    for i, item in enumerate(answer["differentials"]):
        primary, *branch = item.split("|")
        first = expand(primary)
        if first["anchor"] in seen:
            raise OutputRejection("duplicate_event", f"output.differentials[{i}]")
        seen.add(first["anchor"])
        row = dict(first=first, condition="stop", next=None)
        if branch:
            condition, nxt = branch
            if nxt not in successors(context.choices, primary):
                raise OutputRejection("unrelated_contrast", f"output.differentials[{i}]")
            row.update(condition=condition, next=expand(nxt))
        rows.append(row)
    base = {"highlights": [row["first"]["anchor"] for row in rows]}
    if relations:
        base["investigations"] = []
    diagnosis, repairs = investigation.validate(p, base)
    diagnosis["differential"] = dict(version=OUTPUT_CONTRACT, status="proposed" if rows else "abstained",
                                     selections=answer["differentials"], rows=rows)
    return diagnosis, repairs


class DiagnosticMock:
    async def complete(self, request, config):
        choices = retrieve(json.loads(request)).choices
        return Reply(grounded.encoded(example_answer(choices)), 0, 0, 0.0)


def example_answer(choices):
    """Offline protocol example. Never used to repair a model response."""
    seen, rows = set(), []
    for key, row in choices.items():
        if row["anchor"] in seen:
            continue
        following = successors(choices, key)
        rows.append(f"{key}|signature_absent|{following[0]}" if following else key)
        seen.add(row["anchor"])
        if len(rows) == 3:
            break
    return {"differentials": rows}
