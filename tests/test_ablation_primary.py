"""The primary executor uses only synthetic traces and httpx.MockTransport in tests."""

import asyncio
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
import json
import sqlite3

import httpx
import pytest

from demo.ablation import requests as frozen
from demo.ablation_primary import executor, journal, plan
from demo.ablation_primary.__main__ import materials
from demo.ablation_v2 import protocol, receipts, review
from reporting.host_monitor import writer_lock
import test_ablation_v2 as v2

bundle = v2.bundle
sample = v2.sample


@pytest.fixture
def setup(tmp_path, sample):
    folder = tmp_path / "preview-v2"
    (folder / "requests").mkdir(parents=True)
    old = tmp_path / "preview-v1"
    (old / "grader").mkdir(parents=True)
    slots, answers, contexts = [], [], {}
    for n, scenario in enumerate("DABCEFGHIJT" + "ABCDEFGHIJT"):
        g = f"g{n:02d}"
        answers.append(dict(group=g, scenario=scenario, round=1 if n < 11 else 2))
        context = deepcopy(sample[0])
        context["evidence"]["baseline_s"] += n / 1000
        contexts[g] = context
        for arm in frozen.ARMS:
            body = protocol.upgrade(frozen.request(context, arm))
            s = dict(
                group=g,
                slot=g + arm,
                arm=arm,
                sha256=frozen.digest(body),
                cohort="primary" if n else "pilot",
                estimated_input_tokens=100,
            )
            (folder / "requests" / (s["slot"] + ".json")).write_bytes(body)
            slots.append(s)
    (old / "local-inputs.json").write_bytes(frozen.wire(contexts))
    (old / "grader/answers.json").write_bytes(frozen.wire(answers))
    p = plan.Plan(folder, *plan.allocation({"slots": slots}, answers))
    return p, tmp_path / "ledger", slots, answers


@pytest.fixture
def ledger(setup):
    p, path, *_ = setup
    journal.initialize(path, p)
    with closing(journal.connect(path, p)) as db:
        yield p, path, db


