# Offline baselines and event evaluation

Task 003A evaluates a single independently reviewed dataset, monitor and recorded configuration revision per run. It reads committed checks from an export and calls the same `http-checks-v1` replay used by the readiness tools. The production API and worker do not run a model. A separate operator ledger identifies ownership, natural operation or controlled experiments. Automatic check provenance alone cannot identify a natural incident.

## Reproduce the controlled acceptance

```powershell
python -m pytest -q tests/test_ml_evaluation.py
python -m scripts.verify_ml_evaluation
```

The second command needs Docker Desktop, the project's Python environment and the local `postgres:16` image. It creates an empty, uniquely named Compose project, a dedicated volume, random clone credentials and a loopback port. It checks the physical cluster identity and empty schema before migration. The only target is the verifier's own loopback HTTP server. The verifier stops its database on exit and retains the volume and an output directory under the host temporary directory.

The run persists 130 real HTTP attempts using the application checker, with 7 HTTP 503 responses, one timeout and a final healthy phase. It reads those rows back from PostgreSQL and verifies the measured pre-header delays and outcomes. The event log records UTC interval edges, stimulus parameters and request offsets independently of HTTP results. The one-shot spike also records the actual injection start and end. The default incident demo retains its original healthy/failed file control.

The verifier runs quickly, so its raw timestamps may produce zero 15-minute windows. For a second, explicitly time-compressed **calculation test**, it maps the measurements onto a virtual one-minute cadence in memory. Independent phase offsets map the labels to that same clock. Original database timestamps stay intact. `study.json`, `checks.jsonl`, `stimuli.jsonl` and `evaluation.json` are written outside Git. Replay the saved calculation with:

```powershell
python -m ml.evaluate <output-directory>/study.json <output-directory>/checks.jsonl
```

For a separate wall-clock experiment, use the following command with a **new** local ledger path. It prints the loopback target, holds each phase for the configured duration and returns to healthy. Use a disposable collector to probe that target. Readiness probes at `/ready` do not advance the scenario. A 60-second collector requires longer phases or sessions to measure sustained changes, allow window warm-up and separate events.

```powershell
python -m demo.incidents.fixture --experiment-log "$env:TEMP/new-stimuli.jsonl" --phase-seconds 300
```

## Inputs and independent evidence

The study manifest requires:

- `feature_version` set to `http-checks-v1`. The `series` object contains `dataset_id`, `dataset_kind` (`synthetic`, `controlled` or `natural`), `monitor_id` and positive `revision`.
- `time_basis` in both the manifest and the independent ledger must match. The report carries this field forward. Use `observed_utc` for natural history and `virtual_cadence` for an explicitly projected clock.
- `split` with explicit UTC `start`, `validation`, `test` and `end` timestamps. Adjacent phases are half-open intervals.
- `labels` with independently declared `series`, `reviewed_from`, `reviewed_to`, `review_ref` and `events`. The review must cover the **entire** interval, including confirmed healthy periods. Each event has a unique `id`, inclusive `start`, exclusive `end`, `mechanism` and `evidence_ref`. The operator supplies independent fixture or incident-review evidence. CheckResult flags, detector decisions and model alerts cannot establish ground truth.
- A prespecified positive `threshold_grid` and integer `validation_false_alert_budget` in alert episodes over that validation interval. Set both before viewing test results.

Each checks JSONL row contains `dataset_id`, `id`, `monitor_id`, UTC `checked_at`, `source`, `config_revision`, `is_up`, `status_code`, `response_time_ms` and normalized `error_category`. Exclude URLs, credentials and raw network exceptions from exports. Use a single immutable snapshot. The CLI rejects a different dataset identity. Partitioning selects only automatic checks at the specified revision. Legacy history cannot enter scoring. Keep production exports and ledgers in protected storage outside Git.

## Baselines and leakage controls

| Output | Definition |
| --- | --- |
| `fixed` | Predeclared severity threshold 1. Divide latency median, recent median increase, failure fraction, observed 5xx fraction and timeout fraction by 500 ms, 200 ms, 0.20, 0.10 and 0.10 respectively. Use the largest positive ratio. |
| `fixed_calibrated` | Same engineering score, with a single frozen multiplier selected on validation. |
| `median_mad` | Fit each feature's median and median absolute deviation on healthy training windows. Score the largest positive deviation divided by `max(1.4826 × MAD, floor)`. Floors in feature order are 10 ms, 10 ms, 0.02, 0.02 and 0.02. |

The robust reference is frozen after training. It needs at least five valid training values per component. Both methods skip missing latency components on all-failure windows and abstain when coverage or the failure fraction is unavailable. The same anchors and missing-value policy apply to both. A future scorer can implement `Scorer.score(FeatureResult) -> float | None` and use `score_fold`, `calibrate` and `evaluate` without changing check collection.

Each split starts feature history from scratch and discards anchors before `partition_start + 15 minutes`. This keeps raw members of an evaluated window inside its own phase. Duplicate primary keys and IDs that regress across phase boundaries are rejected. Within a phase the existing timestamp and anchor-ID cutoffs still apply. Events must fit wholly inside a retained interval. Choose or reject a split using the prespecified label schedule and coverage requirements. Training excludes every anchor whose lookback intersects a labelled event, including residual fault evidence during recovery.

Validation calibration requires scorable healthy and event time. Among thresholds inside the false-alert budget it maximizes detected events, then minimizes false alerts, median detection delay and finally selects the highest remaining threshold. Infeasible budgets fail explicitly. The uncalibrated reference keeps threshold 1 even when it exceeds the validation budget. Test labels are used for final evaluation only. Dataset identities, UTC evidence and immutable cohort selection remain operator responsibilities.

## Reading event metrics

A score at or above threshold starts an alert episode. Consecutive positive scores belong to one episode until a negative or missing score, or a gap strictly longer than 120 seconds. Only the onset matches an event. A persistent alert that started before a fault remains a false alert and does not earn credit for that fault. A later onset inside an already detected event counts as a duplicate. Overlapping labels are rejected to avoid ambiguous credit.

Report event recall as detected events divided by all reviewed events, including misses during unscorable periods. Detection delay is the elapsed time from the independent event onset to its first matched alert onset. The report includes per-event delays, null for misses and the median over detections. False-alert rate divides false episodes by reviewed healthy wall time in monitor-days. Scorable coverage divides scored anchors by retained observed automatic anchors, and the report lists purged warm-up anchors separately. Pair these figures with Task 002A sampling gaps: a silent worker contributes no anchors. Empty denominators produce null.

Use the controlled run to verify bookkeeping, isolation and feature reuse. Delays calculated on its virtual timeline and results from repeated fixture requests cannot estimate production model quality. Natural evaluation still needs reviewed independent events, sufficient stable history and held-out healthy time.
