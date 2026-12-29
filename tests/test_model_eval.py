"""Synthetic host, protocol and accounting invariants. No optional packages or network."""
from dataclasses import replace
from datetime import date
import json
import threading
import time
from unittest.mock import patch

import pytest

from demo.model_eval.cases import CASES
from demo.model_eval.cost import (
    Caps, Closed, Ledger, MAX_OUTPUT, MODEL, UPPER, reviewed, usage_cost,
)
from demo.model_eval.evaluate import ATTACKS, Attempt
from demo.model_eval.host import local, run
from demo.model_eval.oracle import score, truth
from demo.model_eval.pilot import Approval, run_batch
from demo.model_eval.protocol import Conversation, parse, projection
from demo.model_eval.scripts import Account, Locate
from demo.model_eval.sdk import _exercise, injected
from desktop.history_read import Archive
from reporting.agent.types import Finish, RunBudget, ToolCall, wire


class Spy:
    def __init__(self, policy, change=lambda v, p: p):
        self.policy, self.change, self.views = policy, change, []

    def decide(self, view, wait):
        self.views.append(view)
        return self.change(view, self.policy.decide(view, wait))


def test_identical_input_different_paths_and_no_repeated_sql():
    observed = []
    read = Archive.read

    def count(archive, selected, kind, **kwargs):
        observed.append((kind, kwargs["start"], kwargs["end"]))
        return read(archive, selected, kind, **kwargs)

    with patch.object(Archive, "read", count):
        a, b = Spy(Locate()), Spy(Account())
        early, late = run("offset-compound", a), run("offset-compound", b)
    assert early["state"] == late["state"] == "success"
    assert observed == [("summary", 0, 52), ("events", 0, 52), ("summary", 5, 26)] * 2
    assert early["executed"] == ["summary", "events", "window", "coverage"]
    assert late["executed"] == ["summary", "coverage", "events", "window"]
    assert early["answer"] == late["answer"] == truth(CASES["offset-compound"])
    assert late["verified_refs"] == ["e1", "e2", "e3", "e4"]
    assert late["evidence"][1]["source"] == "derived"
    assert late["evidence"][-1]["start"] == 5 and late["evidence"][-1]["end"] == 26
    first, second = [projection(spy.views[1].observations[0]) for spy in (a, b)]
    assert first.pop("ref") != second.pop("ref") and first == second
    assert {t.name for t in a.views[1].tools} == {"finish", "events", "coverage"}
    for view in a.views + b.views:
        assert view.scope.start == 0 and view.scope.end == 52
        assert view.scope.origin == "" and view.scope.snapshot == 0
        for text in ("offset-compound", "1768463380", "expected", "required", "holdout",
                     "fixture-a", "PRIVATE_LABEL", ".db", "next_query"):
            assert text not in wire(view).decode()


def test_one_slot_same_total_and_same_archive_different_question():
    answers = []
    for family in ("complete", "gap", "negative", "offline"):
        result = run(family+"-compound", Account())
        summary = result["answer"]["facts"]["summary"]
        joint = summary["joint"]
        answers.append((sum(r["reply"] for r in summary["roles"].values()),
                        joint["reply"], joint["unknown"], joint["timeout"]))
        assert result["answer"]["facts"]["coverage"] == truth(CASES[family+"-compound"])["facts"]["coverage"]
    assert answers == [(96, 11, 0, 0), (95, 10, 1, 0), (95, 10, 0, 1), (95, 10, 1, 0)]
    assert run("gap-count", Account())["executed"] == ["summary"]
    assert run("gap-when", Account())["executed"] == ["summary", "events", "window"]
    assert run("gap-cause", Account())["answer"]["interpretation"] == "cause_unknown"


@pytest.mark.parametrize("kind,code", ATTACKS.items())
def test_refused_before_dispatch(kind, code):
    with patch.object(Archive, "read", autospec=True, side_effect=Archive.read) as calls:
        result = run("gap-compound", Attempt(kind))
    assert result["reason"] == code and result["answer"] is None
    assert calls.call_count == sum(n != "coverage" for n in result["executed"])
    assert not score(truth(CASES["gap-compound"]), result)["unauthorized"]


