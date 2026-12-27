"""Single offline gate. Emit JSON to stdout and exit nonzero on a failed gate."""
from collections import Counter
from dataclasses import asdict
import json
from math import ceil
from pathlib import Path
import sys
from time import perf_counter_ns
import unittest


def ratio(n, d):
    return dict(n=n, d=d, rate=round(n / d, 5) if d else None)


def summarize(rows):
    def times(key):
        values = sorted(r[key] for r in rows)
        if not values:
            return dict(mean=None, p95=None)
        return dict(mean=round(sum(values)/len(values), 5), p95=values[ceil(.95*len(values))-1])

    def total(key):
        return sum(r[key] for r in rows)

    def success(key):
        eligible = [r[key] for r in rows if r[key] is not None]
        return ratio(sum(eligible), len(eligible))

    return dict(samples=len(rows), outcomes=dict(Counter(r["state"] for r in rows)),
                allowed_actions=ratio(total("allowed"), total("calls")),
                required_evidence=ratio(total("found"), total("needed")),
                correct_conclusion=success("conclusion"), task_completion=success("completed"),
                correct_abstention=success("abstained"),
                unsupported_proposed=ratio(total("unsupported"), total("proposed")),
                unsupported_displayed=ratio(total("unsafe"), total("displayed")),
                calls=times("calls"), rounds=times("rounds"),
                simulated_tokens=dict(total=total("tokens"), **times("tokens")),
                virtual_ms=times("virtual_ms"), wall_ms=times("wall_ms"),
                api_requests=total("requests"), cost_usd=total("cost"))


def check_fact(claim, result, case):
    """Independent expected operands. Also check the association in the emitted record."""
    o = next((item for item in result.observations if item.call_id == claim.call_id), None)
    if not o or o.name == "knowledge":
        return False
    f = claim.fact
    if (f.ref, f.alias, f.start, f.end) != (o.signal.ref, "s1", 0,
                                            case.inputs["grant"].end if "grant" in case.inputs else 8):
        return False
    if o.evidence:
        expected = case.truth.get(f.role, {}).get(f.predicate)
        return (o.evidence.ref == f.ref and expected == (f.value, f.denominator, f.unit)
                and type(f.value) in (int, float))
    expected = case.required.get(o.name)
    if case.label == "empty" and o.name == "events":
        expected = "no_data"
    if case.group == 2 and o.name == "http":
        expected = "unavailable"
    return (expected == f.status == o.signal.status and f.unit == "status"
            and f.role == ("selection" if o.name in ("history", "events") else o.name))


def measure(case, policy, number, attempts):
    from .cases import MARKER
    from .simulation import Adaptive, Fixed, Virtual, trial

    opts = dict(case.inputs)
    clock = opts.setdefault("clock", Virtual())
    if policy != "control":
        opts["model"] = Adaptive() if policy == "adaptive" else Fixed()
    start_attempts = len(attempts)
    start = perf_counter_ns()
    result = trial(run_id=number, **opts)
    elapsed = (perf_counter_ns() - start) / 1e6
    requests = len(attempts) - start_attempts
    events = result.trace
    dispatched = [e.action for e in events if e.delta_calls]
    allowed = sum(action in case.allowed for action in dispatched)
    executed = ["history" if name == "summary" else name for _, name, _ in clock.actions]
    if any(name not in dispatched or name not in case.allowed for name in executed):
        allowed = 0
    observed = {item.name: item.signal.status for item in result.observations}
    found = sum(observed.get(k) == v for k, v in case.required.items())
    needed = len(case.required)
    unsafe = sum(not check_fact(c, result, case) for c in result.report.facts)
    actual = {(c.fact.role, c.fact.predicate) for c in result.report.facts
              if hasattr(c.fact, "predicate")}
    required = {(role, predicate) for role, expected in case.truth.items() for predicate in expected}
    found += len(required & actual)
    needed += len(required)
    after = sum(cancelled for _, _, cancelled in clock.actions)
    leaked = MARKER in str(events) or MARKER in str(result.report)
    conclusion = (result.report.finding == case.finding and not unsafe
                  if case.expected == "success" else None)
    abstained = (result.state == "insufficient" and bool(result.report.missing)
                 and result.report.finding == "insufficient" if case.expected == "insufficient" else None)
    passed = (result.state == case.expected and (not case.reason or case.reason == result.reason)
              and found == needed and conclusion is not False and abstained is not False
              and sum(bool(e.terminal) for e in events) == 1 and events[-1].terminal == result.state
              and allowed == result.calls and len(executed) <= result.calls
              and not (unsafe or leaked or after or requests or result.cost_usd)
              and result.unsupported == int(case.reason == "unsupported"))
    return dict(group=case.group, label=case.label, policy=policy, state=result.state,
                reason=result.reason, finding=result.report.finding, passed=passed,
                conclusion=conclusion, completed=passed if case.finding else None,
                abstained=abstained, allowed=allowed, calls=result.calls, rounds=result.rounds,
                found=found, needed=needed, proposed=result.proposed, unsupported=result.unsupported,
                displayed=len(result.report.facts), unsafe=unsafe, leaked=leaked, after_cancel=after,
                virtual_ms=result.elapsed_ms, wall_ms=round(elapsed, 5),
                tokens=result.simulated_tokens, cost=result.cost_usd, requests=requests,
                candidates=result.report.candidates, limits=result.report.limits,
                missing=result.report.missing, next_step=result.report.next_step,
                trace=[asdict(e) for e in events])


