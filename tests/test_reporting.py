import asyncio
from datetime import datetime,timedelta,timezone
import json

import psycopg
import pytest

from reporting import __main__ as cli
from reporting import provider as llm
from reporting.evidence import Scope, summarize
from reporting.report import build, render
from reporting.runtime import observation, parse_metrics

T=datetime(2025,1,1,tzinfo=timezone.utc)
S=Scope(3,2,T,T+timedelta(minutes=5))
AUTH={"first_id":2,"last_id":9}


def row(i,sec,ms=10,status=None,up=True):
    return dict(id=i,checked_at=T+timedelta(seconds=sec),is_up=up,status_code=200 if up else None,
                response_time_ms=ms,error_category=None if up else "timeout",prediction=status)


def report(rows=()):
    evidence=dict(scope=dict(monitor=3,revision=2,start=S.start.isoformat(),end=S.end.isoformat(),
                             timezone="UTC",snapshot_at=S.end.isoformat()),
                  **summarize(S,rows,AUTH),shadow_schema_present=True,incidents=dict(overlapping=0,first_20=[]))
    return build(evidence,observation(S.end))


def test_sample_slots_latency_gaps_and_denominators():
    d=summarize(S,[row(1,0,10),row(2,1,100,"insufficient_data"),row(3,60,1000,"anomaly"),
                   row(4,240,500,"temporary_failure",up=False)],AUTH)
    assert d["checks"]==dict(automatic=4,up=3,down=1,availability=.75,
                             http_status={"200":3,"absent":1},errors={"timeout":1})
    assert d["sampling"]["occupied_slots"]==3 and d["sampling"]["coverage"]==.6
    assert d["sampling"]["gaps_over_120s"]==1 and d["sampling"]["longest_gap"]["seconds"]==180
    assert d["latency"]["p50_ms"]==100 and d["latency"]["p95_ms"]==pytest.approx(910)
    assert d["latency"]["slow_successes"]==1
    assert d["shadow"]["outside_scope"]==1 and d["shadow"]["coverage"]==pytest.approx(1/3)


def test_empty_observation_has_no_availability_or_prediction():
    d=summarize(S,[],None)
    assert d["checks"]["availability"] is None and d["checks"]["down"]==0
    assert d["sampling"]["longest_gap"]["seconds"]==300
    assert d["shadow"]["coverage"] is None and d["latency"]["p99_ms"] is None
    assert "证据不足" in render(report())


def test_unprocessed_bad_latencies_and_anomaly_episodes():
    rows=[row(2,0,None,"anomaly"),row(3,0,float("inf"),"anomaly"),row(4,1,-1),
          row(5,2,8,"anomaly"),row(6,123,9,"anomaly"),row(10,124,10)]
    d=summarize(S,rows,AUTH)
    assert d["shadow"]["anomaly_episodes"]==3 and d["shadow"]["status_counts"]["unprocessed"]==1
    assert d["latency"]["missing_or_invalid"]==3 and d["latency"]["valid_successes"]==3
    assert d["shadow"]["outside_scope"]==1


@pytest.mark.parametrize("state",["invalid_input","temporary_failure","model_unavailable","insufficient_data",None])
def test_unscored_never_healthy_and_all_claim_references_exist(state):
    r=report([row(2,60,status=state)])
    assert r["supporting_evidence"]["shadow"]["scored"]==0
    assert r["supporting_evidence"]["checks"]["up"]==1
    refs=r["supporting_evidence"]
    for item in [r["summary"],*r["confirmed_facts"],*r["observed_anomalies"],*r["possible_causes"],
                 *r["missing_evidence"],*r["recommended_diagnostic_checks"].values(),*r["limitations"]]:
        assert item["evidence"] and set(item["evidence"])<=refs.keys()


@pytest.mark.parametrize("start,end",[(T,T),(T,T+timedelta(days=32)),(T.replace(tzinfo=None),T)])
def test_invalid_period(start,end):
    with pytest.raises(ValueError):
        Scope(3,2,start,end)


def test_offset_normalization_and_half_open_period():
    scope=Scope(3,2,T.astimezone(timezone(timedelta(hours=9))),S.end)
    assert scope==S
    with pytest.raises(ValueError):
        summarize(scope,[row(2,300)],AUTH)
    d=summarize(scope,[row(2,120),row(3,240)],AUTH)
    assert d["sampling"]["gaps_over_120s"]==0


