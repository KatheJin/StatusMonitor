from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
import json
from pathlib import Path
import re
from threading import Event

import pytest

from dashboard.network_reference import STUDY_VERSION, load_references
from reporting import remote_contract as c, remote_observer as node
from reporting.host_history import stamp
from reporting.network_path import STAGES

LAB = Path(__file__).resolve().parents[1] / "deploy" / "remote-observer"


@pytest.fixture
def policy():
    return node.policy_from(LAB / "lab-policy.json")


@pytest.fixture
def plan(policy):
    return c.ticket("healthy", node.target_digest(policy, "healthy"), "local", "remote", "lab")


def result():
    return dict(started=stamp(c.now()), ended=stamp(c.now()), outcome="http_ok", reason=None,
                status=200, timings={k: (None if k == "tls_ms" else 1.) for k in STAGES})


@pytest.fixture
def observed(policy, plan, tmp_path, monkeypatch):
    monkeypatch.setattr(node.network_path, "vantage", lambda: "docker")
    monkeypatch.setattr(node.network_path, "measure", lambda _: result())
    return [node.observe(policy, plan, name, tmp_path / name) for name in ("local", "remote")]


def test_pair_contract_and_missing_receipt(plan, observed):
    a, b = observed
    pair = c.compare(plan, a, b)
    assert (pair["comparison"], pair["scope"], pair["root_cause"]) == ("both_responded", "lab", "unknown")
    assert pair["evidence"]["remote"]["id"] == plan["id"] + "/remote"
    assert c.compare(plan, a)["comparison"] == c.compare(plan, remote=b)["comparison"] == "missing_observer"
    assert "path-fixture" not in json.dumps(pair)


@pytest.mark.parametrize("mode,expected", [
    ("both", "both_responded"), ("missing_local", "missing_observer"),
    ("missing_remote", "missing_observer"), ("clock", "clock_unverified"),
    ("late", "time_unaligned"), ("no_measurement", "insufficient_evidence"),
    ("split", "different_observations"),
])
def test_dashboard_compares_only_matched_lab_receipts(mode, expected, plan, observed, tmp_path):
    local, remote = observed
    if mode == "missing_local":
        local = None
    elif mode == "missing_remote":
        remote = None
    elif mode == "clock":
        remote["clock_error_ms"] = None
    elif mode == "late":
        remote["sample"]["started"] = remote["sample"]["ended"] = stamp(c.instant(local["sample"]["ended"])+timedelta(seconds=6))
    elif mode == "no_measurement":
        remote["sample"].update(outcome="unavailable", quality="missing", status=None)
    elif mode == "split":
        local["sample"].update(outcome="tcp_failure", status=None)
    case = dict(ticket=plan, local=local, remote=remote)
    file = tmp_path / "trial.json"
    file.write_text(json.dumps(dict(version=STUDY_VERSION, cases=[case])))
    result = load_references(study=file)
    assert result["pilot"] == {"state": "not_configured"}
    card, = result["study"]["cases"]
    assert card["comparison"] == expected
    assert (card["local"] is None) == (local is None)
    assert (card["remote"] is None) == (remote is None)
    assert plan["id"] not in json.dumps(card)


def test_dashboard_rejects_unusable_and_cross_ticket_references(plan, observed, tmp_path):
    file = tmp_path / "trial.json"
    other = c.ticket("healthy", plan["target_digest"], "local", "remote", "lab")
    file.write_text(json.dumps(dict(version=STUDY_VERSION, cases=[
        dict(ticket=other, local=observed[0], remote=observed[1])])))
    assert load_references(tmp_path / "missing", file) == {
        "pilot": {"state": "unavailable"}, "study": {"state": "unavailable"}, "pair": {"state": "not_configured"}}


def test_expired_ticket_still_reviews_its_original_slots(policy, plan, observed, tmp_path, monkeypatch):
    local, remote = observed
    expired = c.instant(plan["issued"]) + c.TTL
    monkeypatch.setattr(c, "now", lambda: expired)
    monkeypatch.setattr(node.network_path, "measure", lambda *_: pytest.fail("Unexpected transfer"))
    with pytest.raises(ValueError, match="expired"):
        node.observe(policy, plan, "remote", tmp_path / "remote")
    study = tmp_path / "review.json"
    cases = [dict(ticket=plan, local=local, remote=slot) for slot in (None, remote)]
    original = json.dumps(dict(version=STUDY_VERSION, cases=cases)).encode()
    study.write_bytes(original)
    withheld, complete = load_references(study=study)["study"]["cases"]
    assert withheld["local"] == complete["local"]
    assert (withheld["comparison"], complete["comparison"]) == ("missing_observer", "both_responded")
    assert study.read_bytes() == original


