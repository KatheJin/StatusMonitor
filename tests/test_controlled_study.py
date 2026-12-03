"""Deterministic synthetic transcripts exercise accounting. No wall-clock claims."""
from datetime import datetime, timedelta, timezone
import hashlib
import json

import pytest

from demo.incidents.realtime import MODES, frozen_plan, protocol_elapsed
from ml.controlled_study import EvidenceError, cohort, evaluate_run, read_evidence


def test_monotonic_clock_cannot_end_utc_labels_early():
    start = datetime(2020, 1, 1, tzinfo=timezone.utc)
    duration = 286*60
    assert protocol_elapsed(start, start+timedelta(seconds=duration-1.076), duration) < duration
    assert protocol_elapsed(start, start+timedelta(seconds=duration), duration+1.076) == duration
    with pytest.raises(RuntimeError, match="discontinuity"):
        protocol_elapsed(start, start+timedelta(seconds=duration-10), duration)


@pytest.fixture
def transcript():
    epoch = datetime(2020, 1, 1, tzinfo=timezone.utc)
    def stamp(seconds):
        return (epoch + timedelta(seconds=seconds)).isoformat()
    plan = json.loads(json.dumps(frozen_plan("synthetic-fixture", epoch, "0"*40)))
    plan.update(monitor_id=1, config_revision=1)
    rows, log = [], []
    def record(phase, mode, action, seconds):
        delay, status, every = MODES[mode]
        log.append(dict(phase=phase, mode=mode, action=action, utc=stamp(seconds), run_id="fixture",
                        request_offset=len(rows), delay_seconds=delay, status=status, every_nth=every,
                        first_only=mode=="spike"))
    record(1,"healthy","start",-1)
    record(1,"healthy","end",0)
    for phase, entry in enumerate(plan["phases"], 2):
        mode = entry["mode"]
        at = entry["offset_minutes"]*60
        record(phase, mode, "start", at)
        for index in range(entry["duration_minutes"]):
            sec = at + index*60 + 4
            delay, status, every = MODES[mode]
            if mode == "spike" and index == 0:
                record(phase, mode, "spike_start", sec)
                record(phase, mode, "spike_end", sec+delay)
            actual = None if mode == "timeout" else (status if (index+1)%every == 0 else 200)
            rows.append(dict(dataset_id=plan["dataset_id"], id=len(rows)+1, monitor_id=1, source="automatic",
                             config_revision=1, checked_at=stamp(sec), observed_utc=stamp(sec+delay+.1),
                             status_code=actual, error_category="timeout" if actual is None else None,
                             is_up=actual==200, response_time_ms=(1000*delay if delay else 10)))
        record(phase, mode, "end", at+entry["duration_minutes"]*60)
    return plan, rows, log


def test_prespecified_eligibility_independent_labels_and_available_time(transcript):
    series, folds, visible, counts, impulses = cohort(*transcript)
    assert [(f.name, len(f.events), f.purged) for f in folds] == [
        ("train", 0, 15), ("validation", 5, 15), ("test", 5, 15)]
    assert counts["train"]["healthy_scorable"] == 21
    assert counts["test"]["scorable"] == 110
    assert len(impulses) == 2
    assert all(p["duration_seconds"] == .9 for p in impulses.values())
    assert all(visible[a.check_id] > a.anchor_us for f in folds for a in f.anchors)


@pytest.mark.parametrize("defect", ["missing_sample", "wrong_series", "wrong_revision", "unseen", "mixed_run",
                                    "missing_impulse", "short_delay", "absent_timeout", "skipped_phase", "early_end"])
def test_incomplete_evidence_rejected_before_training(transcript, defect):
    plan, rows, log = transcript
    if defect == "missing_sample":
        del rows[10]
    elif defect == "wrong_revision":
        rows[0]["config_revision"] = 2
    elif defect == "wrong_series":
        rows[0]["dataset_id"] = "other"
    elif defect == "unseen":
        rows[1]["observed_utc"] = rows[0]["checked_at"]
    elif defect == "mixed_run":
        log[-1]["run_id"] = "other"
    elif defect == "missing_impulse":
        log.remove(next(e for e in log if e["action"]=="spike_start"))
    elif defect == "short_delay":
        next(r for r in rows if r["response_time_ms"]==400)["response_time_ms"] = 1
    elif defect == "absent_timeout":
        next(r for r in rows if r["status_code"] is None)["error_category"] = None
    elif defect == "early_end":
        log[-1]["utc"] = (datetime.fromisoformat(plan["split"]["end"]) - timedelta(seconds=1.076)).isoformat()
    else:
        del log[3]
    with pytest.raises(EvidenceError):
        cohort(plan, rows, log)


def test_evidence_integrity_and_prespecification(tmp_path, transcript):
    plan, rows, log = transcript
    def publish():
        (tmp_path/"plan.json").write_text(json.dumps(plan))
        for name, data in (("observations", rows), ("stimuli", log)):
            (tmp_path/(name+".jsonl")).write_text("\n".join(map(json.dumps, data)))
        digests = {name:hashlib.sha256((tmp_path/name).read_bytes()).hexdigest()
                   for name in ("plan.json", "observations.jsonl", "stimuli.jsonl")}
        (tmp_path/"status.json").write_text(json.dumps(dict(state="completed", checks=len(rows), sha256=digests)))
        return digests["plan.json"]
    digest = publish()
    assert read_evidence(tmp_path, digest) == (plan, rows, log)
    # Simulates a completed transcript strictly inside this deterministic test.
    receipt = hashlib.sha256((tmp_path/"status.json").read_bytes()).hexdigest()
    result = evaluate_run(tmp_path, digest, receipt, "1"*40, "v0.1.0")
    assert result["counts"]["test"]["scorable"] == 110
    assert result["artifact"]["roundtrip_anchors"] == 241
    with pytest.raises(EvidenceError, match="physically verified"):
        read_evidence(tmp_path, digest, "0"*64)
    plan["validation_false_alert_budget"] += 1
    changed = publish()
    with pytest.raises(EvidenceError, match="startup"):
        read_evidence(tmp_path, digest)
    with pytest.raises(EvidenceError, match="protocol"):
        read_evidence(tmp_path, changed)
    plan["validation_false_alert_budget"] -= 1
    digest = publish()
    (tmp_path/"stimuli.jsonl").write_text("")
    with pytest.raises(EvidenceError, match="Damaged"):
        read_evidence(tmp_path, digest)
    (tmp_path/"status.json").write_text('{"state":"running"}')
    with pytest.raises(EvidenceError, match="incomplete"):
        read_evidence(tmp_path, digest)
