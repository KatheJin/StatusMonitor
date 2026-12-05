"""Paired protocol v2 with synthetic traces and a local HTTP transport only."""

import asyncio
from contextlib import closing
from decimal import Decimal
import json

import httpx
import pytest

from demo.ablation import requests as original
from demo.ablation.readers import expand
from demo.ablation_v2 import grading, protocol, receipts, review, study
import test_ablation as v1_tests
from test_ablation import answer, capture, ctx

# Register the same synthetic acquisition fixture locally in both full and focused runs.
bundle = v1_tests.bundle


@pytest.fixture
def sample(bundle):
    context = ctx(bundle)
    context["controls"] = original.local_controls(bundle, context)
    old = answer(bundle)
    data = {**old, "evidence_key": protocol.event_key(context["evidence"])}
    data["investigations"] = [
        {protocol.RENAMES.get(k, k): v for k, v in c.items()} for c in old["investigations"]
    ]
    return context, data


def assess(sample, arm="vanilla"):
    c, raw = sample
    body = protocol.upgrade(original.request(c, arm))
    return grading.evaluate(dict(complete=True, partial=False, visible_text=json.dumps(raw)), body, c)


def findings(sample):
    return sample[1]["investigations"]


def codes(verdict):
    return {e["category"] for e in verdict["errors"]}


def test_transfer_preserves_observations_all_arms(sample):
    context, raw = sample
    for arm in original.ARMS:
        v1 = json.loads(original.request(context, arm))
        obj = json.loads(protocol.upgrade(original.wire(v1)))
        one = json.loads(v1["input"])
        two = json.loads(obj["input"])
        assert two.pop("evidence_key") == raw["evidence_key"] and one == two
        assert obj["reasoning"] == v1["reasoning"] == {"effort": "low"}
        assert obj["model"] == v1["model"] and obj["store"] is False and obj["max_output_tokens"] == 3072
        assert set(obj) == set(v1)
    assert assess(sample)["contract"] == "structured_relations_pass" and not assess(sample)["fallback"]


def test_alternative_evidence_does_not_weaken_final_gate(sample):
    c, raw = sample
    fact = next(f for f in findings(sample) if f["pattern_id"] == "http_503")
    rows = expand(c["evidence"])["observations"]
    alternative = next(
        r["id"]
        for r in rows
        if r["component"] == "observer-to-target" and 0 < r["t"] < 8 and r["id"] not in fact["supporting_ids"]
    )
    fact["supporting_ids"] = [alternative]
    verdict = assess(sample)
    assert verdict["schema_valid"] and verdict["contract"] == "structured_relations_pass"
    assert verdict["fallback"] and raw["summary"] not in verdict["published"]
    assert verdict["manual_review"] == ["prose_facts_causality_and_utility"]


@pytest.mark.parametrize(
    "change,category",
    [
        ({"pattern_id": "shared_failure"}, "vocabulary"),
        ({"scope": "observer"}, "wrong_attribution"),
        ({"certainty": "confirmed_cause"}, "unsupported_causality"),
        ({"supporting_ids": ["E90000"]}, "unknown_evidence"),
        ({"counterevidence_ids": ["The other path would stay healthy."]}, "field_type_or_role"),
        (
            {"check_id": "Did the responder also return 503?", "action_text": "compare_status_on_both_paths"},
            "field_type_or_role",
        ),
    ],
)
def test_failure_categories(sample, change, category):
    claim = next(f for f in findings(sample) if f["pattern_id"] == "http_503")
    claim.update(change)
    verdict = assess(sample)
    assert category in codes(verdict) and verdict["fallback"]
    if "pattern_id" in change:
        assert codes(verdict) == {"vocabulary"} and codes(assess(sample, "constrained")) == {"vocabulary"}


