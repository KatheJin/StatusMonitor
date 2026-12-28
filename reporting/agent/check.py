"""Only locally derived observations and fixed explanations may be displayed."""
from reporting.evidence_query import facts, verify
from .types import Claim, Report, Signal


def supported(claim, observations):
    if type(claim) is not Claim or type(claim.call_id) is not str:
        return False
    item = next((o for o in observations if o.call_id == claim.call_id), None)
    if item is None or item.name == "knowledge":
        return False
    if item.evidence:
        return verify(item.evidence, claim.fact)
    return (type(claim.fact) is Signal and claim.fact == item.signal
            and type(claim.fact.start) is type(claim.fact.end) is int
            and all(type(v) is str for v in (claim.fact.ref, claim.fact.role, claim.fact.status,
                                             claim.fact.unit, claim.fact.alias)))


def history(item):
    if not item.evidence:
        return "insufficient", (), (item.signal.status,)
    data = item.evidence.data
    if "minute_only" in data.limits or "different_observers" in data.limits:
        return "insufficient", (), ("same_observer_paired_slots",)
    rows = {c.role: c for c in data.counts}
    g = rows.get("gateway")
    if not g or not g.planned:
        return "insufficient", (), ("monitored_gateway_time",)
    if g.valid < 2:
        return "insufficient", (), ("more_valid_gateway_samples",)
    if data.pair and data.pair.rounds >= 2:
        if data.pair.unknown_gateway:
            return "insufficient", (), ("matched_gateway_samples",)
        if data.pair.replies == data.pair.rounds:
            return "matched_gateway_replies", ("shared_path_or_echo_policy",), ("application_evidence",)
        return "incomplete_gateway_replies", ("local_or_shared_path",), ("application_evidence",)
    if g.timeout + g.unreachable and any(c.reply for c in data.counts if c.role != "gateway"):
        return "reference_replies_despite_gateway_silence", ("echo_policy",), ("paired_path_evidence",)
    if g.maximum_ms is not None and g.maximum_ms >= 200 and g.jitter_ms and g.jitter_ms >= 100:
        return "variable_reply_latency", ("queueing_or_observer_delay",), ("observer_load",)
    return "window_only", (), ("application_evidence",)


def render(observations):
    checked, limits = [], []
    status = {}
    selected = None
    for item in observations:
        limits.extend(item.limits)
        status[item.name] = item.signal.status
        if item.name == "history" and selected is None:
            selected = item
        if item.evidence:
            checked.extend(Claim(item.call_id, f) for f in facts(item.evidence))
        elif item.name != "knowledge":
            checked.append(Claim(item.call_id, item.signal))

    finding, candidates, missing = "insufficient", (), ("selected_evidence",)
    if selected:
        finding, candidates, missing = history(selected)
        if sum(o.name == "history" for o in observations) > 1:
            finding, candidates, missing = "insufficient", (), ("separate_windows",)
        limits += ["icmp_is_not_application_loss", "matched_slots_are_not_the_window"]
    elif status.get("gateway") == "reply":
        if status.get("dns") == "timeout":
            finding, candidates, missing = "dns_timeout", ("resolver_or_path",), ("resolution",)
        elif status.get("dns") == "resolved":
            if status.get("http") == "503":
                finding, candidates, missing = "http_503", ("service", "proxy"), ("response_origin",)
            elif status.get("http") == "200":
                finding, missing = "not_reproduced_in_window", ("original_failure",)
            else:
                missing = ("http_response",)
        else:
            missing = ("resolution",)
    step = "review_timeline" if "knowledge" in status else "compare_selected_evidence"
    return Report(tuple(checked), finding, candidates, tuple(dict.fromkeys(limits)), missing, step)