@pytest.mark.parametrize("alter", ["id", "observer", "target", "scope", "method", "status", "extra",
                                   "timing", "future", "direction", "quality", "dns", "late"])
def test_damaged_or_cross_event_receipts_rejected(plan, observed, alter):
    a,b = observed
    s = b["sample"]
    if alter == "id": b["ticket_digest"] = "f"*64
    elif alter == "observer": b["observer"] = "local"
    elif alter == "target": s["target"] = "other"
    elif alter == "scope": s["zone"] = "external"
    elif alter == "method": s["method"] = "GET"
    elif alter == "status": s["status"] = 503
    elif alter == "extra": s["headers"] = {}
    elif alter == "timing": s["timings"]["tcp_ms"] = float("nan")
    elif alter == "future": s["ended"] = stamp(c.now()+timedelta(minutes=2))
    elif alter == "direction": s["ended"] = stamp(c.instant(s["started"])-timedelta(seconds=1))
    elif alter == "quality": s["quality"] = "missing"
    elif alter == "dns": s["dns"]["responsibility"] = "proxy"
    elif alter == "late": s["started"] = s["ended"] = stamp(c.instant(plan["issued"])-timedelta(seconds=1))
    with pytest.raises(ValueError):
        c.compare(plan,a,b)


def test_unknown_clock_separated_time_and_missing_measurement(plan, observed):
    a,b = observed
    b["clock_error_ms"] = None
    assert c.compare(plan,a,b)["comparison"] == "clock_unverified"
    b["clock_error_ms"] = 3000
    b["sample"]["started"] = b["sample"]["ended"] = stamp(c.instant(a["sample"]["ended"])+timedelta(seconds=3))
    assert c.compare(plan,a,b)["comparison"] == "time_unaligned"
    b["clock_error_ms"] = 1
    b["sample"].update(status=None, outcome="unavailable", quality="missing")
    assert c.compare(plan,a,b)["comparison"] == "insufficient_evidence"


def test_reserve_before_io_and_replay_after_restart(policy,plan,tmp_path,monkeypatch):
    entered, release = Event(), Event()
    calls=[]
    def measure(endpoint):
        calls.append(endpoint)
        entered.set()
        assert release.wait(3)
        return result()
    monkeypatch.setattr(node.network_path,"measure",measure)
    monkeypatch.setattr(node.network_path,"vantage",lambda:"docker")
    args=(policy,plan,"local",tmp_path/"state.db")
    with ThreadPoolExecutor(max_workers=1) as pool:
        future=pool.submit(node.observe,*args)
        assert entered.wait(3)
        try:
            with pytest.raises(ValueError):
                node.observe(*args)
        finally:
            release.set()
        receipt=future.result()
    assert node.observe(*args)==receipt and len(calls)==1
    with pytest.raises(node.ReservationError, match="ticket_conflict"):
        node.observe(policy, {**plan,"remote":"other"}, *args[2:])


def test_crash_keeps_uncertain_reservation(policy,plan,tmp_path,monkeypatch):
    monkeypatch.setattr(node.network_path,"vantage",lambda:"docker")
    def crash(_):
        raise OSError("after dispatch")
    monkeypatch.setattr(node.network_path,"measure",crash)
    args=(policy,plan,"remote",tmp_path/"state")
    with pytest.raises(OSError):
        node.observe(*args)
    monkeypatch.setattr(node.network_path,"measure",lambda _:pytest.fail("Unexpected second transfer"))
    with pytest.raises(node.ReservationError, match="receipt_unconfirmed"):
        node.observe(*args)


@pytest.mark.parametrize("change", ["url","target","digest","expired","future","third_node","same_node","zone"])
def test_bad_tickets_do_not_create_ledger(policy,plan,tmp_path,change):
    observer="local"
    if change=="url": plan["url"]="https://never.example/"
    if change=="target": plan["target"]="missing"
    if change=="digest": plan["target_digest"]="0"*64
    if change=="expired": plan["issued"]=stamp(c.now()-timedelta(minutes=3))
    if change=="future": plan["issued"]=stamp(c.now()+timedelta(minutes=1))
    if change=="third_node": observer="unlisted"
    if change=="same_node": plan["remote"]=plan["local"]
    if change=="zone": plan["scope"]="external"
    with pytest.raises(ValueError):
        node.observe(policy,plan,observer,tmp_path/"state")
    assert not (tmp_path/"state").exists()


@pytest.mark.parametrize("url", ["http://host.example/","https://127.0.0.1/","https://169.254.169.254/",
                                 "https://user:pass@target.example/","https://host.example/?secret",
                                 "https://host.example:80/","https://internal.localhost/"])