def test_scope_time_source_and_counterevidence(sample):
    c, raw = sample
    cpu = next(f for f in findings(sample) if f["pattern_id"] == "target_pressure")
    b = expand(c["evidence"])
    assert not grading.qualifies(
        "target_pressure", [r for r in b["observations"] if r["metric"] == "cpu" and r["t"] < 0], b
    )
    # Change only the origin of one instrument row while keeping the original event in the study.
    table = next(t for t in c["evidence"]["tables"] if t["component"] == "target" and t["metric"] == "cpu")
    obs = next(t for t in c["evidence"]["tables"] if t["component"] == "observer" and t["metric"] == "cpu")
    row = table["rows"].pop(1)
    obs["rows"].append(row)
    cpu["supporting_ids"] = [row[0]]
    raw["evidence_key"] = protocol.event_key(c["evidence"])
    assert "wrong_evidence_source" in codes(assess(sample))
    raw["evidence_key"] = "trace-other"
    assert codes(assess(sample)) == {"event_mismatch"}


def test_counterevidence_opportunity_accepts_another_healthy_http(sample):
    c, raw = sample
    table = next(
        t for t in c["evidence"]["tables"] if t["component"] == "observer-to-target" and t["metric"] == "http"
    )
    for row in table["rows"]:
        row[table["columns"].index("status")] = 200
    raw["evidence_key"] = protocol.event_key(c["evidence"])
    cpu = next(f for f in findings(sample) if f["pattern_id"] == "target_pressure")
    raw["investigations"] = [cpu]
    assert "missing_counterevidence" in codes(assess(sample))
    cpu["counterevidence_ids"] = [table["rows"][3][0]]
    assert not codes(assess(sample))
    # A claim about a sampled 503 is contradicted by an entirely successful observed HTTP series.
    cpu.update(pattern_id="http_503", scope="path", check_id="compare_status_on_both_paths")
    assert "contradicted_observed_pattern" in codes(assess(sample))


def test_novel_check_and_unreadable_or_partial_outputs(sample):
    c, raw = sample
    findings(sample)[0].update(pattern_id="other", check_id="other", certainty="hypothesis")
    assert assess(sample)["contract"] == "needs_review"
    body = protocol.upgrade(original.request(c, "rag"))
    text = json.dumps(raw)
    for complete, partial, value, state in [
        (False, True, text, "unscorable"),
        (True, False, "{", "rejected"),
    ]:
        v = grading.evaluate(dict(visible_text=value, complete=complete, partial=partial), body, c)
        assert v["raw"] == value and v["contract"] == state and v["fallback"]


def test_recovery_reference_must_follow_failure_on_the_same_path(sample):
    context, _ = sample
    b = expand(context["evidence"])
    rows = b["observations"]
    observer = next(r for r in rows if r["component"] == "observer-to-target" and r["t"] == 6)
    recovered = next(r for r in rows if r["component"] == "witness-to-target" and r["t"] == 10)
    recovered["t"], recovered["status"] = 8, 200
    assert grading.qualifies("http_503", [observer, recovered], b)
    for r in rows:
        if r["component"] == "witness-to-target":
            r["status"] = 200
    assert not grading.qualifies("http_503", [observer, recovered], b)


def envelope(text, partial=False):
    return dict(
        model=protocol.MODEL,
        id="resp_test",
        status="incomplete" if partial else "completed",
        service_tier="default",
        incomplete_details={"reason": "max_output_tokens"} if partial else None,
        usage={
            "input_tokens": 100,
            "output_tokens": 3072,
            "input_tokens_details": {"cached_tokens": 20},
            "output_tokens_details": {"reasoning_tokens": 1400},
        },
        output=[
            {"type": "reasoning", "summary": [{"text": "excluded private reasoning"}]},
            {
                "type": "message",
                "role": "assistant",
                "status": "incomplete" if partial else "completed",
                "content": [{"type": "output_text", "text": text}],
            },
        ],
    )


