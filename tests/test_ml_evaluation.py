from dataclasses import replace
import math

import pytest

from ml.baselines import FixedThreshold, MedianMAD
from ml.evaluation import (Event, Fold, Ledger, Observation, ScoredFold, Series, Split, calibrate,
                           compare, evaluate, healthy_training, partition, score_fold)
from ml.evaluate import utc_us
from ml.features import Check, replay
from ml.window import LOOKBACK, MINUTE

M = MINUTE
SERIES = Series("unit-schedule", "synthetic", 1, 1)
SPLIT = Split(0, 40*M, 80*M, 120*M)


def event(name, start, end):
    return Event(name, start*M, end*M, "injected", "independent-stimulus-log")


def ledger(*events):
    return Ledger(SERIES, 0, 120*M, "complete-reviewed-schedule", events)


def checks():
    rows = []
    for minute in range(120):
        failed = 59 <= minute < 67 or 100 <= minute < 108
        rows.append(Check(minute+1, 1, minute*M, "automatic", 1, not failed,
                          503 if failed else 200, 100., None))
    return rows


def test_golden_scoring_full_and_all_failure_windows():
    rows = checks()[:20]
    healthy = list(replay(rows))
    mad = MedianMAD.fit(healthy)
    assert mad.center == (100., 0., 0., 0., 0.)
    assert mad.scale == (10., 10., .02, .02, .02)
    assert mad.score(healthy[-1]) == 0
    assert FixedThreshold().score(healthy[-1]) == .2
    all_down = list(replay([replace(r, is_up=False, status_code=503) for r in rows]))[-1]
    assert all_down.status == "partial_features"
    assert mad.score(all_down) == 50 and FixedThreshold().score(all_down) == 10
    assert mad.score(healthy[0]) is FixedThreshold().score(healthy[0]) is None
    unknown = list(replay([replace(r,is_up=None) for r in rows]))[-1]
    assert mad.score(unknown) is FixedThreshold().score(unknown) is None


def test_mad_uses_scaled_median_absolute_deviation():
    base = list(replay(checks()[:15]))[-1]
    rows = [replace(base, values=base.values._replace(success_latency_p50_ms=v)) for v in [50,75,100,125,5000]]
    model = MedianMAD.fit(rows)
    assert model.center[0] == 100
    assert model.scale[0] == pytest.approx(25*1.4826)
    assert model.score(rows[3]) == pytest.approx(1/1.4826)


@pytest.mark.parametrize("change", [{"scope":"legacy_diagnostic"}, {"version":"future"}, {"config_revision":0}])
def test_reject_wrong_contract_even_for_complete_legacy(change):
    row = list(replay(checks()))[-1]
    with pytest.raises(ValueError):
        FixedThreshold().score(replace(row, **change))


def test_invalid_scales_support_and_nonfinite_scores_fail_closed():
    with pytest.raises(ValueError):
        FixedThreshold((0.,1.,1.,1.,1.))
    with pytest.raises(ValueError, match="support"):
        MedianMAD.fit([])
    _,val,_ = partition(checks(),SERIES,ledger(),SPLIT)
    class Broken:
        def score(self, anchor):
            return math.nan
    with pytest.raises(ValueError, match="non-finite"):
        score_fold(Broken(),val)


def test_purge_exact_bounds_and_exclusion_of_other_sources_revisions_monitors():
    original = checks()
    extras = [replace(r, source="manual", id=1000+r.id) for r in original]
    extras += [replace(r, source="legacy", config_revision=0) for r in original]
    extras += [replace(r, config_revision=2) for r in original] + [replace(r, monitor_id=3) for r in original]
    folds = partition(reversed(original+extras),SERIES,ledger(),SPLIT)
    assert folds == partition(original,SERIES,ledger(),SPLIT)
    for fold,start in zip(folds, (0,40,80)):
        assert fold.purged == 15
        assert [r.anchor_us for r in fold.anchors] == [t*M for t in range(start+15,start+40)]
        assert all(r.anchor_us-LOOKBACK >= start*M for r in fold.anchors)
    assert partition(extras,SERIES,ledger(),SPLIT)[-1].anchors == ()


