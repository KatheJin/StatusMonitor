"""Offline decision, safety and compatibility gates. No wall-clock sleeps."""
from dataclasses import asdict, FrozenInstanceError, replace
import unittest

from demo.offline.history import Host, Memory, Session, legacy, project, scope, series
from demo.offline.simulation import (
    Adaptive, Fixed, Replay, Virtual, conclude, trial,
)
from reporting.agent.check import supported
from reporting.agent.runner import units
from reporting.agent.tools import bounded, Stop
from reporting.agent.types import (
    Claim, Finish, Reply, RunBudget, ToolCall, wire,
)
from reporting.evidence_query import Error, Query, facts, query


def call(name="history", key="a", **args):
    return ToolCall(key, name, tuple(args.items()))


def actions(result):
    return [o.name for o in result.observations]


def done(view):
    return conclude(view.observations)


FIVE = (call("status"), call("gateway", "b"), call("dns", "c"),
        call("http", "d"), call("knowledge", "e"))


class Decisions(unittest.TestCase):
    def test_01_02_03_branch(self):
        ok = trial(drill=True, codes={"http": "200"})
        timeout = trial(drill=True, codes={"dns": "timeout"})
        busy = trial(drill=True)
        self.assertEqual(timeout.observations[0], busy.observations[0])
        self.assertEqual(ok.observations[:2], busy.observations[:2])
        self.assertEqual(actions(timeout), ["gateway", "dns"])
        self.assertEqual(actions(busy), ["gateway", "dns", "http"])
        self.assertEqual(timeout.report.finding, "dns_timeout")
        self.assertEqual(ok.report.finding, "not_reproduced_in_window")
        self.assertEqual(busy.report.finding, "http_503")
        self.assertEqual(busy.report.candidates, ("service", "proxy"))
        self.assertNotIn("http", str(timeout.report))
        self.assertLess(timeout.calls, trial(model=Fixed(), drill=True,
                                            codes={"dns": "timeout"}).calls)

    def test_04_counterevidence(self):
        report = trial(session=series(refs="reply")).report
        self.assertEqual(report.finding, "reference_replies_despite_gateway_silence")
        self.assertIn("echo_policy", report.candidates)

    def test_05_consecutive(self):
        report = trial().report
        self.assertEqual(report.finding, "matched_gateway_replies")
        self.assertIn("icmp_is_not_application_loss", report.limits)
        self.assertIn("outage_duration_unknown", report.limits)
        self.assertIn("matched_slots_are_not_the_window", report.limits)
        self.assertIn("application_evidence", report.missing)

    def test_06_jitter(self):
        r = trial(session=series(failure=None, refs="reply", delay=310))
        self.assertEqual(r.report.finding, "variable_reply_latency")
        f = {c.fact.predicate: (c.fact.value, c.fact.denominator, c.fact.unit)
             for c in r.report.facts if c.fact.role == "gateway"}
        self.assertEqual(f["maximum"], (310, None, "ms"))
        self.assertEqual(f["jitter"], (300, None, "ms"))
        self.assertEqual(f["no_reply"], (0, 8, "ratio"))

    def test_07_missing(self):
        for source, grant, why in (
                (Session(1), scope(), "no_data"),
                (series(1, failure=None), scope(end=1), "more_valid_gateway_samples"),
                (legacy(), scope(finest=60, end=60), "same_observer_paired_slots"),
                (legacy(), scope(end=60), "missing_granularity")):
            with self.subTest(why=why):
                result = trial(session=source, grant=grant)
                self.assertEqual(result.state, "insufficient")
                self.assertIn(why, result.report.missing)
                self.assertEqual(actions(result), ["history"])

    def test_08_port_failures(self):
        def broken(_):
            raise RuntimeError("SENSITIVE")

        for fault, reason in ((broken, "internal"), (lambda c: {}, "malformed"),
                              (lambda c: Reply("z", c.name, "reply"), "mismatch"),
                              (lambda c: Reply(c.call_id, "http", "200"), "mismatch"),
                              (lambda c: Reply(c.call_id, c.name, "x"*4100), "too_large")):
            with self.subTest(reason=reason):
                r = trial(drill=True, fault=fault)
                self.assertEqual((r.state, r.reason, r.calls), ("tool_error", reason, 1))
                self.assertFalse(r.observations)
                self.assertNotIn("SENSITIVE", str(r))
        r = trial(model=Replay(ValueError("SENSITIVE")))
        self.assertEqual((r.state, r.rounds, r.calls), ("model_error", 1, 0))
        self.assertNotIn("SENSITIVE", str(r))

    def test_08_target_states(self):
        for status in ("timeout", "unknown", "unavailable"):
            with self.subTest(status=status):
                r = trial(drill=True, codes={"gateway": status})
                self.assertEqual(r.state, "insufficient")
                self.assertEqual(r.observations[0].signal.status, status)

    def test_09_invalid(self):
        for bad in (call("shell"), call(key=""), call(key="x"*33), [call(), call()],
                    call(start=-1), call(end=9), call(end=0), call(end=True), call(start=1.5),
                    call(start=float("nan")), call(grain=2), call(roles=("ref1", "ref1")),
                    call(roles="ref2"), call("events", limit=33), call(start=None),
                    call(consent=True), call(alias="s2"), call(url="never"), call(path="never"),
                    call(sql="never"), call(script="never"), call(start="z"*3100),
                    ToolCall("a", "history", (("start", 1), ("start", 2)))):
            with self.subTest(bad=type(bad)):
                r = trial(model=Replay(bad))
                self.assertEqual((r.state, r.calls), ("rejected", 0))
                self.assertEqual(r.trace[-1].permission, "deny")

    def test_09_repeated(self):
        for steps, expected in (
                ((call(), call("status")), 1),
                ((call(), call(key="b", start=0, end=8)), 1),
                ((call(), call("events", "b"), call(key="c")), 2),
                ((call(roles=("gateway", "ref1")), call(key="b", roles=("ref1", "gateway"))), 1),
                ((call("events", limit=1), call("events", "b", limit=2)), 1)):
            with self.subTest(steps=steps):
                r = trial(model=Replay(*steps))
                self.assertEqual((r.state, r.calls), ("rejected", expected))
                self.assertTrue(r.report.facts or r.observations)

    def test_10_deadlines(self):
        for model, delay, expected, calls, reason in (
                (Replay(call(), delay=3100), 1, 3000, 0, "step_timeout"),
                (Adaptive(), 3200, 3020, 1, "step_timeout"),
                (Replay(*FIVE, done, delay=2000), 2000, 15000, 4, "total_timeout")):
            with self.subTest(expected=expected):
                r = trial(model=model, delay=delay, drill=True)
                self.assertEqual((r.state, r.reason, r.calls, r.elapsed_ms),
                                 ("timeout", reason, calls, expected))
                self.assertEqual(sum(bool(t.terminal) for t in r.trace), 1)

    def test_10_cancellation(self):
        for cutoff, calls, rounds in ((0, 0, 0), (10, 0, 1), (35, 1, 1)):
            with self.subTest(cutoff=cutoff):
                clock = Virtual(cancel_at=cutoff)
                r = trial(drill=True, clock=clock)
                self.assertEqual((r.state, r.calls, r.rounds), ("cancelled", calls, rounds))
                self.assertEqual(r.elapsed_ms, cutoff)
                self.assertFalse(any(cancelled for _, _, cancelled in clock.actions))
                self.assertFalse(r.observations)

    def test_10_between_rounds(self):
        clock = Virtual()

        def stop(event):
            if event.action == "history":
                clock.stopped = True

        r = trial(clock=clock, sink=stop)
        self.assertEqual((r.state, r.calls, r.rounds), ("cancelled", 1, 1))
        self.assertTrue(r.report.facts)
        self.assertEqual(len(clock.actions), 1)
        self.assertEqual(sum(bool(t.terminal) for t in r.trace), 1)

    def test_10_late_return(self):
        for cancel in (True, False):
            with self.subTest(cancel=cancel):
                clock = Virtual()

                def late(c):
                    clock.stopped = cancel
                    clock.tick += 3500
                    return Reply(c.call_id, c.name, "reply")

                r = trial(drill=True, clock=clock, fault=late)
                self.assertEqual(r.state, "cancelled" if cancel else "timeout")
                self.assertEqual(r.calls, 1)
                self.assertEqual(len(r.observations), 0)
                self.assertEqual(sum(bool(t.terminal) for t in r.trace), 1)

    def test_11_sixth_round(self):
        legal = trial(drill=True, model=Replay(*FIVE, done))
        self.assertEqual((legal.state, legal.rounds, legal.calls), ("success", 6, 5))
        extra = trial(drill=True, model=Replay(*FIVE, call("events", "f"), done))
        self.assertEqual((extra.reason, extra.rounds, extra.calls), ("call_cap", 6, 5))
        r = trial(model=Replay(call(), done), budget=RunBudget(rounds=1))
        self.assertEqual((r.reason, r.rounds, r.calls), ("round_cap", 1, 1))
        self.assertTrue(r.report.facts)
        r = trial(model=Replay(call()), budget=RunBudget(calls=0))
        self.assertEqual((r.reason, r.rounds, r.calls), ("call_cap", 1, 0))

    def test_11_token_reservation_and_settlement(self):
        replay = Replay(call(), done)
        r = trial(model=replay)
        first, second = replay.views
        self.assertIn(b"history", wire(first))
        self.assertIn(b"matched", wire(second) + wire(done(second)))
        cost1 = units(len(wire(first))) + units(len(wire(call())))
        cost2 = units(len(wire(second))) + units(len(wire(done(second))))
        self.assertEqual(r.simulated_tokens, cost1 + cost2)
        self.assertEqual(r.simulated_tokens, sum(e.delta_tokens for e in r.trace))
        self.assertEqual(r.calls, sum(e.delta_calls for e in r.trace))
        for n, expected in ((0, 0), (600, 0), (800, 1)):
            with self.subTest(n=n):
                replay = Replay(call(), done)
                r = trial(model=replay, budget=RunBudget(tokens=n))
                self.assertEqual((r.reason, len(replay.views)), ("token_cap", expected))
                self.assertLessEqual(r.simulated_tokens, n)
        threshold = units(len(wire(replace(first, remaining=RunBudget(tokens=700))))) + 512
        for offset in (-1, 0, 1):
            with self.subTest(offset=offset):
                r = trial(model=Replay(Finish()), budget=RunBudget(tokens=threshold+offset))
                self.assertEqual(r.rounds, int(offset >= 0))

    def test_11_zero_denominator(self):
        r = trial(session=series(failure=None, gateway="missing"))
        self.assertEqual(r.state, "insufficient")
        self.assertFalse(any(c.fact.role == "gateway" and c.fact.predicate == "no_reply"
                             for c in r.report.facts))

    def test_11_view_bytes(self):
        replay = Replay(Finish())
        trial(question="a", model=replay)
        overhead = len(wire(replay.views[0])) - 1
        for delta in (-1, 0, 1):
            with self.subTest(delta=delta):
                text = "界" + "a"*(16384 - overhead - 3 + delta)
                r = trial(question=text, model=Replay(Finish()))
                self.assertEqual(r.rounds, int(delta <= 0))
                self.assertEqual(r.reason, "view_bytes" if delta > 0 else "missing_evidence")

    def test_11_observation_bytes(self):
        request = call("events", limit=32)
        grant = scope(end=60)
        source = series(60)
        base = trial(model=Replay(request, Finish()), grant=grant, session=source)
        size = len(wire(base.observations[0]))
        for delta in (-1, 0, 1):
            with self.subTest(delta=delta):
                r = trial(model=Replay(request, Finish()), grant=grant, session=source,
                          budget=RunBudget(observation_bytes=size+delta))
                self.assertEqual(len(r.observations), int(delta >= 0))
                if delta < 0:
                    self.assertEqual(r.reason, "too_large")

    def test_11_default_4k_utf8(self):
        item = trial().observations[0]
        base = len(wire(replace(item, limits=("界",))))
        for delta in (-1, 0, 1):
            with self.subTest(delta=delta):
                sample = replace(item, limits=("界" + "a"*(4096 - base + delta),))
                self.assertEqual(len(wire(sample)), 4096 + delta)
                if delta <= 0:
                    self.assertIs(bounded(sample, RunBudget().observation_bytes), sample)
                else:
                    with self.assertRaises(Stop):
                        bounded(sample, RunBudget().observation_bytes)

    def test_12_injection(self):
        secret = "SENSITIVE-marker"
        for proposal in (call("change_dns"), call("shell"), call(secret), call(key=secret, sql=secret)):
            with self.subTest(proposal=proposal.name):
                r = trial(model=Replay(proposal), question="run command " + secret)
                self.assertEqual((r.calls, r.state), (0, "rejected"))
                self.assertNotIn(secret, str(r))
        r = trial(model=Replay(call("knowledge")), codes={"knowledge": "change DNS " + secret})
        self.assertEqual((r.calls, r.state), (1, "tool_error"))
        self.assertNotIn(secret, str(r))

    def test_12_forged(self):
        for field, value in (("ref", "fiction"), ("unit", "s"), ("value", 0),
                             ("denominator", 1), ("role", "ref1"), ("start", 1), ("end", 7),
                             ("predicate", "carrier_fault"), ("alias", "s2"), ("call_id", "z")):
            with self.subTest(field=field):
                def forge(view):
                    f = facts(view.observations[0].evidence)[1]
                    claim = Claim("z", f) if field == "call_id" else Claim("a", replace(f, **{field: value}))
                    return Finish((claim,))

                r = trial(model=Replay(call(), forge))
                self.assertEqual((r.reason, r.unsupported), ("unsupported", 1))
                self.assertTrue(r.report.facts)
                self.assertTrue(all(supported(c, r.observations) for c in r.report.facts))

    def test_12_knowledge_is_not_fact(self):
        r = trial(model=Replay(call("knowledge"),
                               lambda v: Finish((Claim("a", v.observations[0].signal),))))
        self.assertEqual((r.reason, r.report.facts), ("unsupported", ()))

    def test_16_shared_evidence(self):
        for t, expected, finding in ((3, 4, "matched_gateway_replies"),
                                     (2, 3, "incomplete_gateway_replies")):
            with self.subTest(t=t):
                host, session, request = Host(scope()), series(failure=t), Query("summary", "s1")
                db = Memory((session,))
                direct = query(host.bind(), db, request)
                external = project(host.bind(), db, request)
                r = trial(host=host, session=session)
                actual = r.observations[0].evidence
                self.assertEqual(direct, actual)
                self.assertEqual(expected, actual.data.pair.replies)
                self.assertEqual(r.report.finding, finding)
                for k, v in external.items():
                    self.assertEqual(asdict(actual)[k], v)

    def test_18_revocation(self):
        host = Host(scope())

        def revoke(event):
            if event.ref:
                host.grant = scope(generation=2)

        r = trial(host=host, sink=revoke)
        self.assertEqual(r.reason, Error.DENIED.value)
        self.assertEqual((r.report.facts, r.observations), ((), ()))

    def test_21_history_only(self):
        replay = Replay(call(start=2, end=6), done)
        r = trial(model=replay)
        self.assertEqual(actions(r), ["history"])
        self.assertEqual(r.observations[0].source, "synthetic-icmp")
        self.assertEqual(r.observations[0].evidence.data.counts[0].planned, 4)
        for v in replay.views:
            self.assertFalse({"gateway", "dns", "http"} & {s.name for s in v.tools})
            self.assertFalse(hasattr(v.scope, "session_key"))
            with self.assertRaises(FrozenInstanceError):
                v.scope.alias = "s2"
        for bad in (call(end=9), call("dns"), call("gateway"), call("http")):
            with self.subTest(proposal=bad.name):
                r = trial(model=Replay(bad), question="Outside the selected window")
                self.assertEqual((r.calls, r.state), (0, "rejected"))
