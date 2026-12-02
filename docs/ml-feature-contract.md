# HTTP check feature contract v1

Run `python -m ml.replay` from the repository root with the project's Python environment and the existing PostgreSQL settings. The CLI prints an aggregate JSON report with the snapshot time, Alembic revision, feature version and order, scope, anchor statuses, defined-value counts and coverage by monitor. Exit 0 means the scan completed. A failed scan exits 2 with a sanitized error type and no partial counts. An empty successful scan reports zero anchors. The command uses the same schema checks, UTC read-only repeatable-read transaction, timeouts and server-side cursor as [the readiness profiler](ml-data-readiness.md).

## Inputs and point-in-time selection

The input is a committed CheckResult identified by its database, monitor and primary key. Use the recorded timestamp in integer microseconds since the Unix epoch, outcome, HTTP status, duration in milliseconds and normalized error category. The current schema also supplies the recorded source and configuration revision. Use historical CheckResult provenance even if the Monitor has since changed. IDs, timestamps and provenance identify the observation and its context. They are excluded from the numeric vector.

For an anchor with event time `t` and ID `a`, apply all of these rules:

1. In the default `formal` scope, require `source == "automatic"` and a positive integer revision, for both the anchor and its history. Restrict history to the same monitor and revision. A missing timestamp disqualifies the anchor.
2. Include events in `(t - 15 minutes, t]` with ID at most `a`. Count the anchor once. Both bounds apply even when ID order differs from timestamp order. A tie on timestamp admits only IDs up to the anchor.
3. Require observations in at least ten distinct UTC calendar minutes, computed by integer floor division. Repeated checks in one minute contribute one minute of coverage and each contributes an attempt to the feature denominators.
4. Record the largest gap between adjacent members inside the window. Task 002A reports continuous runs split at gaps over 120 seconds separately. The gap measurement leaves the coverage rule unchanged.

The `legacy_diagnostic` scope accepts only missing source **and** missing revision, or the migration tag `("legacy", 0)`. These two groups stay separate. The CLI selects diagnostic scope on `386bf61684e4` and formal scope on `a02_incidents`. On the old schema `formal_covered` is null because provenance cannot be established. On the current schema an all-legacy dataset yields a measured zero in formal scope. A diagnostic vector remains diagnostic even when all five values are present.

## Vector and quality

`http-checks-v1` fixes the ordered vector below. Latencies describe the checker's measured attempt through receipt of the response headers. A successful check uses the persisted `is_up` flag. The existing checker treats HTTP 200–399 as UP. All fractions are in [0, 1].

| Position | Feature | Definition |
| --- | --- | --- |
| 1 | `success_latency_p50_ms` | Median of finite, nonnegative durations from successful checks in the 15-minute window. Zero is valid. Null if none qualify. |
| 2 | `success_latency_p50_delta_5m_ms` | Median of successful durations in `(t - 5 min, t]` minus feature 1. Positive means slower recent responses. The short window is a subset of the admitted members and needs at least one valid success. |
| 3 | `failure_fraction` | Number of explicit DOWN outcomes divided by all attempts in the window. Null when any outcome is unknown. |
| 4 | `http_5xx_fraction` | Attempts with an observed HTTP status 500–599 divided by all attempts, including those that received no response. |
| 5 | `timeout_fraction` | Attempts with the checker's normalized error category exactly equal to `timeout`, divided by all attempts. Other transport failures still count toward the denominator. |

Medians for even counts average the two center values. A missing status contributes no observed 5xx and a missing error contributes no observed timeout. A window containing only failed checks can therefore retain failure information while both latency features are null. The extractor preserves missing values without using zeros, imputations, or data from later anchors.

| Anchor status | Output |
| --- | --- |
| `ineligible` | A reason identifies an excluded source, unverified revision, mismatched diagnostic scope or missing timestamp. Quality and vector are absent. |
| `insufficient_data` | Fewer than ten covered minutes. Quality is available, vector is absent. |
| `partial_features` | Coverage passed. At least one feature is null. Available components and quality are retained. |
| `complete` | All five components are defined for the reported scope. |

