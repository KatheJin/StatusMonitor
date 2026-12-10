"""Contract and transport tests use disposable state and synthetic observations only."""
import base64
import json
import sqlite3
from uuid import uuid4
import pytest
from desktop import comparison, node_transport
from desktop.engine import DesktopRuns, control
from reporting import observer_gateway as gateway, remote_contract as c, remote_observer as observer
from reporting.active_network import usable_public
from reporting.network_path import STAGES


def config():
    key = bytes.fromhex("0000000b")+b"ssh-ed25519"+bytes.fromhex("00000020")+bytes(32)
    return dict(kind="ssh",label="QA node",address="1.1.1.1",login="observer",key=base64.b64encode(key).decode())


def sample(target,*_,**kwargs):
    now=c.now().isoformat()
    return dict(target=target,zone="external",path="system",method="HEAD",proxy_peer=None,started=now,ended=now,
                outcome="http_ok",status=200,quality="observed",timings=dict.fromkeys(STAGES,1.0),
                dns={"responsibility":"os","outcome":"resolved","elapsed_ms":1})


@pytest.mark.parametrize("url",["http://test.invalid/","https://127.0.0.1/","https://metadata.internal/",
    "https://user@test.invalid/", "https://test.invalid:8443/", "https://test.invalid/a?token=1"])
def test_scope(url):
    with pytest.raises(ValueError):
        gateway.website(url)


def test_setup_pair_and_failures(tmp_path,monkeypatch):
    runs=DesktopRuns(tmp_path/"network.db")
    runs.setup()
    policy=dict(scope="external",targets={"site":"https://site.invalid/"},clock_error_ms=10)
    monkeypatch.setattr(observer,"probe",sample)
    monkeypatch.setattr(comparison,"probe",sample)
    messages=[]
    def fixture(node,request):
        messages.append(request["action"])
        return gateway.dispatch(request,policy,tmp_path/"node.db")
    monkeypatch.setattr(node_transport,"ssh",fixture)
    def cmd(action,v):
        return control({"action":action,"value":json.dumps(v)},runs,{})
    try:
        node,=cmd("saveNode",dict(config(),id=""))["nodes"]
        assert cmd("testNode",node["id"])["connected"]
        selection=dict(url="https://site.invalid",node=node["id"],bound=10,consent=True)
        key=cmd("compareWebsite",selection)["run"]
        runs.pool.submit(lambda:None).result()
        result=runs.report(key)["evidence"]["comparison"]
        assert result["comparison"]["comparison"]=="both_responded" and messages.count("observe")==1
        assert cmd("compareWebsite",selection)["error"]=="cooldown"
        assert cmd("saveNode",dict(node,label="Updated"))["nodes"][0]["label"]=="Updated"
        with pytest.raises(ValueError):
            cmd("compareWebsite",dict(selection,consent=False))
        def finished(url,bound):
            return comparison.run(comparison.Selection(url,node,bound),lambda _:None)
        assert finished("https://site.invalid",None)["comparison"]["comparison"]=="clock_unverified"
        denied=finished("https://other.invalid",None)
        assert denied["status"]=="target_not_approved" and denied["remote"] is None and denied["local"]
        def offline(*args):
            raise OSError("synthetic")
        monkeypatch.setattr(node_transport,"hello",offline)
        assert finished("https://site.invalid",None)["status"]=="node_unavailable"
        assert cmd("deleteNode",node["id"])=={"nodes":[]}
        assert runs.report(key)["evidence"]["comparison"]["node"]=="QA node"
    finally:
        runs.pool.shutdown()


def test_ssm_dispatch_uses_only_fixed_document_and_checks_exact_receipt(monkeypatch):
    node=dict(kind="ssm", id=uuid4().hex,label="mock",region="ap-northeast-1",instance="i-"+8*"1",
              version="3",hash=64*"a",alias="site",profile="observer")
    node_transport.validate(node)
    ticket=c.ticket("site",64*"b",gateway.LOCAL,"ec2-observer","external")
    receipt=dict(version=c.VERSION,evidence_version=c.CONTRACT,observer="ec2-observer",
                 ticket_digest=c.digest(ticket),clock_error_ms=None,sample=sample("site"))
    command="12345678-1234-4321-1234-123456789abc"
    calls=[]
    def aws(_,args):
        calls.append(args)
        if args[0]=="send-command":
            return {"Command":{"CommandId":command}}
        return dict(CommandId=command,InstanceId=node["instance"],DocumentName=node_transport.DOCUMENT,DocumentVersion="3",
                    PluginName="observe",Status="Success",ResponseCode=0,StandardOutputContent=json.dumps(receipt))
    monkeypatch.setattr(node_transport,"aws",aws)
    monkeypatch.setattr(node_transport,"sleep",lambda _:None)
    assert node_transport.dispatch(node,ticket)==receipt
    assert [a[0] for a in calls]==["send-command","get-command-invocation"] and "--document-hash" in calls[0]
    assert not any(usable_public(ip) for ip in ("169.254.169.254","168.63.129.16","127.0.0.1","192.168.1.2"))
