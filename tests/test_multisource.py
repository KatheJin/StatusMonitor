import asyncio
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json

import httpx
import pytest

from reporting import __main__ as cli, runtime
from reporting.correlation import anchors, correlate, MAX_EVENTS
from reporting.evidence import Scope, summarize
from reporting.host import convert, counter_delta
from reporting.narrative import explain, NarrativeMock, request
from reporting.provider import Config, Reply
from reporting.report import build, render
from reporting.signals import decode, read_capture, signal, VERSION, write_capture

T = datetime(2025,1,1,tzinfo=timezone.utc)
NIC = "nic-123456abcdef"


def ts(s):
    return T + timedelta(seconds=s)


def obs(name, component, s, value, **kwargs):
    if name in {"rx","tx","read_latency","write_latency","disk_read","disk_write"}:
        kwargs.setdefault("interval",1)
    return signal(name,component,ts(s),ts(kwargs.pop("observed",s)),value,**kwargs)


def row(i=1,s=30,ms=900,code=200,prediction=None):
    return dict(id=i,checked_at=ts(s),status_code=code,is_up=code==200,response_time_ms=ms,
                error_category="timeout" if code is None else None,prediction=prediction)


def db(rows=None, end=60, incidents=()):
    rows=[row()] if rows is None else rows
    scope=Scope(7,2,T,ts(end))
    auth={"first_id":1,"last_id":None}
    return dict(scope=dict(monitor=7,revision=2,start=T.isoformat(),end=ts(end).isoformat(),snapshot_at=ts(end+5).isoformat()),
                **summarize(scope,rows,auth),incidents={"first_20":[],"overlapping":len(incidents)},
                anchors=anchors(scope,rows,auth,incidents))


def corr(rows=None, signals=(), route="unknown", adapter=None):
    return correlate(db(rows),signals,route,adapter)


def candidates(c):
    return [k for e in c["timeline"] for k in e["candidates"]]


@pytest.mark.parametrize("current,previous,dt,want",[
    (10,10,3,(0,"ok",None)), (10,None,2,(None,"missing","no_previous")),
    (None,10,2,(None,"missing","unavailable")), (9,10,2,(None,"reset","counter_decreased")),
    (100,10,12,(None,"stale","long_gap")), (100,10,0,(None,"stale","long_gap"))])
def test_delta(current,previous,dt,want):
    assert counter_delta(current,previous,dt,8)==want


def native(s, tick=1000, delta=0):
    at=ts(s).isoformat()
    return dict(cpu_at=at,memory_at=at,disk_at=at,cpu=10,memory=4096,tick=tick,freq=1000,
                disk_read=100+delta,disk_write=10,read_ticks=500+delta,read_ops=5+delta//10,
                write_ticks=10,write_ops=3,physical_adapters=1,
                nics=[dict(key=NIC,at=at,rx=delta,tx=20,link_up=1,rx_capacity=800,tx_capacity=800)])


def test_native_units_no_operations_reset_and_clock_break():
    rows=[native(0),native(2,3000,20),native(6,7000,60),native(8,9000,0),native(40,41000,400),
          native(42,41100,420)]
    signals=convert(dict(observed=ts(50).isoformat(),samples=rows,power=[],power_status="no_events"),2)
    def sample(metric,s):
        return next(v for v in signals if v.metric==metric and v.event_at==ts(s).isoformat())
    assert (sample("disk_read",2).value,sample("disk_read",6).value)==(10,10)
    assert sample("rx",6).value==10 and sample("rx",6).interval_s==4
    assert sample("read_latency",2).value==10  # 20 ticks / 1000 Hz / 2 operations -> 10 ms/op
    assert sample("write_latency",2).reason=="no_operations" and sample("disk_write",2).value==0
    assert sample("rx",8).quality==sample("disk_read",8).quality=="reset"
    assert sample("disk_read",40).quality=="stale" and sample("disk_read",42).reason=="clock_discontinuity"
    assert sample("suspend",50).quality=="missing"


def test_capture_roundtrip_and_reject_metadata_injection(tmp_path):
    sample=obs("rx",NIC,3,0,interval=2)
    path=tmp_path/"sample.json"
    write_capture(path,[sample])
    assert read_capture(path)==[sample]
    with pytest.raises(FileExistsError):
        write_capture(path,[sample])
    for extra in (dict(unit="secret"),dict(scope="virtual-or-private-name"),dict(reason="a URL"),
                  dict(value=float("inf")),dict(quality="stale"),dict(id="fake"),dict(raw="private")):
        with pytest.raises(ValueError):
            decode(dict(version=VERSION,records=[{**asdict(sample),**extra}]))
    with pytest.raises(ValueError):
        decode(dict(version=VERSION,records=[asdict(sample)]*2))


