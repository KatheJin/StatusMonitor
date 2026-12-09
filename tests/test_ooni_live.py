"""MockTransport only. No operator credential or external service is used."""
import asyncio
from contextlib import closing
from copy import deepcopy
from decimal import Decimal
import json

import httpx
import pytest

from demo.public_network import live, pilot
from reporting import network_advice as advice


@pytest.fixture(scope="module")
def plan():
    return pilot.plan()


@pytest.fixture
def db(tmp_path, plan):
    with closing(live.open_journal(tmp_path/"pilot", plan, create=True)) as db:
        yield db


def envelope(request, ident, *, text=None):
    body = json.loads(request.content)
    bundle = json.loads(body["input"])
    items = []
    for h, finding in bundle["findings"].items():
        test = next(reversed(finding["tests"]))
        pos, alt = advice.CHECKS[test].signals
        items.append(dict(finding=h, test=test, if_seen=pos, alternative=alt, certainty="possible",
                          supporting=finding["supporting"], contrary=finding["contrary"],
                          knowledge=finding["tests"][test], if_inconclusive=""))
    raw = json.dumps({"items":items}) if text is None else text
    return dict(model=body["model"], id=ident, status="completed", service_tier="default",
                usage=dict(input_tokens=200, output_tokens=100, input_tokens_details={"cached_tokens":20},
                           output_tokens_details={"reasoning_tokens":30}),
                output=[dict(type="message",role="assistant",status="completed",
                             content=[{"type":"output_text","text":raw}])])


def exercise(db, plan, handler):
    async def run():
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as client:
            return await live.execute(db, plan, lambda body: live.receipts.fetch(client, body, "fixture"))
    return asyncio.run(run())


def test_release_and_order(plan):
    assert plan["approval_sha256"] == "1d9b092b009b778e4d2d7c9f4d2d8e65c170c513738628dbdbb0db98ce839db5"
    contract = plan["contract"]
    assert contract["controls"] == {
        "M07":{"A":["connect_scope"],"B":["connect_scope","phase_trace"]},
        "M11":{"A":["connect_scope","handshake_stage","deadline_stage"],
               "B":["connect_scope","handshake_stage","deadline_stage","phase_trace"]}}
    assert sum(Decimal(s["estimated_cap_usd"]) for s in contract["slots"].values()) == Decimal(".03762375")
    assert all(json.loads(b)["store"] is False for b in plan["bodies"].values())


def test_reservation_visible_before_send_and_four_actual_bodies(tmp_path, db, plan):
    sent = []
    def handle(req):
        key = pilot.SLOTS[len(sent)]
        assert str(req.url) == plan["contract"]["destination"] and req.method == "POST"
        assert req.content == plan["bodies"][key]
        with closing(live.open_journal(tmp_path/"pilot", plan, readonly=True)) as reader:
            status = live.status(reader, plan)
            assert status["stop"] == "unsettled_reservation"
            assert status["unresolved_hold_usd"] == plan["contract"]["slots"][key]["estimated_cap_usd"]
        sent.append(key)
        return httpx.Response(200,json=envelope(req,"resp_"+str(len(sent))))
    s = exercise(db,plan,handle)
    assert sent == list(pilot.SLOTS) and not s["stop"] and s["next_slot"] is None
    assert s["received"] == 4 and Decimal(s["settled_estimated_usd"]) == Decimal(".002346")
    assert exercise(db,plan,handle) == s
    details = live.status(db,plan,details=True)["slots"]["M11/D"]
    assert details["review"]["disposition"] == "validated" and details["review"]["root_cause"] == "unknown"
    assert details["review"]["comparison"]["repeated_primary"] == 2
    assert details["review"]["comparison"]["checks_beyond_B"] == []
    assert details["receipt"]["reasoning_tokens"] == 30 and details["receipt"]["visible_text"]


@pytest.mark.parametrize("failure,stop",[
    ("timeout","transport_or_timeout"),("model","model_mismatch"),("malformed","unreadable_envelope"),
    ("missing_usage","usage_or_tier_unverified"),("budget","cost_exceeds_reservation"),
    ("duplicate","missing_or_duplicate_response_id")])
def test_no_retry_or_budget_release(db,plan,failure,stop):
    calls = []
    def handle(req):
        calls.append(req.content)
        if failure=="timeout":
            raise httpx.ReadTimeout("sensitive transport detail")
        if failure=="malformed":
            return httpx.Response(200,content=b"not-json")
        data=envelope(req,"resp_same")
        if failure=="model":
            data["model"]="another-model"
        if failure=="missing_usage":
            data.pop("usage")
        if failure=="budget":
            data["usage"]["input_tokens"]=1000000
        return httpx.Response(200,json=data)
    status=exercise(db,plan,handle)
    assert status["stop"]==stop
    assert status["attempts_or_reservations"]==len(calls)==(2 if failure=="duplicate" else 1)
    assert Decimal(status["unresolved_hold_usd"]) > 0
    assert exercise(db,plan,handle)==status
    assert "sensitive transport detail" not in str(live.status(db,plan,details=True))