def test_disordered_ids_cannot_cross_fit_or_calibration_cutoff():
    rows = checks()
    rows[3] = replace(rows[3],id=9999)
    with pytest.raises(ValueError, match="ID order"):
        partition(rows,SERIES,ledger(),SPLIT)
    with pytest.raises(ValueError, match="Duplicate"):
        partition([*checks(),checks()[0]],SERIES,ledger(),SPLIT)


@pytest.mark.parametrize("bad", [
    ledger(event("a",38,41)), ledger(event("b",82,90)), ledger(event("a",60,63),event("b",62,65)),
    ledger(event("a",60,62),event("a",63,65)), replace(ledger(),reviewed_to_us=119*M),
    replace(ledger(),series=replace(SERIES,dataset_id="different")), replace(ledger(),review_ref=""),
])
def test_label_evidence_overlap_and_boundary_rejections(bad):
    with pytest.raises(ValueError):
        partition(checks(),SERIES,bad,SPLIT)


def test_training_excludes_post_event_context_including_anchor_but_releases_open_left_boundary():
    train,val,_ = partition(checks(),SERIES,ledger(event("training-fault",17,19)),SPLIT)
    retained = {r.anchor_us//M for r in healthy_training(train)}
    assert retained == {15,16,34,35,36,37,38,39}
    with pytest.raises(ValueError,match="training"):
        list(healthy_training(val))


def test_onset_matching_delays_duplicates_and_missed_unscored_event():
    fold = Fold("test", 0, 20*M, (), (event("A",3,10),event("B",13,14)), 0)
    points = [(0,.5),(1,1),(3,1),(4,0),(5,1),(6,None),(7,1),(10,0),(11,1),(15,1)]
    scored = ScoredFold(fold,tuple(Observation(t*M,s) for t,s in points))
    result = evaluate(scored,1)
    assert (result.anchors,result.scorable,result.coverage)==(10,9,.9)
    assert (result.events,result.detected,result.recall)==(2,1,.5)
    assert result.delays_seconds=={"A":120.,"B":None} and result.median_delay_seconds==120
    assert result.false_alerts==3 and result.duplicate_alerts==1
    assert result.false_alerts_per_healthy_day==pytest.approx(3/(12/1440))


def test_exclusive_event_end_and_empty_metrics():
    f = Fold("test",0,20*M,(),(event("A",3,10),),0)
    r = evaluate(ScoredFold(f,(Observation(10*M,1),)),1)
    assert r.false_alerts==1 and r.detected==0 and r.median_delay_seconds is None
    empty = evaluate(ScoredFold(replace(f,events=()),()),1)
    assert empty.recall is empty.coverage is None


def test_calibration_budget_ties_no_events_and_test_is_sealed():
    f = Fold("validation",0,20*M,(),(event("A",3,7),),0)
    seq = tuple(Observation(t*M,s) for t,s in [(1,1),(2,0),(4,3)])
    sf = ScoredFold(f,seq)
    threshold,metrics = calibrate(sf,[.5,2,2.5],max_false_alerts=0)
    assert threshold==2.5 and metrics.detected==1 and metrics.false_alerts==0
    with pytest.raises(ValueError,match="budget"):
        calibrate(sf,[1],max_false_alerts=0)
    for bad_fold in [replace(f,name="test"),replace(f,events=())]:
        with pytest.raises(ValueError):
            calibrate(ScoredFold(bad_fold,seq),[1],max_false_alerts=0)


def test_changing_held_out_values_cannot_move_threshold_or_validation_metrics():
    rows=checks()
    labels=ledger(event("v",59,67),event("t",100,108))
    original=compare(rows,SERIES,labels,SPLIT,max_false_alerts=2)
    modified=[replace(r,is_up=True,status_code=200,response_time_ms=10) if r.us>=80*M else r for r in rows]
    altered=compare(modified,SERIES,labels,SPLIT,max_false_alerts=2)
    for method in ("fixed","median_mad"):
        assert original[method]["threshold"]==altered[method]["threshold"]
        assert original[method]["validation"]==altered[method]["validation"]
        assert original[method]["test"].detected==1 and altered[method]["test"].detected==0


def test_utc_contract_preserves_microseconds_and_rejects_naive_dates():
    assert utc_us("1970-01-01T00:00:00.000001Z")==1
    with pytest.raises(ValueError):
        utc_us("2025-01-01T12:00:00")

def test_unobserved_healthy_or_fault_time_cannot_calibrate():
    f = Fold("validation", 0, 20*M, (), (event("fault", 3, 7),), 0)
    for points in [((2, None), (4, 1.)), ((2, 1.), (4, None))]:
        scored = ScoredFold(f, tuple(Observation(t*M, value) for t, value in points))
        with pytest.raises(ValueError, match="healthy and event"):
            calibrate(scored, [1.], max_false_alerts=1)


@pytest.mark.parametrize("times", [(-1,), (3, 2), (20,)])
def test_external_scores_cannot_cross_fold_bounds_or_go_backwards(times):
    f = Fold("validation", 0, 20*M, (), (), 0)
    with pytest.raises(ValueError, match="chronological"):
        ScoredFold(f, tuple(Observation(t*M, 1.) for t in times))


def test_file_contract_binds_independent_labels_and_observations_to_dataset(tmp_path):
    import json
    from dataclasses import asdict
    from datetime import datetime, timezone
    from ml.evaluate import evaluate_files

    def stamp(minute):
        return datetime.fromtimestamp(minute*60, timezone.utc).isoformat()
    labels = dict(series=asdict(SERIES), time_basis="virtual_cadence", reviewed_from=stamp(0), reviewed_to=stamp(120),
                  review_ref="schedule", events=[
                      dict(id=k,start=stamp(lo),end=stamp(hi),mechanism="failure",evidence_ref=k)
                      for k,lo,hi in [("v",59,67),("t",100,108)]])
    config = dict(series=asdict(SERIES), time_basis="virtual_cadence", feature_version="http-checks-v1", labels=labels,
                  split=dict(start=stamp(0), validation=stamp(40),test=stamp(80),end=stamp(120)),
                  threshold_grid=[1.,2.,3.],validation_false_alert_budget=2)
    study = tmp_path/"study.json"
    data = tmp_path/"checks.jsonl"
    study.write_text(json.dumps(config))
    rows = []
    for c in checks():
        row=asdict(c)
        row["checked_at"]=stamp(row.pop("us")//M)
        rows.append(dict(dataset_id=SERIES.dataset_id,**row))
    data.write_text("\n".join(map(json.dumps, rows)))
    report = evaluate_files(study,data)
    assert report["models"]["fixed"]["threshold"] == 1.
    assert report["models"]["fixed"]["test"]["purged_anchors"] == 15
    assert report["time_basis"] == "virtual_cadence"
    config["labels"]["time_basis"] = "observed_utc"
    study.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="clocks"):
        evaluate_files(study, data)
    config["labels"]["time_basis"] = "virtual_cadence"
    config["series"]["dataset_kind"] = "natural"
    study.write_text(json.dumps(config))
    with pytest.raises(ValueError, match="observed UTC"):
        evaluate_files(study, data)
    config["series"]["dataset_kind"] = SERIES.dataset_kind
    config["labels"]["series"]["dataset_id"]="unrelated"
    study.write_text(json.dumps(config))
    with pytest.raises(ValueError,match="match its series"):
        evaluate_files(study,data)
    config["labels"]["series"]["dataset_id"]=SERIES.dataset_id
    study.write_text(json.dumps(config))
    rows[-1]["dataset_id"]="different"
    data.write_text("\n".join(map(json.dumps, rows)))
    with pytest.raises(ValueError,match="Mixed dataset"):
        evaluate_files(study,data)


def test_fixed_reference_stays_fixed_when_calibration_grid_excludes_one():
    result = compare(checks(), SERIES, ledger(event("v",59,67),event("t",100,108)), SPLIT,
                     thresholds=[4.0], max_false_alerts=4)
    assert result["fixed"]["threshold"] == 1.
    assert result["fixed_calibrated"]["threshold"] == result["median_mad"]["threshold"] == 4.


def test_malformed_study_cannot_authorize_boolean_revision_or_anonymous_fault():
    with pytest.raises(ValueError):
        replace(SERIES, revision=True)
    with pytest.raises(ValueError):
        Event("fault", 0, M, "slow", " ")


def test_false_alert_rate_requires_observed_healthy_support():
    fold = Fold("test", 0, 20*M, (), (event("A", 2, 5),), 0)
    result = evaluate(ScoredFold(fold, (Observation(3*M, 1.),)), 1.)
    assert result.false_alerts == 0 and result.healthy_days > 0
    assert result.false_alerts_per_healthy_day is None