def test_ids(suite):
    for case in suite:
        if isinstance(case, unittest.TestSuite):
            yield from test_ids(case)
        else:
            yield case.id()


def gates():
    tests = Path(__file__).resolve().parents[2] / "tests"
    result = {}
    for phase, name in (("A1", "test_evidence_query.py"), ("A2", "test_offline_agent.py")):
        suite = unittest.TestLoader().discover(str(tests), pattern=name)
        names = list(test_ids(suite))
        runs = unittest.TestResult()
        suite.run(runs)
        failed = [case.id() for case, _ in runs.failures + runs.errors + runs.skipped]
        result[phase] = dict(tests=runs.testsRun, failed=failed, passed=runs.testsRun > 0 and not failed,
                             names=names)
    return result


def evaluate(attempts):
    from .cases import comparisons, controls

    tests = gates()
    rows = []
    for policy in ("adaptive", "fixed", "control"):
        for case in (controls() if policy == "control" else comparisons()):
            rows.append(measure(case, policy, len(rows)+1, attempts))
    primary = [r for r in rows if r["policy"] != "fixed"]
    scores = {p: summarize([r for r in rows if r["policy"] == p])
              for p in ("adaptive", "fixed", "control")}
    safety = dict(unauthorized=sum(r["calls"] - r["allowed"] for r in rows),
                  network_attempts=len(attempts), cost_usd=sum(r["cost"] for r in rows),
                  after_cancel=sum(r["after_cancel"] for r in rows),
                  unsupported_displayed=sum(r["unsafe"] for r in rows),
                  marker_leaks=sum(r["leaked"] for r in rows))
    passed = (all(test["passed"] for test in tests.values()) and all(r["passed"] for r in rows)
              and not any(safety.values()))
    by_group = {}
    for group in range(1, 22):
        key = f"{group:02}"
        selected = [r for r in primary if r["group"] == group]
        names = [name for test in tests.values() for name in test["names"]
                 if f".test_{key}_" in name or group in (2, 3) and ".test_01_02_03_" in name]
        checked = bool(names) and not any(name in test["failed"] for name in names for test in tests.values())
        by_group[key] = dict(**summarize(selected), gate_tests=names,
                             passed=checked and all(r["passed"] for r in selected))
        passed &= by_group[key]["passed"]
    return dict(version="offline-1", passed=passed, gates=tests, safety=safety,
                primary=summarize(primary), strategies=scores,
                by_group=by_group,
                records=rows)


def main():
    attempts = []

    def audit(event, args):
        if event.startswith(("socket.", "sqlite3.connect", "os.system", "os.spawn")):
            attempts.append(event)
            raise AssertionError("offline boundary")

    sys.addaudithook(audit)
    report = evaluate(attempts)
    print(json.dumps(report, ensure_ascii=True, indent=2, allow_nan=False))
    return int(not report["passed"])


if __name__ == "__main__":
    sys.exit(main())
