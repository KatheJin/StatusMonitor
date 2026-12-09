"""Exercise the product boundary using disposable history, fake receipts and no real keys."""
import asyncio
import json
import os
import sqlite3
from copy import deepcopy

from fastapi.testclient import TestClient
import httpx
import pytest

from dashboard.api import BASE, create_app
from dashboard.network_product import Product, ProductJournal, SavedHistory, prepare
from dashboard.network_sender import consume
from reporting.grounded import encoded
from reporting.network_plan import MODELS, build, publish
from reporting.provider import OutputRejection
from test_network_assessment import seed
from test_network_advice import draft

RUN = "1"*32
MODEL = MODELS[0]


class History:
    def __init__(self):
        self.assessment = draft()[0]

    def report(self, _):
        return {"state":"completed","assessment":deepcopy(self.assessment)}

    def history(self):
        return {}


def envelope(content, model=MODEL):
    return dict(status="completed",model=model,service_tier="default",
                usage=dict(input_tokens=150,output_tokens=18,input_tokens_details={"cached_tokens":0}),
                output=[dict(type="message",role="assistant",status="completed",
                             content=[dict(type="output_text",text=json.dumps(content))])])


def no_key():
    raise AssertionError("Mock must never load a credential")


def test_product_privacy_and_pinned_preview():
    history = History()
    a = history.assessment
    a["observer"]="private-host.invalid"
    a["missing"].append("sensitive marker")
    preview,p,options=build(RUN,a,MODEL)
    body=encoded(preview["body"])
    assert all(token not in body for token in [b"private-host",b"sensitive marker",RUN.encode(),b"://",b"Authorization"])
    assert preview["max_requests"]==1 and preview["retries"]==0 and preview["body"]["store"] is False
    assert preview["bytes"]==len(body) and 0<preview["estimated_max_usd"]<0.1
    assert preview["ticket"]!=build(RUN,a,MODELS[1])[0]["ticket"]
    assert preview["ticket"]!=build("2"*32,a,MODEL)[0]["ticket"]
    with pytest.raises(ValueError):
        build(RUN,a,"https://different.invalid")
    picks=[next(k for k,v in options.items() if v[0]==h and v[2]) for h in p["bundle"]["findings"]]
    plan=publish(encoded({"plan":[picks[0],"invented",picks[1]]}),p,options)
    assert plan["root_cause"]=="unknown" and plan["state"]=="partial"
    for item,k in zip(plan["accepted"],picks):
        h,t,f=options[k]
        relation=p["bundle"]["findings"][h]
        assert (item["supporting"],item["contrary"])==(relation["supporting"],relation["contrary"])
        assert item["knowledge"]==relation["tests"][t] and item["followup_knowledge"]==relation["tests"][f]
        assert item["certainty"]=="possible" and set(item["description"])=={"zh-CN","ja-JP","en-US"}
    assert publish(b'{"plan":["P1","P1"]}',p,options)["rejected"][0]["reason"]=="duplicate_check"
    for raw in (b'{"plan":[],"cause":"confirmed"}',b'{"plan":[],"plan":[]}',b'not-json'):
        with pytest.raises(OutputRejection):
            publish(raw,p,options)
    a["findings"]=[]
    abstention=build(RUN,a,MODEL)[0]
    assert abstention["max_requests"]==0 and abstention["body"] is None


@pytest.mark.parametrize("scenario,status,reason",[
    ("normal","validated",None),("mixed","partial",None),("invented","fallback",None),
    ("timeout","uncertain","timeout"),("denied","failed","authentication"),("mismatch","fallback","unexpected_model"),
    ("incomplete","fallback","incomplete"),("extra","fallback","invalid_envelope"),("changed","changed","preview_changed"),
])
def test_claim_dispatch_and_receipt(tmp_path,scenario,status,reason):
    history=History()
    journal=ProductJournal(tmp_path/"product",create=True)
    preview,_,_=prepare(history,RUN,MODEL)
    ticket=preview["ticket"]
    journal.approve(preview)
    calls=[]
    def handler(req):
        calls.append(1)
        assert journal.get(ticket)["status"]=="in_flight"
        assert str(req.url)==preview["destination"] and req.content==encoded(preview["body"])
        if scenario=="timeout":
            raise httpx.ReadTimeout("private provider text")
        if scenario=="denied":
            return httpx.Response(401,json={"error":{"message":"private provider text"}})
        content={"plan":["P1"]}
        if scenario=="mixed": content["plan"].append("invented")
        if scenario=="invented": content={"plan":["invented"]}
        if scenario=="extra": content["fact"]="private provider text"
        data=envelope(content,MODELS[1] if scenario=="mismatch" else MODEL)
        if scenario=="incomplete": data["status"]="incomplete"
        return httpx.Response(200,json=data)
    if scenario=="changed": history.assessment["missing"].append("incomplete_run")
    transport=httpx.MockTransport(handler)
    for _ in range(2):
        assert asyncio.run(consume(journal,history,ticket,no_key,transport=transport))==status
    saved=journal.get(ticket)["result"]
    assert len(calls)==int(scenario!="changed") and saved["requests"]==0 and saved["mode"]=="mock"
    assert saved.get("reason")==reason and "private provider text" not in str(saved)
    if scenario not in {"changed","timeout","denied"}:
        assert saved["input_tokens"]==150 and saved["estimated_usd"]>0 and saved["latency_ms"] is not None
    else:
        assert saved["estimated_usd"] is None


