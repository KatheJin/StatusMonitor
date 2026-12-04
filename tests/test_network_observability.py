from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from reporting import network_path as path, path_history
from reporting.correlation import anchors, correlate
from reporting.evidence import Scope, summarize
from reporting.grounded import encoded, packet
from reporting.host import convert
from reporting.host_history import open_writer, stamp
from reporting.openai_provider import body_for
from reporting.rag import retrieve
from reporting.report import build
from reporting.runtime import observation
from reporting.signals import signal

T=datetime(2026,12,4,tzinfo=timezone.utc)
NIC="nic-123456abcdef"
PROC="proc-abcdef123456"


def at(n):
    return T+timedelta(seconds=n)


def plan():
    return dict(version=path.VERSION,monitor=1,revision=2,vantage=path.vantage(),
                endpoints={"target":{"zone":"loopback","url":"http://localhost/a"},
                           "control":{"zone":"loopback","url":"http://127.0.0.2/b"}})


def evidence(code=None,ms=5000):
    scope=Scope(1,2,T,at(60))
    rows=[dict(checked_at=at(45),id=1,status_code=code,is_up=code==200,response_time_ms=ms,
               error_category="connection" if code is None else None,prediction=None)]
    return dict(scope=dict(monitor=1,revision=2,start=T.isoformat(),end=at(60).isoformat(),snapshot_at=at(61).isoformat()),
                **summarize(scope,rows,None),anchors=anchors(scope,rows,None,[]),incidents=dict(overlapping=0,first_20=[]))


def attempt(n,outcome,observed=None):
    status={"http_ok":200,"http_status_error":503}.get(outcome)
    return dict(started=stamp(at(n-.1)),ended=stamp(at(n)),observed=stamp(at(n if observed is None else observed)),
                outcome=outcome,status=status,timings=dict.fromkeys(path.STAGES),adapter=None,reason=None if outcome else "unavailable")


def write(pathname, entries):
    conf=plan()
    with closing(path.archive(pathname,conf,path.validate_plan(conf))) as db:
        for role,row in entries:
            path.save(db,role,row)


@pytest.mark.parametrize("url", ["ftp://localhost/a","http://user:pw@localhost/x","http://localhost/?token=x",
                                "http://localhost/a#b","http://localhost:0/","http://localhost/{1,2}",
                                "http://localhost/a\nb","http://outside.invalid/"])
def test_config_prevents_unapproved_or_unbounded_scope(url):
    conf=plan()
    conf["endpoints"]["target"]["url"]=url
    with pytest.raises(ValueError):
        path.validate_plan(conf)


def test_cli_preview_and_invalid_approval_have_no_side_effect(tmp_path,monkeypatch,capsys):
    cfg=tmp_path/"config"
    cfg.write_text(json.dumps(plan()))
    archive=tmp_path/"archive"
    monkeypatch.setattr(path,"measure",lambda *a:pytest.fail("Network request"))
    assert path.main(["--config",str(cfg),"--preview"])==0
    assert json.loads(capsys.readouterr().out)["requests"]==0
    with pytest.raises(SystemExit):
        path.main(["--config",str(cfg),"--approve-config","wrong","--history",str(archive)])
    assert not archive.exists()
    conf=plan()
    conf["endpoints"]["control"]=conf["endpoints"]["target"]
    with pytest.raises(ValueError):
        path.validate_plan(conf)


