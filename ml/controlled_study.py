"""Verify a completed real-time experiment, then compare scorers and save a local artifact."""
import argparse
from collections import Counter
from datetime import datetime
import hashlib
from itertools import pairwise
import json
from pathlib import Path
import subprocess

from demo.incidents.realtime import frozen_plan
from ml import artifacts
from ml.baselines import components
from ml.evaluate import utc_us
from ml.evaluation import Event, Ledger, Series, Split, healthy_training, partition
from ml.features import Check
from ml.forest_study import run_comparison
from ml.window import MINUTE


class EvidenceError(ValueError):
    """Messages contain only fixed, shareable diagnostics."""


def require(ok, message):
    if not ok:
        raise EvidenceError(message)


def read_evidence(folder, expected_plan, expected_capture=None):
    status_bytes = (folder/"status.json").read_bytes()
    if expected_capture is not None:
        require(hashlib.sha256(status_bytes).hexdigest() == expected_capture,
                "Completion receipt differs from the physically verified capture.")
    status = json.loads(status_bytes)
    require(status["state"] == "completed", "Capture incomplete. Retain evidence and check the container.")
    result = {}
    for name in ("plan.json", "observations.jsonl", "stimuli.jsonl"):
        path = folder/name
        require(path.stat().st_size <= 4*1024*1024, "Unexpected evidence size.")
        raw = path.read_bytes()
        digest = hashlib.sha256(raw).hexdigest()
        require(digest == status["sha256"][name], "Damaged capture evidence.")
        if name == "plan.json":
            require(digest == expected_plan, "Plan differs from the digest recorded at startup.")
            result[name] = json.loads(raw)
        else:
            result[name] = [json.loads(line) for line in raw.splitlines()]
    plan = result["plan.json"]
    expected = frozen_plan(plan["dataset_id"], datetime.fromisoformat(plan["split"]["start"]), plan["source_commit"])
    expected.update(monitor_id=1, config_revision=1)
    require(plan == json.loads(json.dumps(expected)), "Unexpected protocol or target.")
    require(len(result["observations.jsonl"]) == status["checks"], "Final check count mismatch.")
    return plan, result["observations.jsonl"], result["stimuli.jsonl"]


def cohort(plan, records, log):
    series = Series(plan["dataset_id"], "controlled", plan["monitor_id"], plan["config_revision"])
    split = Split(*(utc_us(plan["split"][key]) for key in ("start", "validation", "test", "end")))
    checks, visible = [], {}
    for item in records:
        row = item.copy()
        require(row.pop("dataset_id") == series.dataset_id, "Mixed capture identity.")
        at = utc_us(row.pop("observed_utc"))
        check = Check(us=utc_us(row.pop("checked_at")), **row)
        require((check.monitor_id, check.config_revision, check.source) == (series.monitor_id, series.revision, "automatic")
                and split.start_us <= check.us <= at < split.end_us, "Off-cohort check.")
        require(not checks or (check.id > checks[-1].id and check.us > checks[-1].us
                               and at >= visible[checks[-1].id]), "Noncausal observation order.")
        visible[check.id] = at
        checks.append(check)

    gates = plan["gates"]
    require(log and len({row["run_id"] for row in log}) == 1, "Mixed fixture runs.")
    starts = [r for r in log if r["action"] == "start"]
    ends = [r for r in log if r["action"] == "end"]
    require(len(starts) == len(ends) == 1+len(plan["phases"]), "Incomplete phase ledger.")
    require(starts[0]["mode"] == "healthy" and utc_us(starts[0]["utc"]) <= split.start_us
            and ends[0]["request_offset"] == 0 and ends[-1]["request_offset"] == len(checks)
            and utc_us(ends[-1]["utc"]) >= split.end_us, "Missing independent coverage.")
    events, impulses = [], {}
    for i, (phase, start, end) in enumerate(zip(plan["phases"], starts[1:], ends[1:]), 1):
        mode = phase["mode"]
        phase_id = start["phase"]
        lo, hi = utc_us(start["utc"]), utc_us(end["utc"])
        first, last = start["request_offset"], end["request_offset"]
        delay, status, every = plan["fixture_parameters"][mode]
        require((phase_id, mode) == (end["phase"], end["mode"]) == (i+1, start["mode"])
                and start["delay_seconds"] == delay and start["status"] == status and start["every_nth"] == every
                and start["first_only"] == (mode == "spike") and first == ends[i-1]["request_offset"]
                and 0 <= lo-utc_us(ends[i-1]["utc"]) <= 1_000_000, "Broken stimulus continuity.")
        for actual, offset in ((lo, phase["offset_minutes"]), (hi, phase["offset_minutes"]+phase["duration_minutes"])):
            require(abs(actual - split.start_us - offset*MINUTE) <= gates["max_transition_lag_seconds"]*1e6,
                    "Transition outside frozen tolerance.")
        samples = checks[first:last]
        require(len(samples) >= phase["duration_minutes"]*gates["min_scheduled_fraction"],
                "Insufficient actual scheduled attempts.")
        for n, c in enumerate(samples, 1):
            require(lo <= c.us <= visible[c.id] < hi, "Sample straddles a stimulus transition.")
            if mode == "timeout":
                require(c.is_up is False and c.error_category == "timeout", "Missing actual timeout.")
            else:
                expected = 200 if n % every else status
                require(c.status_code == expected and c.is_up == (expected == 200), "Unexpected HTTP response.")
                if mode == "slow" or (mode == "spike" and n == 1):
                    require(c.response_time_ms is not None and c.response_time_ms >= 1000*delay,
                            "Configured successful delay not observed.")
        if mode == "healthy":
            continue
        key = str(phase_id)
        events.append(Event(key, lo, hi, mode, "fixture-phase-"+key))
        if mode == "spike":
            impulse = [r for r in log if r["phase"] == phase_id and r["action"].startswith("spike_")]
            require([r["action"] for r in impulse] == ["spike_start", "spike_end"]
                    and all(r["request_offset"] == first for r in impulse), "Incomplete impulse evidence.")
            a, b = [utc_us(r["utc"]) for r in impulse]
            require(lo <= a < b <= hi and b-a >= 1e6*delay, "Invalid impulse duration.")
            impulses[key] = dict(start_us=a, end_us=b, duration_seconds=(b-a)/1e6)
    ledger = Ledger(series, utc_us(starts[0]["utc"]), utc_us(ends[-1]["utc"]), "full fixture ledger", tuple(events))
    folds = partition(checks, series, ledger, split)
    counts = {}
    for fold, (_, lo, hi) in zip(folds, split.intervals()):
        times = [r.us for r in checks if lo <= r.us < hi]
        gaps = [b-a for a,b in pairwise([lo, *times, hi])]
        good = [a for a in fold.anchors if components(a) is not None]
        healthy = sum(not any(e.start_us <= visible[a.check_id] < e.end_us for e in fold.events) for a in good)
        require(len(times) >= (hi-lo)/MINUTE*gates["min_scheduled_fraction"] and
                max(gaps) <= gates["max_gap_seconds"]*1e6 and good
                and len(good) >= gates["min_coverage"]*len(fold.anchors), "Insufficient time coverage.")
        if fold.name == "train":
            require(sum(a.values is not None and a.values.failure_fraction == 0 for a in healthy_training(fold))
                    >= gates["min_healthy_training"], "Insufficient healthy fit support.")
        else:
            mechanisms = Counter(e.mechanism for e in fold.events)
            require(healthy >= gates["min_healthy_scored_per_holdout"]
                    and mechanisms["slow"] >= gates["slow_events_per_holdout"]
                    and all(mechanisms[m] >= gates["other_events_per_mechanism"] for m in
                            ("intermittent", "timeout", "spike")), "Insufficient labelled support.")
        counts[fold.name] = dict(checks=len(times), kept=len(fold.anchors), scorable=len(good), purged=fold.purged,
                                 healthy_scorable=healthy, max_gap_seconds=max(gaps)/1e6, events=len(fold.events))
    return series, folds, visible, counts, impulses


