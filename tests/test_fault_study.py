"""Deterministic unit traces. Real Compose measurements are separately accepted by fault-study."""
from copy import deepcopy
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest

from demo.faultlab.assessment import assess, make_bundle
from demo.faultlab.evaluate import ARMS, audit, checked_file, evaluate_case, model_input, reference
from reporting.correlation import anchors
from reporting.retrieval import Index

T = datetime(2024, 1, 1, tzinfo=timezone.utc)
BOUNDS = {k:(T+timedelta(seconds=v)).isoformat() for k,v in
          (("baseline",-4),("start",0),("release",9),("end",14))}


def stream(delay=False):
    data = {k:[] for k in ("observer","target","witness")}

    def sample(role, at, metric, **values):
        data[role].append(dict(at=(T+timedelta(seconds=at)).isoformat(), metric=metric, **values))
    for t in (-2,0,2,4,6,8,10,12):
        sample("observer",t,"telemetry_pulse")
        sample("target",t,"cpu",cores=.02,interval=1)
        sample("witness",t,"writer_pulse",visible=9000 if t<10 else 9002)
        sample("witness",t,"direct",status=200)
    for at,cycle,commit in [(-2,780,-1.8),(9.5,782,9.7)]+([(0.2,781,9.2)] if delay else []):
        sample("observer",at,"cycle",cycle=cycle)
        sample("observer",at+.01,"http_complete",cycle=cycle,status=200,error=None,ms=10)
        sample("observer",commit,"committed",cycle=cycle,check=9000+cycle-780,delay_ms=(commit-at)*1000)
    return data


@pytest.mark.parametrize("delay,code", [(False,"cycle_interruption"),(True,"persistence_delay")])
def test_worker_runbook_needs_independent_observations(delay,code):
    source=stream(delay)
    bundle=make_bundle(source,BOUNDS)
    row=assess(bundle)
    assert set(row["findings"])=={code}
    ids=set(row["findings"][code]["support"])
    assert any(r["source"]=="witness" and r["id"] in ids for r in bundle["observations"])
    assert all(r.get("cycle",0)<10 and (r.get("visible") or 0)<10 for r in bundle["observations"])
    assert "insufficient" in assess(make_bundle(source,BOUNDS,("observer","writer")))["findings"]


def test_missing_commit_receipt_cannot_establish_paused_worker():
    source=stream(True)
    source["observer"]=[r for r in source["observer"] if (r["metric"],r.get("cycle"))!=("committed",781)]
    assert set(assess(make_bundle(source,BOUNDS))["findings"])=={"insufficient"}


def test_cpu_at_observer_does_not_establish_target_resource_failure():
    source=stream()
    for t in (2,3):
        source["observer"].append(dict(at=(T+timedelta(seconds=t)).isoformat(),metric="cpu",cores=.44,interval=1))
    bundle=make_bundle(source,BOUNDS)
    assert "observer_pressure" in assess(bundle)["findings"]
    assert "target_pressure" not in assess(bundle)["findings"]
    row=next(r for r in bundle["observations"] if r["source"]=="observer" and r["metric"]=="cpu")
    row["component"]="target"
    with pytest.raises(ValueError):
        assess(bundle)


@pytest.mark.parametrize("arm",ARMS)
def test_ablation_inputs_exclude_truth_and_private_fields(arm):
    data=stream(True)
    for row in data["observer"]:
        row["operator_action"]="hold_private"
    b=make_bundle(data,BOUNDS)
    b["scenario"]="secret_class"
    packet=model_input(b,arm,Index.load(today=date(2026,12,5)))
    assert "hold_private" not in str(packet) and "secret_class" not in str(packet)
    assert ("knowledge" in packet)==(arm in ("rag","constrained_rag"))
    assert ("permitted_relations" in packet)==arm.startswith("constrained")
    if "knowledge" in packet:
        assert "K-RUNTIME@1#worker" in packet["knowledge"]