def test_long_counter_average_is_ineligible_even_if_endpoint_is_fresh():
    with pytest.raises(ValueError):
        obs("disk_write","disk-total",29,1234,interval=61)


def test_offset_clocks_and_capture_time_are_separate():
    offset=timezone(timedelta(hours=9))
    observed=signal("cpu","host",ts(29).astimezone(offset),ts(45),90)
    result=corr(signals=[observed])
    assert result["timeline"][0]["age_seconds"][observed.id]==1
    assert result["evidence"][observed.id]["observed_at"]==ts(45).isoformat()
    with pytest.raises(ValueError):
        signal("cpu","host",ts(29),ts(28),90)


def test_unsupported_missing_and_measured_zero_are_distinct():
    result=corr(signals=[obs("cpu","host",29,None,quality="unsupported",reason="not_supported"),
                         obs("disk_read","disk-total",29,0),obs("link_up",NIC,29,None,
                                                                quality="missing",reason="unavailable")])
    assert result["summary"]["host"]["disk-total/disk_read"]["maximum"]==0
    assert "maximum" not in result["summary"]["host"]["host/cpu"]
    assert {e["reason"] for e in result["timeline"][0]["excluded"]}=={"not_supported","unavailable"}


def test_network_disk_cpu_concurrent_with_bound_physical_route():
    values=[obs("rx",NIC,29,90,interval=1),obs("rx_capacity",NIC,29,800),obs("cpu","host",29,94),
            obs("write_latency","disk-total",28,25,interval=2)]
    result=corr(signals=values,route="external",adapter=NIC)
    causes=candidates(result)
    assert [c["code"] for c in causes].count("host_contention")==2
    assert sum(c["code"]=="network_contention" for c in causes)==1
    for c in causes:
        assert set(c["supporting"]+c["contradictory"])<=result["evidence"].keys() and c["missing"]
    assert not any(c["code"]=="network_contention" for c in candidates(corr(signals=values,route="local")))
    assert "network_contention" not in [c["code"] for c in candidates(corr(signals=values[:-3],route="external",adapter=NIC))]
    assert not corr([row(ms=1)],values)["timeline"]


def test_counter_evidence_and_independent_path_required():
    fail=obs("control_reachable","isolated-control",29,0)
    refused=corr([row(code=503)],[fail],"isolated")
    c=candidates(refused)[0]
    assert c["code"]=="target_failure" and c["contradictory"]==[fail.id]
    assert candidates(corr([row(code=None)],[fail],"isolated"))[0]["code"]=="external_path"
    unknown=candidates(corr([row(code=None)],[fail],"external"))[0]
    assert unknown["code"]=="insufficient" and "无法区分" in unknown["missing"][0]
    assert candidates(corr([row(code=None)],[obs("up","api",29,1)],"external"))[0]["code"]=="insufficient"


def test_alignment_disallows_future_snapshot_long_gap_or_last_good_before_reset():
    rows=[row(s=30)]
    samples=[obs("cpu","host",24,99),obs("rx",NIC,29,None,quality="reset",reason="counter_decreased"),
             obs("rx",NIC,27,1000),obs("read_latency","disk-total",31,50),
             obs("write_latency","disk-total",29,80,observed=70)]
    result=corr(rows,samples)
    e=result["timeline"][0]
    assert not e["aligned"] and {x["reason"] for x in e["excluded"]}=={"outside_alignment","counter_decreased"}
    assert [c["code"] for c in candidates(result)]==["insufficient"]
    assert samples[-1].id not in result["evidence"]
    assert corr(rows,[obs("cpu","host",25,95)])["timeline"][0]["age_seconds"]


def test_synthetic_sleep_matches_actual_gap_only_and_preserves_unknown():
    data=db([row(s=0,ms=1),row(2,180,ms=1)],end=181)
    power=obs("suspend","host",20,1)
    resume=obs("resume","host",179,1)
    up=obs("up","worker",3,1,interval=15)
    result=correlate(data,[power,resume,up,obs("cpu","host",50,100)])
    e=result["timeline"][0]
    assert e["kind"]=="gap" and e["aligned"]==[up.id]
    assert set(candidates(result)[0]["supporting"])=={e["anchor"],power.id,resume.id}
    assert candidates(result)[0]["alignment"]=="within_gap" and candidates(result)[0]["missing"]
    assert len(candidates(correlate(data,[]))[0]["supporting"])==1