def evaluate_run(folder, expected_plan, expected_capture, source_commit, model_version):
    require(isinstance(expected_capture, str) and len(expected_capture) == 64,
            "A physically verified capture digest is required.")
    plan, rows, log = read_evidence(folder, expected_plan, expected_capture)
    series, folds, visible, counts, impulses = cohort(plan, rows, log)
    reports, selected, train_digest = run_comparison(folds, visible, plan)
    for report in reports.values():
        if report["status"] != "selected":
            continue
        impulse_delays = {}
        for event in folds[-1].events:
            if event.event_id in impulses:
                delay = report["test"]["delays_seconds"][event.event_id]
                impulse = impulses[event.event_id]
                offset = (impulse["start_us"] - event.start_us) / 1e6
                impulse_delays[event.event_id] = None if delay is None else delay - offset
        report["spike_alert_seconds_from_actual_impulse"] = impulse_delays
    result = dict(track="controlled_observed", status="completed", plan_sha256=expected_plan, capture_sha256=expected_capture,
                  protocol=plan["protocol"], split=plan["split"], checks=len(rows), counts=counts,
                  impulse_evidence=impulses, models=reports)
    if "isolation_forest" in selected:
        model, threshold = selected["isolation_forest"]
        digest = artifacts.save(folder/"models", model_version, model, dataset_id=series.dataset_id,
                                evidence_track=result["track"], training_sha256=train_digest,
                                threshold=threshold, evaluation=dict(
                                    plan_sha256=expected_plan, capture_sha256=expected_capture, split=plan["split"],
                                    validation_budget=plan["validation_false_alert_budget"],
                                    validation=reports["isolation_forest"]["validation"],
                                    test=reports["isolation_forest"]["test"],
                                    by_mechanism=reports["isolation_forest"]["by_mechanism"]),
                                source_commit=source_commit)
        restored, _ = artifacts.load(folder/"models", model_version, trusted_sha256=digest)
        require(all(model.score(a) == restored.score(a) for fold in folds for a in fold.anchors),
                "Artifact round trip changed scores.")
        result["artifact"] = dict(model_version=model_version, trusted_sha256=digest,
                                  source_commit=source_commit, roundtrip_anchors=sum(len(f.anchors) for f in folds))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--plan-sha256", required=True)
    parser.add_argument("--capture-sha256", required=True, help="receipt digest returned by physical verification")
    parser.add_argument("--model-version", required=True)
    args = parser.parse_args()
    try:
        from scripts.ml_rehearsal import ROOT
        require(not args.folder.resolve().is_relative_to(ROOT), "Use a private evidence directory outside Git.")
        require(not subprocess.check_output(["git", "status", "--porcelain", "--", "ml", "demo/incidents"],
                                            cwd=ROOT).strip(), "Commit scoring sources before publishing an artifact.")
        sha = subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip()
        result = evaluate_run(args.folder, args.plan_sha256, args.capture_sha256, sha, args.model_version)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 0
    except (ValueError, OSError, TypeError, KeyError, IndexError, subprocess.SubprocessError) as exc:
        # Log no raw data or filesystem path.
        print(json.dumps(dict(status="incomplete", error_type=type(exc).__name__,
                              diagnostic=str(exc) if isinstance(exc, EvidenceError) else None)))
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