def test_web_consent_and_duplicate_protection(tmp_path):
    history=History()
    launches=[]
    journal=ProductJournal(tmp_path/"store",create=True)
    product=Product(journal.root,lambda:False,launches.append)
    url="http://127.0.0.1:18770"
    headers={"X-Dashboard-Client":"dashboard-v1"}
    confirm={**headers,"Origin":url,"X-Network-Action":"approve-one"}
    app=create_app(object(),port=18770,network=history,network_product=product)
    with TestClient(app,base_url=url,client=("127.0.0.1",5555)) as client:
        route=BASE+"/network-ai-approve"
        ref={"id":RUN,"model":MODEL}
        def preview():return client.get(BASE+"/network-ai-preview",params=ref,headers=headers).json()
        info=preview()
        ticket=info["preview"]["ticket"]
        params={**ref,"ticket":ticket}
        assert not info["configured"] and not launches and not journal.recent()
        assert client.post(route,params=params,headers=confirm).status_code==409
        product.configured=lambda:True
        assert client.post(route,params=params,headers=headers).status_code==403
        assert client.post(route,params=params,headers={**confirm,"Origin":"http://other.invalid"}).status_code==403
        assert client.post(route,params=params,headers=confirm,content=b"data").status_code==403
        assert client.post(route,params={**params,"api_key":"reject"},headers=confirm).status_code==400
        assert client.post(route,params={**params,"model":MODELS[1]},headers=confirm).status_code==409
        assert client.post(route,params={**params,"id":"2"*32},headers=confirm).status_code==409
        assert not launches and journal.recent()==[]
        for _ in range(2):
            assert client.post(route,params=params,headers=confirm).json()["status"]=="approved"
        assert preview()["saved"]["status"]=="approved"
        assert client.get(BASE+"/network-ai-result",params={"ticket":ticket},headers=headers).json()["status"]=="approved"
        assert launches==[ticket]


def test_real_archive_reader_on_synthetic_history(tmp_path):
    directory=tmp_path/"history"
    seed(directory)
    reader=SavedHistory(directory)
    with reader.db() as db:
        run=db.execute("SELECT id FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()[0]
        with pytest.raises(sqlite3.OperationalError):
            db.execute("UPDATE runs SET state='unsafe'")
    a,p,options=prepare(reader,run,MODEL)
    assert a["max_requests"]==1 and p["bundle"]["evidence_origin"]=="synthetic_fixture" and options


def test_isolated_http_failure_to_check_selection():
    from reporting import active_network
    from reporting.network_assessment import assess
    from reporting.network_fixture import service
    with service() as url:
        run = dict(version=active_network.VERSION,id=RUN,state="completed",vantage="host",profile="lab",
                   started=active_network.now(),evidence={})
        for key,path in (("target","/down"), ("control","/ok")):
            run["evidence"][key] = active_network.target_result(key,url+path,"loopback",{})
    preview, local, options = build(RUN,assess(run),MODEL)
    assert preview["max_requests"] == 1
    choice = publish(b'{"plan":["P1"]}',local,options)["accepted"][0]
    values = local["bundle"]["facts"]
    assert any(values[ref]["value"]==503 for ref in choice["supporting"])
    assert any(values[ref]["value"]==200 for ref in choice["contrary"])
    assert choice["test"] == "responder_scope" and choice["certainty"] == "possible"


def test_sender_environment_and_ci_boundary(monkeypatch):
    from dashboard import network_product
    launches = []
    monkeypatch.setenv("OPENAI_API_KEY","test-marker")
    monkeypatch.setenv("CI","1")
    monkeypatch.setattr(network_product.subprocess,"Popen",lambda argv,**kw: launches.append((argv,kw)))
    network_product.launch("a"*64)
    args, kw = launches[0]
    assert args[1:]==["-m","dashboard.network_sender","consume","--ticket","a"*64]
    assert not kw.get("shell") and "OPENAI_API_KEY" not in kw["env"] and "CI" in kw["env"]
    with pytest.raises(ValueError,match="disabled"):
        asyncio.run(consume(None,None,"a"*64,no_key))


@pytest.mark.skipif(os.name!="nt",reason="DPAPI is Windows-only")
def test_dpapi_roundtrip_with_disposable_marker(tmp_path):
    from dashboard import network_key
    root=tmp_path/"keys"
    marker="unit-test-marker"
    network_key.save(root,marker)
    assert marker.encode() not in (root/"openai.dpapi").read_bytes()
    assert network_key.load(root)==marker
    network_key.save(root,"replacement-marker")
    assert network_key.load(root)=="replacement-marker"
    (root/"openai.dpapi").write_bytes(b"broken")
    from reporting.provider import ProviderFailure
    with pytest.raises(ProviderFailure,match="key_unavailable"):
        network_key.load(root)