def test_invalid_public_catalogs(tmp_path,url):
    p=tmp_path/"policy.json"
    p.write_text(json.dumps(dict(version=c.VERSION,scope="external",targets={"x":url},clock_error_ms=None)))
    with pytest.raises(ValueError):
        node.policy_from(p)


def test_public_path_disabled_and_alias_resolution_mocked(tmp_path,monkeypatch):
    p=dict(version=c.VERSION,scope="external",clock_error_ms=None,targets={"owned":"https://health.example/ok"})
    plan=c.ticket("owned",node.target_digest(p,"owned"),"local","remote","external")
    args=(p,plan,"remote",tmp_path/"state")
    with pytest.raises(ValueError):
        node.observe(*args)
    from reporting import active_network as net
    calls=[]
    def private_answer(name):
        calls.append(name)
        return dict(outcome="resolved",address="169.254.169.254",elapsed_ms=1)
    monkeypatch.setattr(net,"resolve_a",private_answer)
    monkeypatch.setattr(node.network_path,"measure",lambda *a,**kw:pytest.fail("Ineligible DNS answer"))
    s=node.observe(*args,allow_external=True)["sample"]
    assert calls==["health.example."] and s["target"]=="owned" and s["outcome"]=="scope_mismatch"
    assert s["status"] is None and s["quality"]=="skipped"


def test_public_positive_uses_one_mock_lookup_and_one_pinned_head(tmp_path,monkeypatch):
    from reporting import active_network as net
    p=dict(scope="external",clock_error_ms=None,targets={"service":"https://service.example/health"})
    plan=c.ticket("service",node.target_digest(p,"service"),"local","ec2-observer","external")
    calls=[]
    def resolve(name):
        calls.append(name)
        return dict(outcome="resolved",address="1.1.1.1",elapsed_ms=2)
    def measure(endpoint, *, resolved_ipv4):
        calls.append((endpoint["url"],resolved_ipv4))
        return result()
    monkeypatch.setattr(net,"resolve_a",resolve)
    monkeypatch.setattr(node.network_path,"measure",measure)
    args=(p,plan,"ec2-observer",tmp_path/"state")
    first=node.observe(*args,allow_external=True)
    assert node.observe(*args,allow_external=True)==first
    assert calls==["service.example.",("https://service.example/health","1.1.1.1")]
    assert first["sample"]["target"]=="service" and first["sample"]["status"]==200
    assert "service.example" not in json.dumps(first)


def test_per_node_limit_survives_process_boundaries(policy,tmp_path,monkeypatch):
    monkeypatch.setattr(node.network_path,"vantage",lambda:"docker")
    monkeypatch.setattr(node.network_path,"measure",lambda _:result())
    def run():
        plan=c.ticket("healthy",node.target_digest(policy,"healthy"),"local","remote","lab")
        return node.observe(policy,plan,"remote",tmp_path/"state")
    for _ in range(6):
        assert run()["sample"]["status"]==200
    with pytest.raises(ValueError,match="limited"):
        run()


@pytest.mark.parametrize("template", ["ssm-document.json", "ssm-guarded.json"])
def test_offline_ssm_receipt_provenance_and_template(plan,observed,template):
    doc=json.loads((LAB/template).read_text())
    param=doc["parameters"]["Ticket"]
    assert param["interpolationType"]=="ENV_VAR" and re.fullmatch(param["allowedPattern"],json.dumps(plan))
    assert "{{" not in str(doc["mainSteps"])
    cmd="a0000000-0000-0000-0000-000000000000"
    instance="i-"+"1"*17
    record=dict(CommandId=cmd,InstanceId=instance,DocumentName="StatusMonitor-ObserveOnce",
                DocumentVersion="3",PluginName=doc["mainSteps"][0]["name"],ResponseCode=0,Status="Success",
                StandardOutputContent=json.dumps(observed[1]))
    assert node.import_invocation(plan,record,cmd,instance,"3")==observed[1]
    for key,value in (("DocumentName","other"),("DocumentVersion","$LATEST"),("InstanceId","other"),
                      ("CommandId","other"),("Status","TimedOut"),("PluginName","other"),("ResponseCode",-1),
                      ("ResponseCode",False),("StandardOutputContent",json.dumps(observed[0]))):
        with pytest.raises(ValueError):
            node.import_invocation(plan,{**record,key:value},cmd,instance,"3")


def test_bounded_json_and_safe_cli_error(tmp_path,capsys):
    for raw in (b'{"duplicate":1,"duplicate":2}',b" "*8193):
        with pytest.raises(ValueError):
            c.read_json(BytesIO(raw))
    path=tmp_path/"ticket"
    path.write_text('{"private":"sensitive diagnostic text"}')
    assert node.main(["compare","--ticket",str(path)])==2
    assert json.loads(capsys.readouterr().out)==dict(version=c.VERSION,error="invalid_or_unavailable",retry=False)
