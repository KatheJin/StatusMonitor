"""Evaluate one independently reviewed series: python -m ml.evaluate STUDY.json CHECKS.jsonl."""
import argparse
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
import json
from pathlib import Path

from ml.evaluation import Event, Ledger, Series, Split, compare
from ml.features import FEATURE_VERSION, Check


def utc_us(value):
    stamp = datetime.fromisoformat(value)
    if stamp.utcoffset() != timedelta():
        raise ValueError("Use an explicit UTC timestamp.")
    delta = stamp - datetime(1970, 1, 1, tzinfo=timezone.utc)
    return (delta.days * 86400 + delta.seconds) * 1_000_000 + delta.microseconds


def read_study(study_path, checks_path):
    study = json.loads(study_path.read_text(encoding="utf-8"))
    if study["feature_version"] != FEATURE_VERSION:
        raise ValueError("Unexpected feature version.")
    series = Series(**study["series"])
    split = Split(*(utc_us(study["split"][key]) for key in ("start", "validation", "test", "end")))
    labels = study["labels"]
    clock = study["time_basis"]
    if clock not in ("observed_utc", "virtual_cadence") or labels["time_basis"] != clock:
        raise ValueError("Check and label clocks must match.")
    if series.dataset_kind == "natural" and clock != "observed_utc":
        raise ValueError("Natural evaluation requires observed UTC time.")
    events = tuple(Event(e["id"], utc_us(e["start"]), utc_us(e["end"]), e["mechanism"], e["evidence_ref"])
                   for e in labels["events"])
    ledger = Ledger(Series(**labels["series"]), utc_us(labels["reviewed_from"]), utc_us(labels["reviewed_to"]),
                    labels["review_ref"], events)

    def read_rows(lines):
        for line in lines:
            row = json.loads(line)
            if row.pop("dataset_id") != series.dataset_id:
                raise ValueError("Mixed dataset identities.")
            row["us"] = utc_us(row.pop("checked_at"))
            yield Check(**row)

    def rows():
        with checks_path.open(encoding="utf-8") as inp:
            yield from read_rows(inp)
    return study, series, ledger, split, rows()


def evaluate_files(study_path, checks_path):
    study, series, ledger, split, rows = read_study(study_path, checks_path)
    results = compare(rows, series, ledger, split, thresholds=study["threshold_grid"],
                      max_false_alerts=study["validation_false_alert_budget"])
    clock = study["time_basis"]
    return dict(evaluation_version="event-eval-v1", feature_version=FEATURE_VERSION, time_basis=clock,
                series=asdict(series), split=study["split"],
                threshold_grid=study["threshold_grid"], validation_false_alert_budget=study["validation_false_alert_budget"],
                models={name: dict(threshold=r["threshold"], validation=asdict(r["validation"]),
                                   test=asdict(r["test"])) for name, r in results.items()})


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("study", type=Path)
    parser.add_argument("checks", type=Path)
    args = parser.parse_args()
    try:
        result = evaluate_files(args.study, args.checks)
        print(json.dumps(result, indent=2, allow_nan=False))
    except (OSError, KeyError, TypeError, ValueError, OverflowError) as exc:
        print(json.dumps({"status": "failed", "error_type": type(exc).__name__}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