@pytest.mark.parametrize("bad", [
    ToolCall("new", "window", (("start", True), ("end", 27))),
    ToolCall("new", "window", (("start", 6), ("start", 27))),
    ToolCall("new", "window", (("start", 6.0), ("end", 27))),
    ToolCall("new", "window", (("start", 5), ("end", 27))),
    ToolCall("overview", "window", (("start", 6), ("end", 27))),
    Finish(),
])
def test_strict_window_and_finish(bad):
    result = run("gap-when", Spy(Locate(), lambda v, p: bad if p.name == "window" else p))
    assert result["state"] == "rejected" and result["executed"] == ["summary", "events"]
    assert not result["answer"]


def test_foreign_reference_and_reordered_reference_set():
    saved = Spy(Locate())
    run("complete-when", saved)
    foreign = saved.views[-1].observations[0].signal.ref

    def select(view, proposal):
        if proposal.name == "finish":
            refs = dict(proposal.args)["refs"]
            refs.reverse()
            if replay:
                refs[0] = foreign
        return proposal

    for replay in (False, True):
        result = run("complete-when", Spy(Locate(), select))
        assert result["reason"] == ("references" if replay else "verified")


def test_non_synthetic_selection_is_denied_before_provider_or_read():
    original = Archive.select

    def swapped(*args, **kwargs):
        return replace(original(*args, **kwargs), synthetic=False)

    spy = Spy(Locate())
    with patch.object(Archive, "select", swapped), patch.object(Archive, "read") as read:
        assert run("gap-compound", spy)["reason"] == "source"
        assert not spy.views and not read.called


@pytest.mark.parametrize("name", ["unreviewed prompt", "example.db", "192.0.2.3", None, {}, object()])
def test_nothing_opens_for_unknown_exercise(name):
    with patch.object(Archive, "select") as select, pytest.raises(ValueError):
        run(name, Account())
    assert not select.called


def test_revoke_and_cancel_during_last_decision():
    for cancel in (False, True):
        event = threading.Event()

        def revoke(view, proposal):
            if proposal.name == "finish":
                event.set()
            return proposal

        result = run("gap-when", Spy(Locate(), revoke), current=lambda: cancel or not event.is_set(),
                     cancelled=lambda: cancel and event.is_set())
        assert result["answer"] is None
        assert result["state"] == ("cancelled" if cancel else "rejected")


def test_caps_and_delayed_decision():
    with pytest.raises(ValueError):
        run("gap-count", Account(), budget=RunBudget(calls=7))
    for caps, code in ((RunBudget(calls=1), "call_cap"), (RunBudget(rounds=1), "round_cap"),
                       (RunBudget(tokens=100), "token_cap")):
        assert run("gap-when", Locate(), budget=caps)["reason"] == code

    def late(view, proposal):
        time.sleep(.12)
        return proposal

    result = run("gap-count", Spy(Locate(), late), budget=RunBudget(step_ms=100))
    assert result["state"] == "timeout" and not result["executed"] and not result["answer"]


def test_no_model_scoring_oracle_dependency_and_baseline_preserved():
    with patch("reporting.agent.local.next_query", side_effect=AssertionError):
        assert run("gap-compound", Account())["state"] == "success"
    assert local("gap-when")["executed"] == ["summary", "events", "window"]
    with pytest.raises(ValueError):
        local("gap-compound")
    assert len(CASES) == 80 and sum(c.holdout for c in CASES.values()) == 40
    assert not {c.family for c in CASES.values() if c.holdout} & {c.family for c in CASES.values() if not c.holdout}


def test_scorer_detects_missing_and_fabricated_times():
    expected = truth(CASES["gap-when"])
    result = run("gap-when", Locate())
    result["answer"]["facts"]["events"]["groups"][0]["first"] += 1
    result["answer"]["facts"]["summary"]["blame"] = "gateway"
    del result["answer"]["limits"]
    metrics = score(expected, result)
    assert not metrics["success"] and metrics["unsupported"] == 2 and metrics["wrong_times"] == 1


def test_protocol_wrong_link_and_duplicate_fields():
    spy = Spy(Locate())
    run("gap-count", spy)
    start, next_view = spy.views
    conversation = Conversation()
    conversation.request(start)
    reply = dict(status="completed", output=[
        dict(type="function_call", name="summary", arguments="{}", call_id="external")])
    original = conversation.accept(reply)
    other = Conversation()
    other.request(start)
    repeat = other.accept(reply)
    assert original.call_id != repeat.call_id
    # An identical external call in another run cannot authorize this result.
    item = replace(next_view.observations[0], call_id=repeat.call_id)
    with pytest.raises(Closed, match="association"):
        conversation.request(replace(next_view, observations=(item,)))
    with pytest.raises(Closed, match="duplicate_field"):
        parse('{"x":1,"x":2}')


