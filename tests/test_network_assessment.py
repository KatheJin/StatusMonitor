"""Deterministic rule fixtures and actual loopback acceptance. No DNS/public transfer."""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path
import socket

import pytest

from dashboard.network_runs import sessions
from reporting import active_network as net
from reporting.network_assessment import assess
from reporting.network_fixture import service


def example(i=10, ms=120):
    start = datetime(2026,1,1,tzinfo=timezone.utc) + timedelta(minutes=2*i)
    end = (start + timedelta(seconds=1)).isoformat()
    raw = {}
    for key, target in (("target","one.one.one.one"),("control","dns.google")):
        raw[key] = dict(target=target, method="HEAD", zone="external", started=start.isoformat(), ended=end,
                        observed_utc=end,outcome="http_ok", status=200, quality="observed",
                        timings={"elapsed_ms":ms,"tcp_ms":5},peer_matches_pin=True,
                        route_check=dict(selected_index=4, resolved_ipv4="1.1.1.1" if key=="target" else "8.8.8.8",
                                         result="route_observed",checked_utc=start.isoformat()))
    raw["dns"] = dict(targets={raw[k]["target"]:dict(outcome="resolved",elapsed_ms=2,observed_utc=end)
                               for k in ("target","control")})
    raw["icmp"] = dict(scope="gateway",quality="ok",attempts=3,replies=3,observed_utc=end)
    raw["resources"] = dict(observed_utc=end,readings={"cpu":dict(quality="ok",unit="%",value=24,event_at=end)})
    return dict(id=f"{i+100000:032x}",version=net.VERSION,state="completed",started=start.isoformat(),
                vantage="synthetic",profile="internet-once",evidence=raw)


def seed(directory):
    """Create a new browser-only owner-private fixture archive, with explicit synthetic provenance."""
    assert not Path(directory).exists()
    rows = [example(i,ms) for i,ms in enumerate((105,110,115,120,125,360))]
    rows[-1]["evidence"]["control"].update(outcome="http_status_error", status=503)
    with sessions(directory,"lab") as runs, runs.db() as db:
        for r in rows:
            for k,s in r["evidence"].items():
                s["evidence_id"] = r["id"]+"/"+k
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",(r["id"],r["profile"],r["vantage"],r["started"],
                       datetime.fromisoformat(r["started"]).timestamp(),r["state"],json.dumps(r["evidence"])))


@pytest.mark.parametrize(("outcome","quality","status","rule"), [
    ("http_status_error","observed",503,"http_issue"), ("tcp_failure","observed",None,"tcp_issue"),
    ("tls_failure","observed",None,"tls_issue"), ("request_timeout","observed",None,"timeout_issue"),
    ("resolver_timeout","skipped",None,"dns_issue"), ("source_bind_failed","missing",None,"path_unverified"),
    ("proxy_rejected","observed",None,"proxy_issue"),
])
def test_failure_with_successful_control(outcome,quality,status,rule):
    run = example()
    run["evidence"]["target"].update(outcome=outcome,quality=quality,status=status)
    if rule=="dns_issue":
        run["evidence"]["dns"]["targets"]["one.one.one.one"].update(outcome=outcome)
    result = assess(run)
    f, = result["findings"]
    assert f["rule"]==rule and f["contrary"]==[run["id"]+"/control"]
    assert set(f["supporting"] + f["contrary"]) <= result["evidence"].keys()
    assert result["root_cause"]=="unknown" and result["baselines"][0]["n"]==0


def test_history_is_past_only_robust_and_scoped():
    now = example(ms=400)
    prior = [example(i,ms) for i,ms in enumerate((95,100,100,105,990))]
    irrelevant = [example(11),example(-30000),deepcopy(now)]
    for key,value in (("vantage","docker"),("profile","vpn-once"),("state","interrupted")):
        r=example(7); r[key]=value; irrelevant.append(r)
    for key,value in (("target","other"),("zone","loopback"),("method","GET"),("ended",now["started"]),
                      ("quality","missing"),("outcome","http_status_error"),("peer_matches_pin",False)):
        r=example(7); r["evidence"]["target"][key]=value; irrelevant.append(r)
    for key,value in (("selected_index",55),("resolved_ipv4","1.0.0.1")):
        r=example(7); r["evidence"]["target"]["route_check"][key]=value; irrelevant.append(r)
    b=assess(now,prior+irrelevant+[prior[0]])["baselines"][0]
    assert (b["state"],b["n"],b["median_ms"],b["mad_ms"],b["limit_ms"])==("latency_rise",5,100,5,150)
    assert b["first"]==prior[0]["evidence"]["target"]["ended"] and len(set(b["refs"]))==5
    assert assess(now,prior[:4])["baselines"][0]["state"]=="baseline_insufficient"
    assert assess(example(ms=150),prior)["baselines"][0]["state"]=="within_reference"