def test_single_transfer_phase_math_and_unknowns():
    raw=b"200|.010|.040|.090|.091|.191|.192|127.0.0.1|127.0.0.1"
    outcome,status,ms,_=path.interpret("https://fixture.invalid",0,raw)
    assert (outcome,status)==("http_ok",200)
    assert ms==dict(dns_ms=10,tcp_ms=30,tls_ms=50,first_byte_ms=100,elapsed_ms=192)
    assert path.interpret("https://127.0.0.1",0,raw)[2]["dns_ms"] is None
    for rc,outcome in ((6,"dns_failure"),(7,"tcp_failure"),(28,"request_timeout"),(35,"tls_failure"),(60,"tls_failure"),(77,None)):
        kind,status,ms,_=path.interpret("https://fixture.invalid",rc,b"000|0|0|0|0|0|1||")
        assert (kind,status)==(outcome,None) and all(ms[k] is None for k in path.STAGES[:-1])
    with pytest.raises(ValueError):
        path.interpret("http://localhost",0,raw.replace(b".010",b"nan"))


def test_split_dns_does_not_confirm_external_reachability(monkeypatch):
    from subprocess import CompletedProcess
    monkeypatch.setattr(path.shutil, "which", lambda _: "fixture-client")
    raw = b"200|.001|.002|0|.002|.004|.005|127.0.0.1|10.0.1.2"
    monkeypatch.setattr(path.subprocess, "run", lambda *a, **kw: CompletedProcess([], 0, raw))
    row = path.measure({"url":"http://fixture.invalid/health_check", "zone":"external"})
    assert row["outcome"] is None and row["reason"] == "scope_mismatch"
    assert row["status"] is None and all(v is None for v in row["timings"].values())


def test_plan_identity_and_host_archive_protection(tmp_path):
    p=tmp_path/"history"
    with closing(open_writer(p)):
        pass
    conf=plan()
    with pytest.raises(ValueError):
        path.archive(p,conf,path.validate_plan(conf))
    p=tmp_path/"path"
    write(p,[("target",attempt(40,"http_ok"))])
    conf["endpoints"]["target"]["url"]="http://localhost/new"
    with pytest.raises(ValueError):
        path.archive(p,conf,path.validate_plan(conf))
    bad=evidence()
    bad["scope"]["revision"]=3
    with pytest.raises(ValueError):
        path_history.read_paths(p,bad)
    with closing(sqlite3.connect(p)) as db:
        contents=str(db.execute("SELECT * FROM config").fetchall())+str(db.execute("SELECT record FROM attempts").fetchall())
        assert "localhost" not in contents and "127.0.0.1" not in contents


@pytest.mark.parametrize("failure,mechanism", [("dns_failure","observer_lookup_failure"),("tcp_failure","observer_connect_failure"),
                                               ("tls_failure","observer_tls_failure")])
@pytest.mark.parametrize("control_result",["http_ok","tcp_failure"])
def test_join_roles_then_rag_phase_with_local_only_facts(tmp_path,failure,mechanism,control_result,monkeypatch):
    from reporting.retrieval import Index
    index=Index.load(today=T.date())
    monkeypatch.setattr(Index,"load",lambda:index)
    p=tmp_path/"path"
    write(p,[("target",attempt(40,failure)),("control",attempt(39,control_result)),
             ("target",attempt(46,"http_ok")),("control",attempt(44,"http_ok",observed=62))])
    e=evidence()
    signals,meta=path_history.read_paths(p,e)
    report=build(e,observation(at(61)),signals)
    event=report["correlation"]["timeline"][0]
    assert "insufficient" not in {c["code"] for c in event["candidates"]}
    h=next(c for c in event["candidates"] if c["code"]=="target_path")
    assert len(h["supporting"])==(3 if control_result=="http_ok" else 2)
    assert len(h["contradictory"])==int(control_result!="http_ok")
    assert meta["endpoints"]["target"]["counts"]=={failure:1,"http_ok":1}
    assert len(meta["endpoints"]["control"]["counts"])==1
    bundle=packet(report).data
    choices=[v for v in retrieve(bundle).choices.values() if v["hypothesis"]=="H1"]
    assert [v["mechanism"] for v in choices]==[mechanism]
    assert choices[0]["knowledge"]=="K-TRANSPORT@1#phases"
    with pytest.raises(ValueError):
        body_for(encoded(bundle),"gpt-test")


