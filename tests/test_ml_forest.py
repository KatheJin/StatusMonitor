from dataclasses import replace
from concurrent.futures import ThreadPoolExecutor
import hashlib
import json

import pytest
from sklearn.ensemble import IsolationForest

from demo.incidents.realtime import frozen_plan
from ml import artifacts
from ml.evaluation import Fold, Event, partition, Ledger, Series, Split
from ml.features import Check, replay
from ml.forest import design, Forest, ForestConfig
from ml.forest_study import run_comparison
from ml.window import MINUTE


def anchors(n=42):
    checks = [Check(i+1, 1, i*MINUTE, "automatic", 1, True, 200, float(12+i%13+i%3), None) for i in range(n)]
    return tuple(replay(checks))[15:]


def train(rows=None):
    return Fold("train", 15*MINUTE, 50*MINUTE, anchors() if rows is None else rows, (), 15)


def test_exported_tree_score_agrees_with_sklearn_on_unseen_rows_and_seeds():
    fold = train()
    cfg = ForestConfig(n_estimators=12, max_samples=16)
    model = Forest.fit(fold, cfg)
    rows = [design(a.values, model.medians) for a in fold.anchors]
    sklearn = IsolationForest(n_estimators=12, max_samples=16, random_state=cfg.seed, n_jobs=1).fit(rows)
    anchor = fold.anchors[-1]
    unseen = [replace(anchor, values=anchor.values._replace(success_latency_p50_ms=v))
              for v in (None, 0., 17.00000001, 22., 5000.)]
    for a in [*fold.anchors, *unseen]:
        assert model.score(a) == pytest.approx(-sklearn.score_samples([design(a.values, model.medians)])[0], abs=1e-13)
    assert Forest.fit(fold, cfg) == model
    assert Forest.fit(fold, replace(cfg, seed=6)).trees != model.trees


def test_healthy_fit_and_missing_policy():
    fold = train()
    model = Forest.fit(fold, ForestConfig(n_estimators=4))
    row = fold.anchors[-1]
    down = replace(row, values=row.values._replace(success_latency_p50_ms=None,
                   success_latency_p50_delta_5m_ms=None, failure_fraction=1.))
    assert model.score(down) == 1.
    assert model.score(replace(row, values=row.values._replace(failure_fraction=None))) is None
    assert model.score(replace(row, values=None, status="insufficient_data")) is None
    assert design(down.values, model.medians)[-2:] == (1., 1.)
    assert Forest.fit(train((*fold.anchors, down)), model.config) == model
    with pytest.raises(ValueError, match="healthy"):
        Forest.fit(train((down,)*10))
    with pytest.raises(ValueError, match="training"):
        Forest.fit(replace(fold, name="validation"))
    with pytest.raises(ValueError):
        model.score(replace(row, scope="legacy_diagnostic"))
    # Independent labels also remove overlapping evidence in otherwise successful checks.
    labelled = replace(fold, events=(Event("injected", 18*MINUTE, 19*MINUTE, "slow", "fixture"),))
    masked = tuple(a for a in fold.anchors if a.anchor_us < 18*MINUTE or a.anchor_us >= 34*MINUTE)
    assert Forest.fit(labelled, model.config) == Forest.fit(train(masked), model.config)


@pytest.fixture
def artifact(tmp_path):
    model = Forest.fit(train(), ForestConfig(n_estimators=4))
    metadata = dict(dataset_id="unit-fixture", evidence_track="synthetic", training_sha256="1"*64,
                    source_commit="2"*40, threshold=.55, evaluation={"events": 2, "detected": 1})
    digest = artifacts.save(tmp_path, "v0.1.0", model, **metadata)
    return model, metadata, digest


def test_trusted_roundtrip_is_immutable_and_repeatable(tmp_path, artifact):
    model, meta, digest = artifact
    restored, manifest = artifacts.load(tmp_path, "v0.1.0", trusted_sha256=digest)
    assert [restored.score(a) for a in anchors()] == [model.score(a) for a in anchors()]
    assert manifest["feature_schema"] == "http-checks-v1" and manifest["dependencies"]["scikit-learn"]
    assert artifacts.save(tmp_path, "v0.1.0", model, **meta) == digest
    with pytest.raises(ValueError, match="different"):
        artifacts.save(tmp_path, "v0.1.0", model, **dict(meta, threshold=.7))
    assert artifacts.load(tmp_path, "v0.1.0", trusted_sha256=digest)[0] == model