def test_resource_pressure_secondary_adapter_and_missing_evidence():
    run = example()
    host=run["evidence"]["resources"]
    host["readings"]["cpu"]["value"]=92
    host["observations"]=[dict(code="link_down",scope="secondary")]
    run["evidence"]["route"]=dict(quality="ok",physical_adapter="primary")
    result=assess(run)
    assert [f["rule"] for f in result["findings"]]==["host_pressure"]
    assert "adapter_path_unlinked" in result["missing"]
    for update in (dict(quality="reset"),dict(unit="B/s"),dict(event_at="2021-01-01T00:00:00Z")):
        copy=deepcopy(run); copy["evidence"]["resources"]["readings"]["cpu"].update(update)
        assert assess(copy)["layers"]["host"]=="missing"
    host["observations"][0]["scope"]="primary"
    assert assess(run)["layers"]["interface"]=="interface_signal"
    run.update(state="incomplete",evidence={})
    result=assess(run)
    assert result["summary"]=="insufficient" and "incomplete_run" in result["missing"]


def test_gateway_silence_with_http_success_and_common_failures():
    run=example()
    run["evidence"]["icmp"]["replies"]=0
    f,=assess(run)["findings"]
    assert f["rule"]=="echo_incomplete" and len(f["contrary"])==2
    for key in ("target","control"):
        run["evidence"][key].update(outcome="tcp_failure",status=None)
    assert assess(run)["summary"]=="multiple_failures"


def test_conflicting_dns_and_http_cannot_be_a_baseline_or_confirm_a_failure():
    run=example()
    run["evidence"]["dns"]["targets"]["one.one.one.one"]["outcome"]="name_not_found"
    result=assess(run)
    assert result["summary"]=="evidence_conflict"
    assert run["id"]+"/target#dns" in result["findings"][0]["contrary"]
    assert assess(example(11), [run])["baselines"][0]["n"]==0


def test_stale_gateway_and_interface_are_not_current_path_evidence():
    run=example()
    run["profile"]="gateway"
    run["evidence"]["route"]={"physical_adapter":"primary"}
    run["evidence"]["icmp"].update(observed_utc="2025-01-01T00:00:00Z", replies=0)
    run["evidence"]["resources"].update(observed_utc="2025-01-01T00:00:00Z",
        observations=[dict(scope="primary",code="link_down")])
    result=assess(run)
    assert not result["findings"] and result["summary"]=="gateway_unknown"


def test_proxy_pair_and_weak_scope():
    r=example(); r["profile"]="path-once/system+http"
    good=r["evidence"].pop("target"); bad=r["evidence"].pop("control")
    good.update(path="system"); bad.update(target=good["target"],path="http",outcome="proxy_rejected",status=None)
    r["evidence"].update(system=dict(samples=[good]),http=dict(samples=[bad]))
    result=assess(r)
    assert result["summary"]=="paths_differ" and result["findings"][0]["contrary"]==[r["id"]+"/system#samples/0"]
    bad["ended"]="2026-01-02T00:00:00Z"
    stale=assess(r)
    assert not stale["findings"] and stale["summary"]=="insufficient"


def test_live_loopback_two_statuses_and_refusal():
    run=example()
    run.update(vantage="host",profile="lab",evidence={},started=net.now())
    with service() as url, socket.socket() as closed:
        closed.bind(("127.0.0.1",0))
        for name,endpoint in (("control",url),("target",url+"/down")):
            run["evidence"][name]=net.target_result(name,endpoint,"loopback",{})
        result=assess(run)
        assert result["summary"]=="scoped_failure" and result["findings"][0]["rule"]=="http_issue"
        run["evidence"]["target"]=net.target_result("target",f"http://127.0.0.1:{closed.getsockname()[1]}","loopback",{})
        assert assess(run)["findings"][0]["rule"]=="tcp_issue"