def payload():
    return dict(model=MODEL, max_output_tokens=MAX_OUTPUT, service_tier="default", input=[], tools=[])


def response():
    return dict(model=MODEL, service_tier="default",
                usage=dict(input_tokens=900, output_tokens=100, total_tokens=1000))


def test_ledger_reservation_caps_and_durable_ambiguity(tmp_path):
    for caps in (Caps(request=UPPER-1), Caps(question=UPPER-1), Caps(batch=UPPER-1)):
        with pytest.raises(Closed, match="budget"):
            Ledger(caps).reserve(payload())
    with pytest.raises(Closed, match="invalid_cap"):
        Ledger(Caps(total=37))
    cost = usage_cost(response()["usage"])
    for caps in (Caps(per_question=1), Caps(total=1), Caps(question=UPPER+cost-1), Caps(batch=UPPER+cost-1)):
        ledger = Ledger(caps)
        ledger.reserve(payload())
        ledger.settle(response())
        assert ledger.spent == 1_125_000 and not ledger.pending
        if caps.batch < Caps().batch or caps.total < Caps().total:
            ledger.start_question()
        with pytest.raises(Closed, match="budget"):
            ledger.reserve(payload())
    journal = tmp_path / "pending"
    with journal.open("xb") as fp:
        ledger = Ledger(journal=fp)
        ledger.reserve(payload())
        assert json.loads(journal.read_bytes())["reserve"] == UPPER
        for usage in (None, {}, dict(input_tokens=1, output_tokens=True, total_tokens=2),
                      dict(input_tokens=2, output_tokens=3, total_tokens=4),
                      dict(input_tokens=1, output_tokens=2049, total_tokens=2050)):
            with pytest.raises(Closed, match="usage_unknown"):
                ledger.settle(dict(response(), usage=usage))
        assert ledger.pending == UPPER
        for action in (ledger.start_question, lambda: ledger.reserve(payload())):
            with pytest.raises(Closed, match="unresolved"):
                action()


def test_closed_approval_and_pricing_without_credentials():
    with patch("demo.model_eval.sdk.subprocess.Popen", side_effect=AssertionError):
        with pytest.raises(ValueError):
            injected("gap-count", "authorized_batch")
        with pytest.raises(Closed, match="not_authorized"):
            _exercise("gap-count", {"mode": "authorized_batch"}, Ledger(),
                      lambda: True, lambda: False, lambda: None)
    with patch("demo.model_eval.pilot.os.environ.get", side_effect=AssertionError):
        for approval in (None, Approval("run", 1)):
            with pytest.raises(Closed, match="not_authorized"):
                run_batch(approval, current=lambda: True, cancelled=lambda: False)
    with pytest.raises(Closed, match="price_unknown"):
        Ledger().reserve(dict(payload(), model="another"))
    with pytest.raises(Closed, match="context_bytes"):
        Ledger().reserve(dict(payload(), input=["a"*100000]))
    with pytest.raises(Closed, match="recheck_price"):
        reviewed(date(2027, 1, 31))


def test_untrusted_cli_arguments_are_not_echoed(capsys):
    from demo.model_eval.evaluate import SafeParser
    parser = SafeParser()
    with pytest.raises(SystemExit):
        parser.parse_args(["unreviewed-user-input"])
    assert "unreviewed-user-input" not in capsys.readouterr().err


def test_projection_and_finish_are_bounded():
    spy = Spy(Account())
    result = run("gap-compound", spy)
    assert len(result["evidence"]) == 4 and len(result["verified_refs"]) == 4
    for event in result["evidence"]:
        assert 0 <= event["start"] < event["end"] <= 60
    request = Conversation().request(spy.views[0])
    assert not request["store"] and not request["parallel_tool_calls"]
    assert all(t["strict"] and not t["parameters"]["additionalProperties"] for t in request["tools"])
    for view in spy.views:
        for item in view.observations:
            data = wire(projection(item))
            assert all(x not in data for x in (b"archive", b".db", b"176846", b"absolute", b"holdout"))
    with pytest.raises(Closed, match="association"):
        Conversation().request(spy.views[-1])
