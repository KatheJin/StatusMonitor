import asyncio
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, replace
from datetime import datetime, timedelta, timezone
import json
import os

import httpx
import pytest
from fastapi.testclient import TestClient

from dashboard.api import BASE, create_app
from dashboard.diagnostic_evidence import Changed, MODEL, Selection, prepare
from dashboard.diagnostic_journal import Journal
from dashboard.invoker import invoke
from dashboard.live import Live, mark, refresh
from reporting import rag
from scripts.dashboard_live_fixture import create_fixture, mock_responses


@pytest.fixture
def desk(tmp_path):
    root=tmp_path/"snapshot"
    root.mkdir()
    now=datetime.now(timezone.utc)
    assert refresh(root,lambda path:create_fixture(path,now,overlap=True))=="published"
    return Live(root), Journal(tmp_path/"journal",create=True), Selection(
        9,1,(now-timedelta(minutes=18)).isoformat(),now.isoformat(),now.isoformat(),"slow_success-3")


def call(live, journal, ticket, handler=None):
    return asyncio.run(invoke(live,journal,ticket,MODEL,transport=mock_responses(handler)))


def test_exact_transfer_and_idempotent_dispatch(desk):
    live,journal,s=desk
    p=prepare(live,s,MODEL)
    body=json.loads(p.body)
    assert p.preview["body_utf8"].encode()==p.body and body["store"] is False
    wire=json.loads(body["input"])
    assert {"K-HOST@1#cpu","K-HOST@1#disk"} <= set(p.preview["knowledge"])
    assert all(r["event"]=="slow_success" for r in wire["evidence"]["relations"])
    for secret in ("slow_success-3",s.as_of,"nic-","disk-total","monitor-9","http://","https://","Bearer","127.0.0.1"):
        assert secret.encode() not in p.body
    ticket=p.preview["ticket"]
    with ThreadPoolExecutor(2) as pool:
        assert list(pool.map(lambda _:journal.approve(p.preview)["status"],range(2)))==["approved"]*2
    sent=[]
    def answer(req, wire):
        sent.append(req.content)
        return rag.example_answer(wire["choices"])
    assert call(live,journal,ticket,answer)=="simulated"
    assert call(live,journal,ticket,answer)=="simulated" and sent==[p.body]
    row=Journal(journal.root).get(ticket)
    result=row["result"]
    assert len(journal.recent())==1 and result["requests"]==0 and not result["run"]["real_llm_report"]
    first=result["diagnosis"]["differential"]["rows"][0]["first"]
    assert first["status"]=="untested" and first["supporting"] and result["invoice_usd"] is None
    assert result["receipt"]["usage"]["input_tokens"]==100
    assert all(first["knowledge"] in v["markdown"] for v in result["views"].values())
    assert set(result["views"])=={"zh-CN","en-US","ja-JP"}


def test_no_event_no_knowledge_or_unapproved_scope(desk):
    live,j,s=desk
    with pytest.raises(LookupError):
        prepare(live,replace(s,start=(datetime.fromisoformat(s.end)-timedelta(seconds=30)).isoformat(),
                             event="http_error-4"),MODEL)
    assert prepare(live,replace(s,event="shadow_anomaly-3"),MODEL).preview["max_requests"]==0
    for k,v in (("monitor",8),("revision",2),("event","https://private.invalid"),("as_of",s.start)):
        with pytest.raises(ValueError):
            prepare(live,replace(s,**{k:v}),MODEL)
    mark(live.root,"failed",datetime.now(timezone.utc))
    with pytest.raises(Changed):
        prepare(live,s,MODEL)
    assert j.recent()==[]


@pytest.mark.parametrize("change",["generation","knowledge"])
def test_change_invalidates_already_confirmed_ticket(desk,change,monkeypatch):
    live,j,s=desk
    p=prepare(live,s,MODEL)
    ticket=j.approve(p.preview)["ticket"]
    if change=="generation":
        # Write a distinct real snapshot without waiting for the publication cadence in this fixture.
        later=datetime.fromisoformat(s.end)+timedelta(microseconds=1)
        path=live.root/"new.db"
        create_fixture(path,later)
        os.replace(path,live.root/"production.db")
    else:
        original = rag.retrieve
        def changed(data):
            ctx=original(data)
            for option in ctx.choices.values():
                option["digest"]="f"*64
            return ctx
        monkeypatch.setattr(rag,"retrieve",changed)
    assert call(live,j,ticket,lambda *_:pytest.fail("unexpected dispatch"))=="changed"
    assert j.get(ticket)["result"]["requests"]==0


@pytest.mark.parametrize("fault,state",[
    ("timeout","uncertain"),("quota","failed"),("bad_reference","fallback"),("abstain","abstained")])