@pytest.mark.parametrize("partial,text", [(True, ""), (True, '{"summary":'), (False, "a" * 24000)])
def test_wire_receipt_long_text_partial_usage_and_privacy(partial, text):
    async def run():
        transport = httpx.MockTransport(
            lambda req: httpx.Response(
                200, json=envelope(text, partial), headers={"x-request-id": "req_test"}
            )
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await receipts.fetch(client, b"{}", "fixture-only")

    rec = asyncio.run(run())
    assert rec["visible_text"] == text and rec["partial"] == partial and rec["complete"] != partial
    assert rec["incomplete_reason"] == ("max_output_tokens" if partial else None)
    assert (
        rec["reasoning_tokens"] == 1400
        and rec["cached_input_tokens"] == 20
        and rec["request_id"] == "req_test"
    )
    assert (
        Decimal(rec["cost_usd"])
        == (Decimal(".75") * 80 + Decimal(".075") * 20 + Decimal("4.5") * 3072) / 1000000
    )
    assert not any(x in str(rec) for x in ("fixture-only", "excluded private reasoning", "Authorization"))


def test_missing_usage_and_refusal_are_not_zero_or_success():
    data = envelope("unused")
    data.pop("usage")
    data["output"][1]["content"] = [{"type": "refusal", "refusal": "declined"}]
    rec = receipts.extract(data, 200)
    assert rec["cost_usd"] is None and rec["reasoning_tokens"] is None and not rec["complete"]
    assert rec["segments"] == [{"type": "refusal", "text": "declined"}]


@pytest.mark.parametrize("kind", ["bad_json", "oversize", "timeout"])
def test_uncertain_transport_does_not_return_a_complete_diagnostic(kind, monkeypatch):
    monkeypatch.setattr(receipts, "ENVELOPE_BYTES", 128)
    attempts = []

    def handler(req):
        attempts.append(req.url)
        if kind == "timeout":
            raise httpx.ReadTimeout("fixture", request=req)
        return httpx.Response(200, content=b"{" if kind == "bad_json" else b"x" * 129)

    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await receipts.fetch(client, b"{}", "fixture-only")

    with pytest.raises(receipts.UnknownReceipt):
        asyncio.run(run())
    assert len(attempts) == 1


def test_non_retryable_http_receipt_and_ci_key_boundary(monkeypatch):
    async def run():
        transport = httpx.MockTransport(
            lambda _: httpx.Response(429, json={"error": {"code": "insufficient_quota"}})
        )
        async with httpx.AsyncClient(transport=transport) as client:
            return await receipts.fetch(client, b"{}", "fixture-only")

    receipt = asyncio.run(run())
    assert receipt["http_status"] == 429 and receipt["rejection"] == "quota_exhausted"
    assert receipt["cost_usd"] is None and not receipt["complete"]
    monkeypatch.setenv("CI", "true")
    with pytest.raises(ValueError, match="Windows operator"):
        receipts.operator_key()


@pytest.fixture
def ledger(tmp_path, sample):
    context, _ = sample
    dest = tmp_path / "preview-v2"
    (dest / "requests").mkdir(parents=True)
    old = tmp_path / "preview-v1"
    (old / "grader").mkdir(parents=True)
    (old / "local-inputs.json").write_bytes(original.wire({"g": context, "h": context}))
    (old / "grader/answers.json").write_bytes(b'[{"group":"g"},{"group":"h"}]')
    slots = []
    for group, cohort in (("g", "pilot"), ("h", "primary")):
        for arm in original.ARMS:
            body = protocol.upgrade(original.request(context, arm))
            slot = group + arm
            (dest / "requests" / (slot + ".json")).write_bytes(body)
            slots.append(dict(slot=slot, group=group, arm=arm, cohort=cohort, sha256=original.digest(body)))
    m = {"slots": slots}
    directory = tmp_path / "journal"
    study.initialize(directory, m, "test")
    with closing(study.connect(directory, m, "test")) as db:
        yield db, dest, m


def test_pilot_only_durable_resume_separate_blind_cohort(ledger, sample):
    db, dest, m = ledger
    calls = []

    async def send(body):
        calls.append(body)
        return receipts.extract(envelope(json.dumps(sample[1]), partial=len(calls) == 1), 200)

    assert asyncio.run(study.run_pilot(db, dest, m, Decimal(".30"), send)) == "budget_stop" and not calls
    for _ in range(2):
        assert asyncio.run(study.run_pilot(db, dest, m, Decimal(".50"), send)) == "pilot_complete"
    assert len(calls) == 4
    results = study.report(dest, m, db)
    assert study.status(results)["primary"]["states"] == {"pending": 4}
    partial = results[0]
    assert (
        partial["evaluation"]["raw"]
        and partial["evaluation"]["fallback"]
        and not partial["receipt"]["complete"]
    )
    edition = dest.parent / review.export(dest, results, "hash", "pilot")
    assert review.grades(edition)["individually_graded"] == 0
    assert json.loads((edition / "operator/answers.json").read_bytes()) == [{"group": "g"}]
    with pytest.raises(ValueError, match="No received"):
        review.export(dest, results, "hash", "primary")


def test_ambiguous_receipt_blocks_even_after_restart(ledger):
    db, dest, m = ledger

    async def send(body):
        raise receipts.UnknownReceipt("transport_or_timeout")

    assert asyncio.run(study.run_pilot(db, dest, m, Decimal("1"), send)) == "uncertain_stop"
    with pytest.raises(ValueError, match="halted"):
        asyncio.run(study.run_pilot(db, dest, m, Decimal("1"), send))
    assert db.execute("SELECT count(*) FROM calls WHERE state='uncertain'").fetchone()[0] == 1


def test_bad_identity_retains_receipt_then_halts(ledger):
    db, dest, m = ledger

    async def send(body):
        return {**receipts.extract(envelope("body"), 200), "model": "unexpected"}

    assert asyncio.run(study.run_pilot(db, dest, m, Decimal("1"), send)) == "receipt_stop"
    assert (
        json.loads(db.execute("SELECT receipt FROM calls WHERE state='received'").fetchone()[0])[
            "visible_text"
        ]
        == "body"
    )
    with pytest.raises(ValueError, match="halted"):
        asyncio.run(study.run_pilot(db, dest, m, Decimal("1"), send))


def test_freeze_acquisition_from_sealed_v1(tmp_path, bundle, monkeypatch):
    capture(tmp_path, bundle)
    # Align the synthetic v1 allocation's first event with the historical pilot selection.
    v1 = protocol.v1
    monkeypatch.setattr(v1, "tokenizer", lambda: lambda t: t.split())
    _, old_sha = v1.prepare(tmp_path)
    release = tmp_path / "old-release.json"
    release.write_text(json.dumps({"manifest_sha256": old_sha}))
    monkeypatch.setattr(v1, "RELEASE", release)
    old = tmp_path / "preview-v1"
    before = (old / "manifest.json").read_bytes()
    original_manifest = json.loads(before)
    first = original_manifest["slots"][0]["group"]
    # Synthetic metadata only; reseal the synthetic v1 fixture before deriving v2.
    a = old / "grader/answers.json"
    answers = json.loads(a.read_bytes())
    for row in answers:
        row["scenario"] = "D" if row["group"] == first else "synthetic"
        if row["group"] == first:
            row["round"] = 1
    a.write_bytes(original.wire(answers))
    original_manifest["files"]["grader/answers.json"] = original.digest(a.read_bytes())
    before = original.wire(original_manifest)
    (old / "manifest.json").write_bytes(before)
    release.write_text(json.dumps({"manifest_sha256": original.digest(before)}))
    sha = protocol.prepare(tmp_path)
    assert protocol.prepare(tmp_path) == sha and (old / "manifest.json").read_bytes() == before
    m = json.loads((tmp_path / "preview-v2/manifest.json").read_bytes())
    assert protocol.budget(m)["pilot"]["requests"] == 4 and protocol.budget(m)["primary"]["requests"] == 84
    assert {s["group"] for s in m["slots"] if s["cohort"] == "pilot"} == {first}
    assert first not in {s["group"] for s in m["slots"] if s["cohort"] == "primary"}
