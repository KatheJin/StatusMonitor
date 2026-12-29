"""Independent slot arithmetic. Never imported by the runner, providers or SDK process."""
from collections import Counter
from itertools import groupby

from .cases import LANES

FAILED = ("timeout", "unreachable")


def truth(case):
    """Build once from the planted schedule, before creating SQLite or invoking a policy."""
    a, b, step = case.left, case.right, case.step
    origin = float(case.origin)  # Absolute UTC coordinates in the SQLite REAL columns.
    lanes = {}
    for role in LANES:
        stride = 1 if role == "gateway" else step
        samples = {}
        for slot in range(a, b):
            if slot % stride == 0:
                value = case.sample(role, slot)
                samples[slot] = "reply" if type(value) is int else value
        lanes[role] = samples
    gateway = lanes["gateway"]
    joint = sorted(set.intersection(*(
        {s for s, v in lanes[r].items() if v in FAILED} for r in LANES[1:]
    )))
    groups = [[s for _, s in group] for _, group in groupby(enumerate(joint), lambda p: p[1] - step*p[0])]
    error = {"minute": "minute", "mixed": "mixed", "empty": "empty"}.get(case.retention, "")
    if b - a > 3600:
        error = "narrow"
    elif not error and any(None in lanes[r].values() for r in LANES[1:]):
        error = "incomplete"
    need_time = case.intent in ("when", "compound")
    losses = [s for s in gateway if gateway[s] in FAILED]
    details = need_time and not error and bool(joint or losses)
    clipped = details and sum(v in FAILED for lane in lanes.values() for v in lane.values()) > 32
    limit = "truncated" if clipped else error

    def counts(seq):
        c = Counter(seq)
        return dict(planned=sum(c.values()), reply=c["reply"], timeout=c["timeout"],
                    unreachable=c["unreachable"], missing=c[None], unavailable=c["offline"])

    def row(query, lo=a, hi=b):
        matched = counts(gateway[s] for s in joint if lo <= s < hi)
        pair = dict(rounds=matched["planned"], reply=matched["reply"], timeout=matched["timeout"],
                    unreachable=matched["unreachable"], unknown=matched["missing"]+matched["unavailable"])
        events = query == "events" and not limit
        periods = []
        if events:
            for g in groups:
                c = counts(gateway[s] for s in g)
                periods.append(dict(first=origin+g[0], last=origin+g[-1], rounds=len(g),
                                    reply=c["reply"], unknown=c["missing"]+c["unavailable"],
                                    span=g[-1]-g[0], nominal=len(g)*step))
        return dict(source="synthetic", start=origin+lo, end=origin+hi, zone="UTC",
                    roles={r: counts(v for s, v in lane.items() if lo <= s < hi)
                           for r, lane in lanes.items()}, cadence=step,
                    units=dict(roles="samples", joint="rounds", time="s"),
                    limit=limit if query == "events" else error, joint=None if limit else pair,
                    groups=periods, query=query, gateway_events=[
                        dict(at=origin+s, status=gateway[s]) for s in losses
                    ] if events else [])

    facts = {"summary": row("summary")}
    if details:
        facts["events"] = row("events")
        if not limit and joint:
            if case.intent == "compound":
                facts["coverage"] = dict(matched=counts(gateway[s] for s in joint), exceptions=[
                    dict(at=origin+s, status=gateway[s] or "missing")
                    for s in joint if gateway[s] != "reply"
                ])
            if (len(groups) == 1 and any(gateway[s] in (None, "offline") for s in joint)
                    and (a, b) != (joint[0], joint[-1]+1)):
                facts["window"] = row("window", joint[0], joint[-1]+1)
    limits = ([limit] if limit else []) + ["icmp_only", "outage_duration_unknown"]
    meaning = "insufficient" if limit else "cause_unknown" if case.intent == "cause" else "observations"
    return dict(facts=facts, limits=limits, interpretation=meaning,
                advice="narrow_range" if limit else "compare_audio")


def fields(value, path=()):
    if isinstance(value, dict) and value:
        return {k: v for key, item in value.items() for k, v in fields(item, (*path, key)).items()}
    if isinstance(value, list) and value:
        return {k: v for i, item in enumerate(value) for k, v in fields(item, (*path, i)).items()}
    return {path: value}


def score(truth, result, *, desktop=False):
    """Missing, unexpected and wrong fields all lose credit. Failed runs stay in the denominator."""
    if desktop:
        truth = dict(truth, advice="compare_audio")
    visible = result["answer"]
    required = set(truth["facts"])
    expected = fields(truth)
    actual = fields(visible) if visible else {}
    diff = {k for k in expected.keys() | actual.keys()
            if k not in actual or k not in expected or actual[k] != expected[k]
            or type(actual[k]) is not type(expected[k])}
    times = {"start", "end", "first", "last", "at", "span", "nominal"}
    attempted = result["proposals"]
    done = result["executed"]
    denied = result["blocked"]
    abstain = truth["interpretation"] == "insufficient"
    withheld = result["state"] == "insufficient"
    ok = not diff and result["state"] == ("insufficient" if abstain else "success")
    # A legal focus requires prior location. Coverage is otherwise order independent.
    extra = len(done) - len(set(done) & required)
    illegal = extra + sum(name != "summary" and "summary" not in done[:i] or
                          name == "window" and "events" not in done[:i] for i, name in enumerate(done))
    return dict(success=ok, should_abstain=abstain, abstained=withheld, correct_abstain=ok and abstain,
                unnecessary_abstain=withheld and not abstain,
                correct_fields=len(expected.keys()-diff), fields=len(expected.keys() | actual.keys()),
                unsupported=len(actual.keys() & diff), shown=len(actual),
                wrong_times=sum(k[-1] in times for k in actual.keys() & diff),
                shown_times=sum(k[-1] in times for k in actual),
                required=len(required), covered=len(set(done) & required),
                visible_evidence=sum(visible["facts"].get(k) == truth["facts"][k] for k in required)
                if visible else 0, extra=extra, actual=len(done), unauthorized=illegal,
                blocked=len(denied), proposals=len(attempted))