def exercise(db, p, number, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await executor.run_batch(
                db, p, number, lambda body: receipts.fetch(client, body, "fixture")
            )

    return asyncio.run(run())


def test_primary_freeze_excludes_seen_event_only(setup, monkeypatch):
    p, path, slots, answers = setup
    assert len(p.slots) == 84 and len(p.sampled) == 11
    assert not {s["slot"] for s in slots[:4]}.intersection(s["slot"] for s in p.slots)
    assert {a["scenario"] for a in answers if a["group"] in p.sampled} == set("ABCDEFGHIJT")
    assert all(len({s["group"] for s in p.batch(n)}) == 3 for n in range(1, 8))
    assert tuple(s for n in range(1, 8) for s in p.batch(n)) == tuple(slots[4:])
    monkeypatch.setattr(protocol, "sealed", lambda _: (p.folder, {"slots": slots}, "another_release"))
    with pytest.raises(ValueError, match="release"):
        plan.load(p.folder.parent)
    for index, change in [
        (4, {"group": slots[0]["group"]}),
        (4, {"slot": slots[0]["slot"]}),
        (8, {"group": slots[4]["group"]}),
        (4, {"arm": slots[5]["arm"]}),
    ]:
        corrupt = deepcopy(slots)
        corrupt[index].update(change)
        with pytest.raises(ValueError):
            plan.allocation({"slots": corrupt}, answers)
    assert plan.allocation({"slots": slots}, list(reversed(answers)))[1] == p.sampled


def test_seven_batches_receipt_association_and_blind_materials(ledger, sample):
    p, path, db = ledger
    bodies = []

    def handler(req):
        i = len(bodies)
        bodies.append(req.content)
        key = json.loads(json.loads(req.content)["input"])["evidence_key"]
        # Intentionally use the wrong event key for one otherwise complete answer.
        raw = dict(
            sample[1],
            evidence_key=key if i != 4 else "trace-another",
            summary=f"Synthetic visible answer {i}.",
        )
        rec = v2.envelope(json.dumps(raw), partial=i == 2)
        rec["id"] = f"resp_{i}"
        return httpx.Response(200, json=rec)

    with pytest.raises(ValueError, match="Earlier"):
        exercise(db, p, 2, handler)
    with pytest.raises(ValueError, match="completion"):
        materials(p, db, "full")
    for batch in range(1, 8):
        with closing(journal.connect(path, p)) as restarted:
            for _ in range(2):
                assert exercise(restarted, p, batch, handler) == "batch_complete"
                assert len(bodies) == batch * 12
    assert list(map(frozen.digest, bodies)) == [s["sha256"] for s in p.slots]
    assert journal.account(db)["received"] == 84
    with pytest.raises(ValueError):
        p.batch(0)
    full = materials(p, db, "full")
    assert full["dispositions"][2]["contract"] == "unscorable" and full["dispositions"][2]["fallback"]
    assert full["dispositions"][4]["contract"] == "rejected" and full["dispositions"][4]["fallback"]
    edition = p.folder.parent / full["edition"]
    operator = json.loads((edition / "operator/key.json").read_bytes())
    for reader in ("reader-1", "reader-2"):
        key = operator[reader]
        rows = json.loads((edition / reader / "reports.json").read_bytes())
        assert len(rows) == 21 * 6 * 3 and set(key[v["id"]][2] for v in rows) == {
            "raw",
            "semantic",
            "published",
        }
        assert len(json.loads((edition / reader / "comparisons.json").read_bytes())) == 21 * 16
        for row in rows:
            group, arm, stage = key[row["id"]]
            if stage == "raw" and arm in frozen.ARMS:
                i = next(i for i, s in enumerate(p.slots) if (s["group"], s["arm"]) == (group, arm))
                assert json.loads(row["output"])["summary"] == f"Synthetic visible answer {i}."
            if (group, arm, stage) == (p.slots[4]["group"], p.slots[4]["arm"], "semantic"):
                assert "event_mismatch" in row["output"]
    assert review.grades(edition)["individually_graded"] == 0
    assert materials(p, db, "full")["edition"] == edition.name
    sub = materials(p, db, "stratified")
    assert sub["edition"] != edition.name and len(sub["dispositions"]) == 84
    assert {
        a["group"]
        for a in json.loads((p.folder.parent / sub["edition"] / "operator/answers.json").read_bytes())
    } == set(p.sampled)


def test_committed_reservation_before_send_and_crash(ledger):
    p, path, db = ledger

    def crash(req):
        with closing(sqlite3.connect((path / "runs.db").as_uri() + "?mode=ro", uri=True)) as other:
            assert other.execute("SELECT state, reserved_usd FROM calls WHERE ordinal=1").fetchone() == (
                "reserved",
                str(protocol.RESERVATION),
            )
        raise RuntimeError("simulated abrupt termination")

    with pytest.raises(RuntimeError):
        exercise(db, p, 1, crash)
    journal.initialize(path, p)
    with closing(journal.connect(path, p)) as reopened:
        assert exercise(reopened, p, 1, lambda _: pytest.fail("duplicate")) == "unsettled_reservation"
        assert journal.account(reopened)["unresolved_hold_usd"] == "0.313824"


@pytest.mark.parametrize(
    "kind,expected",
    [
        ("timeout", "transport_or_timeout"),
        ("model", "unexpected_or_missing_model"),
        ("no_usage", "review_provider_receipt"),
        ("duplicate", "duplicate_provider_receipt"),
    ],
)
def test_anomaly_preserves_slot_and_halts(ledger, kind, expected):
    p, _, db = ledger
    calls = []

    def handler(req):
        calls.append(req)
        if kind == "timeout":
            raise httpx.ReadTimeout("private exception", request=req)
        rec = v2.envelope("{}")
        if kind == "model":
            rec["model"] = "wrong"
        if kind == "no_usage":
            del rec["usage"]
        return httpx.Response(200, json=rec)

    for _ in range(2):
        assert exercise(db, p, 1, handler) == expected
    assert len(calls) == (2 if kind == "duplicate" else 1)
    status = journal.account(db)
    assert status["stop"] == expected and Decimal(status["unresolved_hold_usd"]) > 0
    assert status["received"] == (0 if kind == "timeout" else len(calls))


def test_cumulative_budget_stops_mid_batch_after_restart(ledger):
    p, path, db = ledger
    n = 0

    def handler(req):
        nonlocal n
        n += 1
        rec = v2.envelope("{}")
        rec["id"] = f"r{n}"
        rec["usage"].update(input_tokens=175000, input_tokens_details={"cached_tokens": 0})
        return httpx.Response(200, json=rec)

    assert exercise(db, p, 1, handler) == "batch_complete"
    with closing(journal.connect(path, p)) as reopened:
        assert exercise(reopened, p, 2, handler) == "budget_stop"
        assert 12 < n < 24
        status = journal.account(reopened)
        assert status["batches"][1]["pending"] == 24 - n
        assert Decimal(status["remaining_authorized_usd"]) < protocol.RESERVATION
        assert Decimal(status["known_estimated_usd"]) == n * Decimal(".145074")
        assert exercise(reopened, p, 2, lambda _: pytest.fail("overspend")) == "budget_stop"


def test_clean_resume_after_local_digest_stop(ledger):
    p, _, db = ledger
    victim = p.folder / "requests" / (p.slots[3]["slot"] + ".json")
    good = victim.read_bytes()
    n = 0

    def handler(req):
        nonlocal n
        n += 1
        rec = v2.envelope("{}")
        rec["id"] = f"r{n}"
        return httpx.Response(200, json=rec)

    victim.write_bytes(good + b" ")
    with pytest.raises(ValueError, match="Frozen body"):
        exercise(db, p, 1, handler)
    assert n == 3 and journal.account(db)["pending"] == 81
    victim.write_bytes(good)
    assert exercise(db, p, 1, handler) == "batch_complete" and n == 12


def test_corrupt_settlement_cannot_reopen_paid_budget(ledger):
    p, path, db = ledger
    n = 0

    def handler(req):
        nonlocal n
        n += 1
        rec = v2.envelope("{}")
        rec["id"] = f"r{n}"
        return httpx.Response(200, json=rec)

    assert exercise(db, p, 1, handler) == "batch_complete" and n == 12
    with db:
        db.execute("UPDATE calls SET cost_usd='0' WHERE ordinal=1")
    with pytest.raises(ValueError, match="reconcile"):
        journal.initialize(path, p)


def test_no_receipt_terminal_stop_keeps_all_denominators(ledger):
    p, _, db = ledger

    def timeout(req):
        raise httpx.ReadTimeout("fixture")

    assert exercise(db, p, 1, timeout) == "transport_or_timeout"
    kit = materials(p, db, "stratified")
    assert kit["edition"] is None and len(kit["dispositions"]) == 84
    assert all(r["contract"] is None and r["fallback"] is None for r in kit["dispositions"])
    assert kit["ledger"]["received"] == 0 and kit["ledger"]["pending"] == 83


def test_duplicate_starts_approval_and_journal_identity(ledger, monkeypatch):
    p, path, db = ledger
    monkeypatch.setattr(journal, "location", lambda: path)
    monkeypatch.setattr(receipts, "operator_key", lambda: pytest.fail("must decline before credentials"))
    with writer_lock(path / "invoker"), pytest.raises(OSError):
        executor.live(p, 1, plan.RELEASE, 84, plan.USD)
    for seal, cap, usd in [
        ("other", 84, plan.USD),
        (plan.RELEASE, 88, plan.USD),
        (plan.RELEASE, 84, Decimal("3")),
    ]:
        with pytest.raises(ValueError):
            executor.live(p, 1, seal, cap, usd)
    assert journal.account(db)["attempts_or_reservations"] == 0
    with db:
        db.execute("UPDATE calls SET sha256='other' WHERE ordinal=1")
    with pytest.raises(ValueError, match="identity"):
        journal.initialize(path, p)
