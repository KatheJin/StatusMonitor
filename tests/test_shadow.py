from dataclasses import replace
from hashlib import sha256
import json

import pytest

from ml import artifacts
from ml.features import Check, extract_at
from ml.window import MINUTE
from ml.evaluation import Event, Fold, Observation, ScoredFold, evaluate
from shadow.scoring import load_model, predict


def test_monitor_day_denominators_in_both_partitions():
    for name in ("validation", "test"):
        event = Event("e", 5*MINUTE, 15*MINUTE, "test", "fixture")
        fold = Fold(name,0,27*MINUTE,(),(event,),0)
        result = evaluate(ScoredFold(fold,(Observation(MINUTE,1.),)),1.)
        assert result.false_alerts == 1
        assert result.healthy_days == 17/1440 and result.reviewed_monitor_days == 27/1440
        assert round(result.false_alerts_per_healthy_day,2) == 84.71
        assert round(result.false_alerts_per_monitor_day,2) == 53.33


def feature():
    rows = [Check(i+1, 1, i*MINUTE, "automatic", 1, True, 200, 20., None) for i in range(12)]
    return extract_at(rows[-1], rows)


def test_valid_and_invalid_inputs_are_distinct():
    model = load_model("fixed", "v1", ".", "")
    f = feature()
    assert predict(model, f).status == "normal"
    assert predict(model, replace(f, status="insufficient_data", reason="minute_coverage")).score is None
    result = predict(model, replace(f, values=f.values._replace(failure_fraction=None)))
    assert (result.status, result.score, result.anomaly) == ("invalid_input", None, None)
    assert predict(model, replace(f, values=f.values._replace(timeout_fraction=1.))).anomaly is True
    assert predict(model, replace(f, version="unsupported")).category == "feature_contract"
    assert predict(model, replace(f, values=f.values._replace(timeout_fraction=float("inf")))).category == "feature_contract"


@pytest.mark.parametrize("bad", [float("nan"), -1., True, None])
def test_invalid_scorer_output_is_retryable(bad):
    from unittest.mock import Mock
    model = replace(load_model("fixed", "v1", ".", ""), scorer=Mock(score=lambda _: bad))
    assert predict(model, feature()).retry


@pytest.mark.parametrize("defect,category", [
    ("missing","artifact_missing"), ("pin","integrity_failure"), ("broken","malformed_artifact"),
    ("feature","incompatible_contract"), ("scorer","incompatible_contract")])
def test_loading_fails_closed(tmp_path, defect, category):
    meta = dict(feature_schema="http-checks-v1", feature_order=list(feature().values._fields),
                format=artifacts.FORMAT, preprocessing="training medians and two latency missing indicators",
                all_down_score=1., estimator="sklearn.ensemble.IsolationForest", max_features=1., bootstrap=False, n_jobs=1)
    if defect == "feature":
        meta["feature_schema"] = "other"
    if defect == "scorer":
        meta["estimator"] = "other"
    data = b"{" if defect == "broken" else json.dumps(dict(metadata=meta,forest={})).encode()
    if defect != "missing":
        (tmp_path/"v0.1.0.json").write_bytes(data)
    pin = "0"*64 if defect == "pin" else sha256(data).hexdigest()
    model = load_model("forest","v0.1.0",tmp_path,pin)
    assert model.scorer is None and model.category == category
    assert predict(model, feature()).status == "model_unavailable"
    assert predict(model, feature()).score is None
