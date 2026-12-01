# ML data readiness assessment

Run the host-side CLI from the repository root with the project's Python environment and existing PostgreSQL settings. It uses the installed psycopg dependency and reads the database directly. Only the database needs to be running. If the database uses a custom published port, the host-side `POSTGRES_PORT` must match it.

```powershell
python -m ml.profile
python -m ml.profile --json
```

The text report and JSON go to standard output. Exit code 0 means that all statistics completed, including an empty or insufficient dataset. Exit code 2 means that the assessment could not complete. Use the status before interpreting counts.

| Status | Meaning |
| --- | --- |
| `database_unavailable` | The configured connection could not be established. No row count is known. |
| `unsupported_schema` | The Alembic revision is missing, ambiguous or unsupported, or the required column names or types disagree with the migrations. Only a single recognized revision is printed. |
| `empty` | The supported schema contains zero CheckResults. Monitors can still exist. |
| `data_available_but_insufficient` | History exists. No formal candidate windows could be confirmed, including when provenance is unavailable. |
| `candidates_available` | At least one automatic same-revision window passes the time-coverage rule. Model evaluation still requires independent events and held-out coverage. |
| `partial`, `failed` | A query, connection or count check failed during the assessment. Only completed sections are present. The report lists incomplete sections and a diagnostic. |

## Snapshot and compatibility

One connection runs one `REPEATABLE READ READ ONLY` transaction in UTC. The report includes the snapshot time, transaction settings and the actual Alembic revision. The connection timeout is four seconds, the statement timeout ten seconds and the lock timeout 1.5 seconds. The transaction ends with a rollback. A timeout aborts the assessment. Rerunning the CLI starts a new snapshot. Completed sections are never combined with a later retry.

| Alembic revision | Available evidence |
| --- | --- |
| `386bf61684e4` | Raw CheckResult history per monitor. The source, revision, URL snapshot and formal candidate counts are unavailable. JSON uses `null` for unavailable statistics. |
| `a02_incidents` | The CLI checks for the provenance columns in the actual schema. It reports source and revision counts, including legacy rows and revision zero. An automatic check with a positive recorded revision can contribute to a formal window. Historical positive revisions are assessed separately, including revisions that are no longer active. |

Before reading history, the CLI checks the PostgreSQL catalog for the built-in column types used by the two migrations. A mismatched type, including a user-defined domain, produces a diagnostic naming the expected field without exposing the stored value or the unexpected type name. A time outside the supported conversion range ends the assessment with a failure report and exit code 2.

The CLI does not import the application's current ORM models or run migrations. It reads numeric IDs, counts missing URL snapshots and reports a bounded list of error and source categories. Unrecognized categories appear as `other`. Monitor names, target URLs, raw error strings and connection credentials are omitted.

## How to read the figures

- **Inventory and quality.** The monitor inventory includes monitors without checks. The UP and DOWN percentages use all checks as their denominator. Status and error distributions include missing HTTP responses and absent errors. Missing outcome, timestamp, latency and provenance values are counted separately when their columns exist. Failure concentration uses all DOWN checks as its denominator.
- **Latency.** Successful responses and failed attempts have separate distributions in milliseconds. Negative, non-finite and missing durations are excluded from quantiles and counted in the quality section. Each distribution reports its usable sample count. p50, p95 and p99 use linear interpolation at rank `(n - 1) × p`. Empty distributions and undefined percentages are null.
- **Sampling.** A `raw` series includes all checks for one monitor. Current schemas also have a `revision` series for all sources within each positive revision and an `automatic` series within that revision. Add totals within a single scope because the scopes overlap. Adjacent intervals are ordered by UTC timestamp and then check ID. Gaps strictly over 120 seconds split continuous runs. Gaps over 300 seconds and intervals under 30 seconds are counted separately. Longest run means elapsed time between its first and last check. One timestamp yields a zero-second run and no interval distribution.
- **Temporal coverage.** Each check anchors a sliding interval `(t − 15 minutes, t]`. Count distinct UTC calendar minutes containing a check from that series with ID no greater than the anchor. At least ten distinct minutes qualify. Equal timestamps use ID order. A sliding window can intersect parts of two boundary minutes. Dense sampling in one minute contributes one minute. The separate gap statistic does not reset or veto a window. Window percentages use all anchors in the corresponding scope.
- **Eligibility.** The readiness section reports raw temporal windows, automatic-source count, positive-revision count, their intersection (formal anchors), and formal windows. Old-schema counts for eligibility are unknown. On a supported current schema with only legacy checks the formal count is a measured zero. Automatic provenance identifies a check writer. Both a real deployment and an isolated experiment can run that writer. The database does not establish natural versus injected faults. Candidate windows overlap and do not establish an independent event count or a fair train/test split.

The history pass independently counts automatic anchors with a positive revision for each monitor and revision pair. Sampling and readiness are published only after those group counts and the interval groups reconcile. A missing, extra or mismatched formal group produces `partial` and exit code 2.

## Actual report excerpt

Read-only run on 2026-12-01, snapshot `08:59:46 UTC`, against PostgreSQL 16.15. Selected lines from the text report follow.

```text
Status Monitor data readiness | data_available_but_insufficient
  revision = "386bf61684e4"
  configured_monitors = 8
  monitors_with_history = 8
  monitors_without_history = 0
  checks = 1596
  utc_dates = 8
  up = 1379
  down = 217
  error_category_counts = {"none": 1379, "ConnectError": 215, "timeout": 2}
  temporal_windows = 1191
  temporal_pct_of_anchors = 74.62
  formal_windows = null
  provenance = "unverified"
```

The UP p50/p95 were 97.22/919.87 ms and the DOWN p50/p95 were 26.41/43.60 ms. The eight monitor totals and raw window counts reconciled with the preflight. These observations describe one database snapshot. An isolated synthetic fixture belongs only in software verification.

## Cost and verification

The CLI makes a fixed number of streaming passes. PostgreSQL sorts observations for series and exact quantiles, returning only the interpolation endpoints per distribution. A named cursor transfers up to 1,024 records per fetch. Candidate-window logic keeps timestamp/ID minima in minute buckets for the last 15 minutes of one series. Client memory depends on peak density in that interval, report group counts and observed dates. On the current schema a positive-revision automatic check participates in three reporting scopes.

Large histories can require disk-backed database sorts and an extended read snapshot. A statement timeout applies to an individual command or cursor fetch, not the whole CLI invocation. A long snapshot can delay vacuum cleanup. For a larger deployment, first measure resource use on a restored copy or read replica. The CLI does not add indexes or sample away historical gaps.

```powershell
python -m pytest -q tests/test_ml_profile.py
python -m pytest -q
```

The focused suite uses in-memory SQLite fixtures, with integer UTC microseconds and SQLite's infinity literal. It exercises both column layouts, the shared grouping and rank SQL, window logic and failure reporting. PostgreSQL isolation, named cursors and real legacy data are verified separately with the CLI. A read-only PostgreSQL check also exercised the current queries with twelve inline fixture rows. It produced three temporal windows and one formal window, and excluded two non-finite durations. The physical database used for this assessment remained on the legacy revision.