def test_latency_shadow_incident_refs_and_time_boundary():
    incident=dict(id=8,opened_at=ts(25),ended=ts(35))
    data=db([row(prediction="anomaly"),row(2,30,700),row(3,35,800)],incidents=[incident])
    events={e["anchor"]:e for e in correlate(data,[])["timeline"]}
    assert set(events["slow_success-1"]["related"])=={"shadow_anomaly-1","incident-8"}
    assert events["slow_success-2"]["related"]==["incident-8"] and not events["slow_success-3"]["related"]


def test_bounded_timeline_preserves_counts():
    data=db([row(i,1) for i in range(1,181)])
    result=correlate(data,[])
    assert len(result["timeline"])==MAX_EVENTS and result["timeline_omitted"]==180-MAX_EVENTS
    assert result["counts"]["slow_success"]==180


def test_gap_ending_when_incident_opens_has_no_positive_overlap():
    data=db([row(s=150)],end=160,incidents=[dict(id=8,opened_at=ts(150),ended=None)])
    events={e["kind"]:e for e in correlate(data,[])["timeline"]}
    assert not events["gap"]["related"]
    assert events["slow_success"]["related"]==["incident-8"]


def test_report_text_and_safe_narrative_bundle():
    r=build(db([row(code=503)]),runtime.observation(ts(60)),
            [obs("control_reachable","isolated-control",29,0)],route="isolated")
    payload=request(r)
    assert all(x not in payload for x in (b"monitor-7",b"2025-",b"isolated-control",b"http_error-1"))
    out=asyncio.run(explain(r,NarrativeMock(),Config("test")))
    assert out["explanation_provider"]["status"]=="validated_sentence_plan"
    assert "反向证据" in render(out) and out["summary"]==r["summary"]
    sentence=out["explanation"]["sentences"][0]
    for key in ("supporting","contradictory"):
        assert all(ref in sentence for ref in candidates(r["correlation"])[0][key])


@pytest.mark.parametrize("bad",["invented_cause","wrong_ref","remove_opposition","timeout"])
def test_narrative_failure_preserves_evidence(bad):
    r=build(db([row(code=503)]),runtime.observation(ts(60)),
            [obs("control_reachable","isolated-control",29,0)],route="isolated")
    class Bad:
        async def complete(self,data,config):
            if bad=="timeout":
                raise TimeoutError
            choice=json.loads(data)["schema"]["properties"]["paragraphs"]["items"]["properties"]["claim"]["enum"][0]
            if bad=="invented_cause":
                choice["cause"]="confirmed outage"
            elif bad=="wrong_ref":
                choice["support"]=["E999"]
            else:
                choice["against"]=[]
            return Reply(json.dumps({"paragraphs":[{"claim":choice,"focus":"observation"}]}).encode(),1,1,0)
    out=asyncio.run(explain(r,Bad(),Config("test")))
    assert out["explanation_provider"]["status"]=="deterministic_fallback"
    assert "explanation" not in out and out["correlation"]==r["correlation"]


def test_prometheus_history_preserves_scrape_time_filters_labels_and_half_open_range(monkeypatch):
    def get(client,url,params):
        assert url.startswith("http://127.0.0.1") and "[120s]" in params["query"]
        series=dict(metric={"job":"statusmonitor-api","__name__":"up","instance":"private.example"},
                    values=[[ts(i).timestamp(),"1"] for i in (-1,29,60)])
        return httpx.Response(200,request=httpx.Request("GET",url),
                              json={"status":"success","data":{"resultType":"matrix","result":[series]}})
    monkeypatch.setattr(httpx.Client,"get",get)
    samples,coverage=runtime.history(db())
    assert len(samples)==coverage["samples"]==1 and samples[0].event_at==ts(29).isoformat()
    assert "private" not in str(samples) and corr(signals=samples)["timeline"][0]["aligned"]==[samples[0].id]


def test_unreadable_optional_evidence_preserves_report(monkeypatch,tmp_path,capsys):
    monkeypatch.setattr(cli,"collect",lambda scope:db())
    assert cli.main(["--monitor","7","--revision","2","--start",T.isoformat(),"--end",ts(60).isoformat(),
                     "--format","json","--evidence-file",str(tmp_path/"missing")])==0
    r=json.loads(capsys.readouterr().out)
    assert r["correlation"]["capture_status"]=="invalid_or_unavailable" and r["supporting_evidence"]["checks"]["up"]==1