def test_abrupt_exit_and_body_mismatch_fail_closed(db,plan):
    bad=deepcopy(plan)
    bad["bodies"]["M07/C"]+=b" "
    with pytest.raises(ValueError,match="Frozen body"):
        exercise(db,bad,lambda _:pytest.fail("unexpected send"))
    assert live.status(db,plan)["attempts_or_reservations"]==0
    def interrupted(req):
        raise KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        exercise(db,plan,interrupted)
    assert exercise(db,plan,lambda _:pytest.fail("retry"))["stop"]=="unsettled_reservation"


def test_partial_output_refusal_and_partial_item_validation(db,plan):
    def handle(req):
        key = next(key for key,body in plan["bodies"].items() if body==req.content)
        data=envelope(req,key.replace("/","-"))
        content=data["output"][0]["content"][0]
        if key=="M07/C":
            data.update(status="incomplete", incomplete_details={"reason":"max_output_tokens"})
        elif key=="M07/D":
            data["output"][0]["content"]=[{"type":"refusal","refusal":"fixture refusal"}]
        elif key=="M11/C":
            ans=json.loads(content["text"])
            ans["items"][0]["contrary"]=[]
            content["text"]=json.dumps(ans)
        else:
            content["text"]="broken"
        return httpx.Response(200,json=data)
    exercise(db,plan,handle)
    rows=live.status(db,plan,details=True)["slots"]
    assert [r["review"]["disposition"] for r in rows.values()]==["fallback","fallback","partial","fallback"]
    assert [r["review"]["reason"] for r in rows.values()]==["incomplete","refusal","item_validation","invalid_json"]
    assert rows["M11/C"]["review"]["rejected"][0]["reason"]=="evidence_role_mismatch"
    assert len(rows["M11/C"]["review"]["accepted"])==2
    assert not rows["M07/D"]["review"]["published"]["model_steps"]
    assert rows["M07/D"]["review"]["published"]["local_checks"]==plan["contract"]["controls"]["M07"]["B"]
    assert len(rows["M11/C"]["review"]["published"]["model_steps"])==2
    assert all(r["estimated_cost_usd"] is not None for r in rows.values())


def test_receipt_survives_review_crash(db,plan,monkeypatch):
    def crash(*args):
        raise RuntimeError("review interrupted")
    with monkeypatch.context() as m:
        m.setattr(pilot,"review",crash)
        with pytest.raises(RuntimeError):
            exercise(db,plan,lambda req:httpx.Response(200,json=envelope(req,"resp_saved")))
    s=live.status(db,plan,details=True)
    assert s["received"]==1 and s["stop"]=="receipt_pending_local_review"
    assert s["slots"]["M07/C"]["receipt"]["visible_text"]
    live.recover_review(db,plan)
    assert live.status(db,plan)["next_slot"]=="M07/D"
    assert live.status(db,plan)["slots"]["M07/C"]["disposition"]=="validated"


def test_approval_bound_before_key_access(plan, tmp_path, monkeypatch):
    monkeypatch.setattr(live.receipts,"operator_key",lambda:pytest.fail("unexpected key access"))
    with pytest.raises(ValueError,match="approved"):
        live.run_live(tmp_path,plan,"incorrect")
    monkeypatch.setenv("CI","1")
    with pytest.raises(ValueError,match="approved"):
        live.run_live(tmp_path,plan,plan["approval_sha256"])


def test_existing_journal_cannot_reinitialize(tmp_path,db,plan):
    with closing(live.open_journal(tmp_path/"pilot",plan,create=True)) as second:
        assert live.status(second,plan)["attempts_or_reservations"]==0
    db.execute("UPDATE batch SET digest='changed'")
    db.commit()
    with pytest.raises(ValueError,match="identity"):
        live.open_journal(tmp_path/"pilot",plan,create=True)


def test_budget_is_cumulative_across_reopens(tmp_path,db,plan,monkeypatch):
    monkeypatch.setattr(pilot,"BUDGET",Decimal(".009"))
    # The first hold fits. Its settled cost plus the second hold exceeds this test limit.
    s=exercise(db,plan,lambda req:httpx.Response(200,json=envelope(req,"resp_one")))
    assert s["stop"]=="budget_stop" and s["received"]==1
    with closing(live.open_journal(tmp_path/"pilot",plan)) as reopened:
        assert exercise(reopened,plan,lambda _:pytest.fail("over budget"))==s


def test_second_writer_cannot_load_credentials_or_send(tmp_path,db,plan,monkeypatch):
    monkeypatch.delenv("CI",raising=False)
    monkeypatch.delenv("GITHUB_ACTIONS",raising=False)
    monkeypatch.setattr(live.receipts,"operator_key",lambda:pytest.fail("unexpected key access"))
    with live.writer_lock(tmp_path/"pilot"/"invoker"), pytest.raises(OSError):
        live.run_live(tmp_path/"pilot",plan,plan["approval_sha256"])
    assert live.status(db,plan)["attempts_or_reservations"]==0


def test_license_drift_blocks_preflight(tmp_path,monkeypatch):
    data=pilot.benchmark.DATA
    for name in ("protocol.json","measurements.json"):
        (tmp_path/name).write_bytes((data/name).read_bytes())
    (tmp_path/"NOTICE.md").write_text("changed",encoding="utf-8")
    monkeypatch.setattr(pilot.benchmark,"DATA",tmp_path)
    with pytest.raises(ValueError,match="license"):
        pilot.plan()