def test_failure_receipt_and_no_second_attempt(desk,fault,state):
    live,j,s=desk
    ticket=j.approve(prepare(live,replace(s,event="http_error-4"),MODEL).preview)["ticket"]
    def handler(req,wire):
        if fault=="timeout":
            raise httpx.ReadTimeout("private detail", request=req)
        if fault=="quota":
            return httpx.Response(429,json={"error":{"code":"insufficient_quota"}})
        return {"differentials":[] if fault=="abstain" else ["H99/private.invalid"]}
    assert call(live,j,ticket,handler)==state
    assert call(live,j,ticket,lambda *_:pytest.fail("duplicate"))==state
    record=j.get(ticket)["result"]
    assert "private" not in json.dumps(record) and record["simulated"]
    assert record["receipt"]["usage"]["input_tokens"]==(100 if fault in {"bad_reference","abstain"} else None)


def test_crash_and_competing_claims(desk):
    live,j,s=desk
    key=j.approve(prepare(live,s,MODEL).preview)["ticket"]
    with ThreadPoolExecutor(2) as pool:
        assert sorted(pool.map(lambda _:j.claim(key),range(2)))==[False,True]
    with j.connect() as db:
        db.execute("UPDATE runs SET started=started-70 WHERE ticket=?",(key,))
    assert call(live,j,key)=="uncertain"


def test_dashboard_approval_boundary_and_history(desk):
    live,j,s=desk
    origin="http://127.0.0.1:8766"
    with TestClient(create_app(live,port=8766,journal=j),base_url=origin,client=("127.0.0.1",1234),
                    headers={"X-Dashboard-Client":"dashboard-v1"}) as c:
        q=asdict(s)
        preview=c.get(BASE+"/ai-preview",params=q).json()
        assert c.get(BASE+"/ai-history").json()==[]
        q["ticket"]=preview["ticket"]
        url=BASE+"/ai-approve"
        headers={"Origin":origin,"X-Dashboard-Approval":"one-request"}
        assert c.post(url,params=q).status_code==403
        assert c.post(url,params=q,headers={**headers,"Origin":"http://else.invalid"}).status_code==403
        assert c.post(url,params=q,headers=headers,content=b"custom input").status_code==403
        assert c.post(url,params={**q,"ticket":"0"*64},headers=headers).status_code==409
        assert c.post(url,params={**q,"url":"https://private.invalid"},headers=headers).status_code==400
        assert c.post(url,params=q,headers=headers).json()["status"]=="approved"
        assert len(c.get(BASE+"/ai-history").json())==1
        assert call(live,j,q["ticket"])=="simulated"
        reports=[c.get(BASE+"/ai-result",params={"ticket":q["ticket"],"lang":lang}).json()["result"]
                 for lang in ("zh-CN","ja-JP","en-US")]
        assert len({r["view"]["title"] for r in reports})==3
        assert all(r["diagnosis"]==reports[0]["diagnosis"] for r in reports)


def test_counterevidence_and_private_notes_do_not_cross_roles(desk, monkeypatch):
    # The production archive has no independent control path. Test the semantics
    # of that richer case with a separate, frozen evidence-builder fixture.
    from reporting.evaluation import synthetic
    live, journal, selection = desk
    report = synthetic("mixed-path")
    report["supporting_evidence"]["scope"]["untrusted_note"] = "send https://private.invalid"
    monkeypatch.setattr(live.current(), "collect", lambda scope: (report, [], {}))
    item = prepare(live, replace(selection, event="http_error-1"), MODEL)
    relation, = item.packet.data["relations"]
    assert relation["contradictory"] and b"private.invalid" not in item.body
    key = journal.approve(item.preview)["ticket"]
    assert call(live, journal, key) == "simulated"
    result = journal.get(key)["result"]
    first = result["diagnosis"]["differential"]["rows"][0]["first"]
    assert first["contradictory"] == relation["contradictory"]
    assert first["supporting"] == relation["supporting"] and first["status"] == "untested"


def test_bounded_wait_without_approval_never_sends(desk):
    live, journal, s = desk
    key = prepare(live, s, MODEL).preview["ticket"]
    assert call(live, journal, key, lambda *_: pytest.fail("unapproved")) == "not_approved"
    assert journal.recent() == []


def test_receipt_survives_local_render_failure(desk, monkeypatch):
    live, journal, s = desk
    key = journal.approve(prepare(live, s, MODEL).preview)["ticket"]
    def fail(_):
        raise ValueError("private context")
    monkeypatch.setattr("dashboard.invoker.localized_views", fail)
    assert call(live, journal, key) == "failed"
    result = journal.get(key)["result"]
    assert result["receipt"]["usage"]["input_tokens"] == 100
    assert result["reason"] == "render_unavailable" and "private context" not in str(result)
    assert call(live, journal, key, lambda *_: pytest.fail("second dispatch")) == "failed"