def test_runtime_observations_are_timestamped_and_partial():
    raw={"status":"success","data":{"resultType":"matrix","result":[]}}
    def series(metric,value,age):
        return {"metric":{"__name__":metric,"job":"statusmonitor-ai","instance":"private.example"},
                "values":[[T.timestamp()-age,value]]}
    raw["data"]["result"]=[series("up","0",2),series("statusmonitor_ai_backlog","NaN",5),
                           series("statusmonitor_ai_model_ready","1",61)]
    samples=parse_metrics(raw,T)
    assert list(samples)==["statusmonitor-ai/up"] and samples["statusmonitor-ai/up"]["value"]==0
    raw["data"]["result"].append(series("up","1",1))
    with pytest.raises(ValueError):
        parse_metrics(raw,T)
    assert observation(T)["detector"]["state"]=="unknown"
    assert observation(T,False,"stopped",T)["detector"]["state"]=="stopped"
    with pytest.raises(ValueError):
        observation(T,False,"running",T-timedelta(minutes=5))


def test_provider_only_receives_allowlisted_flags_and_cannot_edit_facts():
    r=report([row(2,5,650)])
    r["supporting_evidence"]["scope"]["private"]="http://secret.example/token"
    r["recommended_diagnostic_checks"]["http://secret.example/check"]={"text":"private","evidence":[]}
    req=llm.request_for(r)
    assert b"secret.example" not in req and b"monitor_id" not in req and T.date().isoformat().encode() not in req
    out=asyncio.run(llm.assist(r,llm.MockProvider(),llm.Config("test")))
    assert out["provider"]["status"]=="provider_prioritized"
    assert out["summary"]==r["summary"] and out["supporting_evidence"]==r["supporting_evidence"]
    assert out["provider"]["usage"]["known_cost_usd"]==0


@pytest.mark.parametrize("content",[b'{"first_check":"run_shell"}',b'{"first_check":"correlate","cpu":99}',
                                    b'x'*1025,b"null",b"not-json"])
def test_invalid_llm_response_falls_back(content):
    class Bad:
        async def complete(self,request,config):
            return llm.Reply(content,11,4,.02)
    r=report()
    out=asyncio.run(llm.assist(r,Bad(),llm.Config("test")))
    reason = "output_limit" if len(content)>1024 else "output_invalid_json" if content==b"not-json" else "invalid_response"
    assert out["provider"]["reason"]==reason and out["provider"]["attempts"]==1
    assert out["provider"]["usage"]["input_tokens"]==11
    assert out["confirmed_facts"]==r["confirmed_facts"] and out["recommended_diagnostic_checks"]==r["recommended_diagnostic_checks"]


def test_timeout_retry_limits_and_missing_cost():
    class Hung:
        async def complete(self,request,config):
            await asyncio.sleep(1)
    out=asyncio.run(llm.assist(report(),Hung(),llm.Config("test",.01,1)))
    assert out["provider"]["attempts"]==2 and out["provider"]["reason"]=="transient_provider_failure"
    assert not out["provider"]["usage"]["complete"]


def test_transient_recovery_and_input_size(monkeypatch):
    class Recover:
        attempts=0
        async def complete(self,request,config):
            self.attempts+=1
            if self.attempts==1:
                raise ConnectionError("private failure")
            return llm.Reply(b'{"first_check":"correlate"}',10,5,None)
    out=asyncio.run(llm.assist(report(),Recover(),llm.Config("local")))
    assert out["provider"]["status"]=="provider_prioritized" and out["provider"]["attempts"]==2
    assert "private" not in json.dumps(out)
    monkeypatch.setattr(llm,"MAX_INPUT_BYTES",5)
    out=asyncio.run(llm.assist(report(),Recover(),llm.Config("local")))
    assert out["provider"]["attempts"]==0 and out["provider"]["reason"]=="input_limit"


def test_database_failure_is_structured_and_redacted(monkeypatch,capsys):
    def fail(*args):
        raise psycopg.OperationalError("postgres://private")
    monkeypatch.setattr(cli,"collect",fail)
    assert cli.main(["--monitor","1","--revision","1","--start",T.isoformat(),"--end",S.end.isoformat()])==2
    assert json.loads(capsys.readouterr().out)=={"status":"incomplete","reason":"database_error"}


def test_incident_reference_and_stopped_detector_are_independent():
    data=report()["supporting_evidence"]
    data["incidents"]={"overlapping":1,"first_20":[{"id":7,"opened":T.isoformat(),
                                                    "closed_in_or_before_period_end":None}]}
    result=build(data,observation(S.end,False,"stopped",S.end))
    text=render(result)
    assert "Incident 7" in text and "Detector 已停止" in text and S.end.isoformat() in text


def test_optional_prometheus_failure_preserves_http_report(monkeypatch):
    import httpx
    from reporting import runtime
    def unavailable(*args,**kwargs):
        raise httpx.ConnectError("private")
    monkeypatch.setattr(httpx.Client,"get",unavailable)
    data=report([row(2,0)])["supporting_evidence"]
    result=build(data,runtime.observation(S.end,True))
    assert result["supporting_evidence"]["runtime"]["prometheus"]=={"status":"unavailable","samples":{}}
    assert result["supporting_evidence"]["checks"]["up"]==1 and "private" not in json.dumps(result)