Quality contains attempt count, distinct minutes, maximum internal gap in seconds (null for a single observation), known outcomes, successes, and valid success durations in each lookback. For example, a median based on one valid duration among ten successes is defined and its support count is one. The counts allow a downstream model to declare its own minimum support and missing-value policy. Training eligibility also needs provenance, independence of events and held-out coverage.

## Reuse in offline and shadow processes

```python
from ml.features import extract_at, replay

# Same immutable Check inputs and visibility snapshot for both calls.
single = extract_at(anchor, context)
for result in replay(checks_ordered_by_monitor_time_id):
    if result.check_id == anchor.id:
        assert result == single
```

`extract_at` accepts context in any order. Supply every potentially eligible committed row in the lookback. It uses the supplied anchor's values, so the context can include or omit that same row. Check IDs must identify immutable observations within the source database. `replay` expects one ordered stream by monitor, then UTC timestamp and ID. It retains the active 15-minute history of one monitor and calls the same extractor for each anchor. Task 002A's optimized minute-bucket counter uses the same boundaries and coverage constants without calculating features.

A future independent shadow worker can read one committed anchor and its bounded context in a common snapshot and call `extract_at`. Query by monitor, recorded revision, automatic source, both event-time bounds and the ID cutoff. An ID-ordered consumer must query the context relative to **each anchor's timestamp**. Retaining only the latest 15 minutes seen so far would lose context for a backdated anchor. Applying this contract after the anchor has been observed supports detection at check time. Evaluating a forecast of that same check's outcome would require a different input cutoff.

PostgreSQL sequence IDs alone cannot reconstruct transaction visibility across writers. The current official checker locks the monitor row through the check and commit, serializing its official writes per monitor. Imports, external writers and cross-monitor transactions can still expose lower IDs later. Equality across replay and single-anchor extraction requires the same visible members. For a future shadow worker, persist the vector/version and input evidence or snapshot manifest at scoring time, reconcile late commits per monitor, and retry incomplete processing before acknowledging it. Historical replays of a later snapshot cannot prove the exact inputs visible in an earlier live decision.

A feature artifact should identify the source dataset, scope, anchor ID, recorded revision, feature version and order. Bump the version when changing membership, provenance rules, feature order, units, formulas or missing-value behavior. Fit any future imputation or scaling using the training partition only. Fixed thresholds, statistical baselines and Isolation Forest should share the same anchors, missing-value policy, held-out events and alert budget.

With `k` observations in the busiest active lookback, replay uses O(k) working memory and up to O(k log k) time per anchor for exact medians and gap ordering. The CLI also retains O(number of monitors) aggregate counts. PostgreSQL may sort the history and holds its read snapshot until the scan finishes. The statement timeout applies per command or cursor fetch. Measure on a restored copy before scaling to dense histories.

## Verification

```powershell
python -m pytest -q tests/test_ml_features.py tests/test_ml_profile.py
python -m pytest -q scripts/verify_ml_replay.py
python -m ml.replay
```

Run the PostgreSQL verification command in its own process. The regular test suite installs dummy database credentials during collection. The separate verification reads the same settings as the replay CLI. It compares batch and ID-ordered extraction for up to 2,000 real anchors and exercises the current SQL projection using a SELECT-only synthetic fixture. The default unit tests include a hand-calculated vector, randomized out-of-order IDs, timestamp ties, revision and source isolation, duplicate minutes, failure-only windows and interrupted scans.

The 2026-12-02 read-only legacy snapshot contained 1,596 anchors across eight monitors and eight UTC dates. Of these, 405 lacked minute coverage, 1,054 had five defined values and 137 had partial values. All 137 partial windows contained only failed checks. Task 002A and v1 agreed on all 1,191 covered anchors by monitor. Batch and single-anchor results matched exactly across all 1,596 anchors. A separate PostgreSQL calculation verified attempt counts, minute coverage and available feature values with a floating-point tolerance of 1e-12. The physical database remains on the legacy schema. See the [Task 002C collection and migration plan](ml-data-collection-plan.md) for the next acceptance gate.
