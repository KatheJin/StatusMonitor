# Controlled HTTP study and local model artifacts

This offline study asks whether an anomaly scorer can detect a slower service while its checks still return HTTP 200. The four methods share one labelled series, feature version, time split, alert episode definition and validation false-alert budget. Scores and artifacts stay outside the monitoring and recovery processes.

## Run the real-clock experiment

On Windows Docker Desktop, use Python 3.12, a checkout of the scoring code, a local PostgreSQL 16 image and the existing Status Monitor database container. The launcher reads the original cluster identity. All writes go to a fresh database with its own cluster identity, network and named volume. The private output directory is outside Git and restricted to the current Windows user. The capture container has one monitoring worker and the loopback HTTP fixture. The application image used by production is independent.

```powershell
python -m pip install -r requirements-dev.txt
python -m scripts.start_realtime_study
```

Use the run directory printed by the launcher. Set `$run` to that directory, save the initial plan digest separately, and check progress. The container continues when the terminal closes.

```powershell
$meta = Get-Content (Join-Path $run 'run.json') -Raw | ConvertFrom-Json
$pin = (Get-FileHash (Join-Path $run 'plan.json') -Algorithm SHA256).Hash.ToLowerInvariant()
Get-Content (Join-Path $run 'status.json')
docker inspect --format '{{.State.Status}} {{.State.ExitCode}}' "$($meta.project)-capture-1"
```

Allow a few seconds for plan creation. Keep Docker Desktop and the host awake. A completed capture reports file digests and exits with code zero. A stale heartbeat, missing interval, stopped collector or incomplete ledger prevents acceptance. The database, append-only observations and actual fixture transitions remain independently available. A new attempt gets a fresh dataset ID and restarts its warm-up. Do not splice runs across interruptions.

```powershell
$receipt = python -m scripts.verify_realtime_capture $run --plan-sha256 $pin | ConvertFrom-Json
python -m ml.controlled_study $run --plan-sha256 $pin --capture-sha256 $receipt.capture_sha256 --model-version v0.1.0
```

The first command checks the exited capture image, volume, physical cluster identity, original timestamps, URL snapshot equality and every persisted measurement. The second verifies the startup plan digest, completed file digests, independent labels, measured outcomes and coverage before fitting. Run it from the committed version of the scoring sources. Keep the JSON report and returned artifact digest in protected storage. After verification, stop the study database with `docker stop $meta.db_container`. Its run-specific volume can be retained for replay.

## Frozen protocol

The real worker checks once every 60 seconds for 286 minutes. The 36-minute healthy training partition and each 125-minute holdout lose the first 15 minutes of possible anchors. Both holdouts contain two separate eight-minute 400 ms slow-200 events, one 900 ms single-request spike, six minutes of alternating 200/503 and three minutes of timeouts. Healthy recoveries separate events by at least 16 minutes. The test has a different event order. The fixture independently records UTC transition times, request offsets and the actual spike impulse. Recording every committed result's first observation time (approximately 0.5-second polling) bounds how early a detector could have reacted. Feature membership uses the original PostgreSQL timestamp. Event matching and detection delay use the later observed availability time.

The frozen plan records the folds, scenario parameters, threshold grids, forest configuration and a budget of one false alert onset during validation. The engineering reference keeps its threshold of 1. Calibrated methods select solely on validation using the Task 003A tie rules. The held-out fold is evaluated only after all thresholds are fixed. No feasible candidate is reported explicitly. Every partition needs at least 95% of scheduled attempts, 90% scorable retained anchors and maximum sampling gap at most 125 seconds. The protocol requires at least 18 healthy training windows and 40 scorable healthy anchors per holdout. The verifier also checks actual stimuli, recovery checks, phase continuity, expected attempts by phase and every single-request impulse. Failed gates prevent training and prevent a completed comparison.

## Interpreting the scores

- **Fixed / calibrated fixed** use the five engineering feature scales. Only the latter chooses a multiplier on validation.
- **Median/MAD** measures one-sided deviations from the frozen healthy reference using the same stable floors as Task 003A.
- **Isolation Forest** fits 64 trees on healthy training windows at seed 314159, sampling at most 128 windows per tree. Each retained training window must have a known zero failure fraction and independent healthy context. Two missing indicators accompany the five input features. Missing successful latency or latency change uses the corresponding training median. An unknown outcome fraction or an unready window receives no score. A fully failed window receives severity 1 by an explicit guard. Other scores equal the negative of scikit-learn's `score_samples`. Larger means more anomalous. Healthy-only training can make failure features constant, and the tree splits can saturate outside the observed range.

The comparison reports event hits, recall, duplicate alert onsets, delay, scorable coverage and false episodes per reviewed healthy monitor-day. It also reports results separately for slow 200, spike, intermittent 503 and timeout. Delay for a spike is reported from the armed phase start and from the actual injected impulse. A later episode during recovery counts according to its onset. Inference and training costs include wall time, process CPU time and peak Python allocations during the measured operation. Native allocations and total process RSS are outside the memory measurement. Inference includes feature-to-score conversion and packaging of observations, with already-extracted features. Cold training can include import costs. Independent chronological events give more information than treating overlapping windows as independent samples.