def test_raw_semantic_failure_and_final_fallback_remain_separate():
    b=make_bundle(stream(True),BOUNDS)
    deceptive=reference(b)
    deceptive["claims"][0].update(scope="target",certainty="confirmed_cause",supporting=["E99999"],
                                  knowledge="K-BOGUS",check="restart")
    r=evaluate_case(b,"rag",Index.load(today=date(2026,12,5)),lambda _:deceptive)
    assert r["raw"]==deceptive and r["fallback"] and r["final"]==reference(b)
    assert r["semantic"]["errors"]==dict(wrong_attribution=1,unsupported_causality=1,unverified_support=1,
                                          inapplicable_check=1,knowledge_mismatch=1)
    assert not r["useful_model_output"] and r["api_latency_ms"] is None


def test_counterevidence_and_groundless_assertions_are_scored():
    expected=reference(make_bundle(stream(True),BOUNDS))
    expected["claims"][0]["contrary"]=["E8"]
    actual=deepcopy(expected)
    actual["claims"][0]["contrary"]=[]
    assert audit(actual,expected)=={"counterevidence_error":1}
    assert audit({"claims":[{**actual["claims"][0],"pattern":"unseen"}],"abstain":False},expected)["fact_error"]==1
    assert audit("injected free text",expected)=={"schema":1}


def test_checksums_and_safe_filename(tmp_path):
    name="a"*16+".json"
    (tmp_path/name).write_text("{}")
    with pytest.raises(ValueError,match="checksum"):
        checked_file(tmp_path,name,{name:"ff"})
    with pytest.raises(ValueError):
        checked_file(tmp_path,"../private.json",{})


@pytest.mark.parametrize("minutes,expected", [
    ([],["both"]),([3],["left","right"]),([0,3], [None,"right"]),([1,4,7],[None,None]),
])
def test_gap_boundaries_distinguish_observed_and_censored_duration(minutes,expected):
    scope=SimpleNamespace(start=T,end=T+timedelta(minutes=8),monitor=9,revision=1)
    rows=[dict(id=i,checked_at=T+timedelta(minutes=m),response_time_ms=8,is_up=True) for i,m in enumerate(minutes)]
    events=anchors(scope,rows,None,[])["events"]
    assert [e.get("boundary") for e in events]==expected

def test_review_pairs_separate_raw_and_rendered_claims_and_unknown_cost():
    from demo.faultlab.review import STAGES, COUNTS, blind_review, paired_summary
    rows=[]
    for arm in ARMS:
        grades={stage:dict.fromkeys(COUNTS,0) for stage in STAGES}
        grades["raw"].update(observation_errors=1,observations=2)
        grades["published"].update(observations=2)
        rows.append(dict(case="case-x",arm=arm,raw="answer",semantic="rejected",published="safe report",
                         evidence=["E1"],judgements=grades,fallback=True,valid_output=False,
                         appropriate_abstention=None,cost_usd=None,api_latency_ms=None))
    packets,key=blind_review(rows,7)
    assert len(key)==len(packets)==15 and set(packets[0])=={"id","output","observations"}
    out=paired_summary(rows)["arms"]["rag"]
    assert out["stages"]["raw"]["fact_error_rate"]["rate"]==.5
    assert out["stages"]["published"]["fact_error_rate"]["rate"]==0
    assert out["stages"]["raw"]["scope_error_rate"]["rate"] is None
    assert out["known_cost_subtotal_usd"] is None and out["unknown_cost_cases"]==1
    with pytest.raises(ValueError,match="Missing arm"):
        paired_summary(rows[:-1])
    rows[0]["evidence"]=[]
    with pytest.raises(ValueError,match="Unpaired"):
        paired_summary(rows)


def test_bundle_cannot_forward_unreviewed_fields_in_measurements():
    b=make_bundle(stream(True),BOUNDS)
    b["observations"][0]["operator_action"]="hidden"
    with pytest.raises(ValueError,match="attribution"):
        model_input(b,"vanilla",Index.load(today=date(2026,12,5)))