def test_late_stale_unknown_and_different_routes_do_not_fill_an_event(tmp_path):
    p=tmp_path/"path"
    write(p,[("target",attempt(10,"dns_failure")),("target",attempt(43,None)),("control",attempt(47,"http_ok"))])
    e=evidence()
    signals,_=path_history.read_paths(p,e)
    event=correlate(e,signals)["timeline"][0]
    assert [c["code"] for c in event["candidates"]]==["insufficient"] and event["excluded"]
    def results(a,b):
        return path_history.comparisons([dict(status="loaded",endpoints={"target":{"latest":a},"control":{"latest":b}})])
    a={**attempt(35,"dns_failure"),"zone":"external","evidence_id":"E1"}
    b={**attempt(33,"http_ok"),"zone":"external","evidence_id":"E2"}
    assert results(a,b)[0]["code"]=="target_failed_control_ok"
    different=[dict(status="loaded",endpoints={"target":{"latest":a}}),
               dict(status="loaded",endpoints={"target":{"latest":{**b,"zone":"docker"}}})]
    assert [f["code"] for f in path_history.comparisons(different)]==["local_ok_external_attempt_failed"]
    assert not results(a,{**b,"ended":stamp(at(50))})


def native(n,key,total):
    s=stamp(at(n))
    return dict(cpu_at=s,memory_at=s,disk_at=s,process_at=s,cpu=90,memory=100,physical_adapters=1,
                tick=n*100,freq=100,disk_read=100,disk_write=100,read_ticks=10,write_ticks=20,read_ops=n,write_ops=n,
                disk_queue=0,process=dict(key=key,cpu=total*10000000,write=total*1000,read=total*500),
                nics=[dict(key=NIC,at=s,rx=0,tx=0,link_up=1,rx_capacity=1000,tx_capacity=1000,
                           rx_discards=total,tx_discards=0,rx_errors=None,tx_errors=0)])


def test_process_and_interface_deltas_gaps_exits_and_reuse():
    def metrics(a,b):
        packet={"power":[],"power_status":"ok","observed":b["disk_at"],"samples":[b]}
        return {r.metric:r for r in convert(packet,5,a,process_key=PROC)}
    a=native(1,PROC,2)
    b=native(6,PROC,6)
    v=metrics(a,b)
    assert v["process_cpu"].value==pytest.approx(80)
    assert v["process_write"].value==800 and v["rx_discards"].value==.8
    assert v["rx_discard_total"].value==6 and v["tx_error_total"].value==0
    assert v["disk_read_ops"].value==5 and v["disk_queue"].value==0
    assert v["rx_errors"].quality=="missing" and v["tx_errors"].value==0
    assert metrics(b,native(7,PROC,1))["process_read"].quality=="reset"
    assert metrics(a,native(51,PROC,3))["rx_discards"].quality=="stale"
    assert metrics(a,{**b,"process":None})["process_cpu"].reason=="process_unavailable"
    assert metrics(a,native(6,"proc-123456abcdef",8))["process_cpu"].reason=="process_changed"
    for field in ("process", "nics"):
        prev = a[field][0] if field == "nics" else a[field]
        curr = b[field][0] if field == "nics" else b[field]
        prev["monotonic_s"], curr["monotonic_s"] = 10, 25
    changed = metrics(a, b)
    assert changed["rx_discards"].reason == changed["process_cpu"].reason == "clock_discontinuity"