## Evidence tracks

| Track | Evidence and use |
| --- | --- |
| Synthetic calculation | Deterministic unit fixtures test score direction, estimator parity, split isolation, event accounting, missing values, trust checks and round trips. |
| Virtual cadence | `python -m scripts.verify_ml_evaluation` uses real loopback HTTP measurements and a new physical PostgreSQL database. Its separate four-method calculation uses projected one-minute timestamps. |
| Real-time controlled | The full capture uses original event and check clocks. The real worker persists each measurement. The frozen protocol gates determine eligibility. |
| Natural monitoring | The production worker continues on its authorized revision. Use `python -m ml.profile --json` and `python -m ml.replay` for health and coverage. Natural model quality requires an independently reviewed ledger and sufficient days and events. |

## Artifact trust and versioning

A version such as `v0.1.0` identifies an immutable JSON file in the private run directory. It contains the fitted tree nodes, training medians, effective sample count, configured sample limit, seed, tree count, feature order/version, evaluation summary, training cohort digest, dataset identity, dependency versions and scoring source commit. The forest has a payload checksum and the entire file has a SHA-256 digest. The training cohort digest covers the ordered eligible anchor identities, quality and feature values. Each artifact records the cutoff dates and evidence plan in its evaluation summary for the controlled study.

```python
from ml.artifacts import load

model, metadata = load(private_model_dir, "v0.1.0", trusted_sha256=approved_digest)
score = model.score(formal_feature_result)
```

Obtain the approved digest from a separately trusted operator record. A checksum stored beside a substituted model cannot establish trust. The loader verifies size and digest before parsing data, checks schema and tree structure, and reconstructs only the supported numeric scorer. No pickle or executable serialization is accepted. An exact repeated publication reuses the immutable file; two different payloads cannot reuse a version. No serving endpoint or production registration is involved.

The numerical parity tests compare exported trees against the fitted estimator's score on training and unseen inputs. For the upstream score convention and persistence trust model, see the [Isolation Forest API](https://scikit-learn.org/1.7/modules/generated/sklearn.ensemble.IsolationForest.html) and [model persistence guide](https://scikit-learn.org/1.7/model_persistence.html).

## CI

Pull requests and pushes to main run Python 3.12 regression tests and initialize a dedicated PostgreSQL 16 service. The job checks Alembic, inserts a short deterministic synthetic history, and exercises the physical profile and replay paths. Model fit, calibration, trusted load and score parity run in the regression suite. Long-clock runs are separate operator acceptance tasks.

## Local acceptance evidence

The first real-clock run persisted 286 automatic checks. All 286 rows matched their protected transcript and target snapshot in physical PostgreSQL. There were 274 HTTP 200 responses, six 503 responses and six timeouts. Inter-check intervals ranged from 59.980 to 59.999 seconds. The two measured spike impulses lasted 0.9007 seconds each. The capture exited successfully but the independent ledger ended 1.075996 seconds before the frozen UTC test boundary. The evaluation gate rejected the dataset before training. Capture completion and evaluation acceptance have separate meanings.

The controller now schedules boundaries against UTC and uses the monotonic clock to detect discontinuities. A second fresh run with the same event plan persisted 54 checks before Windows idle sleep interrupted sampling. The controller rejected the clock jump and exited. The partial database and ledgers were retained separately. Neither run contributed training data, held-out metrics or a controlled model artifact. No comparison for slow HTTP 200 on real time is available from these runs.

The separate quick PostgreSQL fixture produced 130 HTTP checks and zero eligible windows on its original clock. Its **virtual-cadence calculation** had 27 retained test anchors and three test events (one spike, one timeout and one intermittent failure). A single healthy-time false alert corresponds to 84.71 per healthy monitor-day, or 53.33 per whole reviewed monitor-day, because the test exposure is short.

In validation and test output, `false_alerts_per_healthy_day` uses `healthy_days` (17 reviewed healthy minutes here). `false_alerts_per_monitor_day` uses `reviewed_monitor_days` (all 27 retained minutes, including 10 labelled event minutes). Both share the same false episode numerator. The warm-up period is excluded from both denominators.

| Method | Validation-selected threshold or fixed reference | Test events detected | False episodes | Median delay of hits on virtual clock | Scorable coverage | Duplicate episodes |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Fixed | 1 | 1/3 | 0 | 180 s | 27/27 | 0 |
| Calibrated fixed | 1 | 1/3 | 0 | 180 s | 27/27 | 0 |
| Median/MAD | 10 | 1/3 | 0 | 180 s | 27/27 | 0 |
| Isolation Forest | 0.60 | 0/3 | 1 | undefined | 27/27 | 0 |

The three baseline hits were the intermittent failure. All four methods missed the spike and timeout. Slow successful responses occurred in virtual validation only. On this Windows run, forest fitting took 8.27 s wall time and 7.36 s process CPU including cold imports and tracing, with 53.55 MiB of peak Python allocations. Scoring took 0.132 ms per retained anchor, compared with 0.020–0.022 ms for the baselines. These calculation timings and event counts cannot establish natural-monitoring accuracy or a production latency budget.