def test_concurrent_publishers_cannot_replace_a_version(tmp_path, artifact):
    model, meta, _ = artifact
    def publish(t):
        try:
            return artifacts.save(tmp_path, "v0.2.0", model, **dict(meta, threshold=t))
        except ValueError as exc:
            assert "different artifact" in str(exc)
            return None
    with ThreadPoolExecutor(max_workers=2) as pool:
        pins = list(pool.map(publish, (.5, .7)))
    assert sum(p is not None for p in pins) == 1
    winner = next(i for i, p in enumerate(pins) if p)
    assert artifacts.load(tmp_path, "v0.2.0", trusted_sha256=pins[winner])[1]["threshold"] == (.5, .7)[winner]


@pytest.mark.parametrize("update", ["digest", "bytes", "threshold", "tree", "schema", "edge", "path"])
def test_reject_untrusted_malformed_artifacts(tmp_path, artifact, update):
    model, _, digest = artifact
    path = tmp_path/"v0.1.0.json"
    version = "v0.1.0"
    if update == "digest":
        digest = "0"*64
    elif update == "path":
        version = "../v0.1.0"
    elif update == "bytes":
        path.write_bytes(b"invalid payload")
    else:
        data = json.loads(path.read_bytes())
        if update == "threshold":
            data["metadata"]["threshold"] = -1
        elif update == "schema":
            data["metadata"]["feature_schema"] = "different"
        else:
            data["forest"]["trees"][0][0][2] = 0
            if update == "edge":
                data["metadata"]["forest_sha256"] = hashlib.sha256(artifacts.encoded(data["forest"])).hexdigest()
        path.write_bytes(artifacts.encoded(data))
        digest = hashlib.sha256(path.read_bytes()).hexdigest()
    with pytest.raises(ValueError):
        artifacts.load(tmp_path, version, trusted_sha256=digest)


def test_four_scorers_share_windows_and_test_cannot_select_threshold():
    from datetime import datetime, timezone
    plan = frozen_plan("unit", datetime(2020,1,1,tzinfo=timezone.utc), "0"*40)
    series = Series("calculation-only", "synthetic", 1, 1)
    events = (Event("v", 62*MINUTE, 70*MINUTE, "slow", "schedule"),
              Event("t", 102*MINUTE, 110*MINUTE, "slow", "schedule"))
    split = Split(0, 40*MINUTE, 80*MINUTE, 120*MINUTE)
    ledger = Ledger(series, 0, split.end_us, "independent labels", events)
    checks = [Check(i+1,1,i*MINUTE,"automatic",1,True,200, float(12+i%9+500*(62<=i<70 or 102<=i<110)),None)
              for i in range(120)]
    visible = {c.id:c.us+500_000 for c in checks}
    def study(rows):
        return run_comparison(partition(rows, series, ledger, split), visible, plan)
    reports, fitted, identity = study(checks)
    changed, alternate, identity2 = study([replace(r, response_time_ms=3) if r.us >= 80*MINUTE else r for r in checks])
    assert identity == identity2
    assert set(reports) == {"fixed", "fixed_calibrated", "median_mad", "isolation_forest"}
    for name, result in reports.items():
        assert result["test"]["scorable"] == result["test"]["anchors"] == 25
        assert result["test"]["healthy_days"] == (25-8)/1440
        assert result["test"]["reviewed_monitor_days"] == 25/1440
        assert result["test"]["false_alerts_per_monitor_day"] == pytest.approx(result["test"]["false_alerts"]*1440/25)
        assert result["threshold"] == changed[name]["threshold"]
        assert result["validation"] == changed[name]["validation"]
        assert result["by_mechanism"]["slow"]["events"] == 1
        assert result["inference"]["peak_python_bytes"] > 0
    assert fitted["isolation_forest"] == alternate["isolation_forest"]
    assert reports["fixed"]["test"]["delays_seconds"]["t"] % 60 == .5