def test_resource_temporal_alignment_and_unknown_gap():
    v=[signal("cpu","host",at(44),at(44),90),signal("process_cpu",PROC,at(44),at(44),95,3),
       signal("rx_discards",NIC,at(44),at(44),3,3)]
    hot=correlate(evidence(200,721),v,"external",NIC)
    pairs={c["code"]:c["supporting"] for c in hot["timeline"][0]["candidates"]}
    assert v[1].id in pairs["host_contention"] and v[2].id in pairs["network_contention"]
    assert not correlate(evidence(200,20),v,"external",NIC)["timeline"]
    assert not any(c["code"]=="network_contention" for c in correlate(evidence(200,721),v)["timeline"][0]["candidates"])
    scope=Scope(1,2,T,at(300))
    e={"scope":{"start":T.isoformat(),"end":at(300).isoformat(),"snapshot_at":at(301).isoformat()},
       "anchors":anchors(scope,[],None,[])}
    gap=correlate(e,[])["timeline"][0]
    assert gap["candidates"][0]["alignment"]=="event_only"
    boot=signal("unclean_boot","host",at(100),at(101),1)
    assert boot.id in correlate(e,[boot])["timeline"][0]["candidates"][0]["supporting"]


def test_http_method_mismatch_cannot_confirm_a_503(tmp_path):
    p=tmp_path/"path"
    write(p,[("target",{**attempt(44,"http_status_error"),"status":405}),("control",attempt(42,"http_ok"))])
    e=evidence(503)
    sigs,_=path_history.read_paths(p,e)
    h=correlate(e,sigs)["timeline"][0]["candidates"][0]
    assert [s.metric for s in sigs if s.id in h["supporting"]]==["control_probe_result"]


def test_reporting_entry_point_and_unavailable_archive(tmp_path,monkeypatch,capsys):
    from reporting import __main__ as cli
    from reporting.retrieval import Index
    index=Index.load(today=T.date())
    monkeypatch.setattr(Index,"load",lambda:index)
    p=tmp_path/"path"
    write(p,[("target",attempt(42,"tls_failure")),("control",attempt(41,"http_ok"))])
    monkeypatch.setattr(cli,"collect",lambda _:evidence())
    args=["--monitor","1","--revision","2","--start",T.isoformat(),"--end",at(60).isoformat(),
          "--format","json","--no-host-history","--path-history",str(p),"--lang","en-US"]
    assert cli.main(args+["--provider","mock","--rag"])==0
    report=json.loads(capsys.readouterr().out)
    corr=report["correlation"]
    h=report["grounded_diagnosis"]["differential"]["rows"][0]["first"]
    assert h["mechanism"]=="observer_tls_failure" and h["status"]=="untested"
    assert corr["path_comparisons"][0]["code"]=="target_failed_control_ok"
    assert "external_requests" in report["diagnostic_run"] and report["diagnostic_run"]["external_requests"]==0
    p.rename(tmp_path/"moved")
    assert cli.main(args)==0
    report=json.loads(capsys.readouterr().out)
    assert report["correlation"]["path_archives"][0]["status"]=="unavailable_or_scope_mismatch"
    assert not p.exists()


def test_private_archive_invalid_outcome_fails_closed(tmp_path):
    p=tmp_path/"path"
    write(p,[("target",{**attempt(40,"http_ok"),"status":503})])
    with pytest.raises(ValueError):
        path_history.read_paths(p,evidence())


def test_path_only_comparison_resolves_during_healthy_monitoring(tmp_path):
    db = tmp_path / "paths"
    write(db, [("target", attempt(40, "tcp_failure")), ("control", attempt(41, "http_ok"))])
    healthy = evidence(200, 10)
    samples, archive = path_history.read_paths(db, healthy)
    corr = correlate(healthy, samples)
    assert not corr["timeline"]
    finding, = path_history.comparisons([archive])
    assert all(corr["evidence"][ref]["source"] == "network_probe" for ref in finding["evidence"])
    missing = packet(build(healthy, observation(at(61)), samples)).data["missing"]
    assert "network_samples" not in missing and "external_unobserved" in missing
    external = signal("target_probe_result", "windows-external-123456abcdef", at(40), at(40), 3)
    missing = packet(build(healthy, observation(at(61)), [external])).data["missing"]
    assert "external_unobserved" not in missing
