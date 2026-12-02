# Task 002C plan for migration and data collection

This is a proposed runbook. The live upgrade, backup, collection and fault experiments each require the operator's approval before execution. Task 002B exercised only read-only database access. Keep the existing PostgreSQL volume intact throughout.

## 1. Identify the source and establish a restore point

- Record the Git SHA, Compose project, PostgreSQL server version, database name, actual volume mount, Alembic revision and UTC cutoff. Confirm all write paths are quiescent, including host-side processes and the API, worker and detector. Plan a maintenance window long enough to resolve a failed upgrade.
- Record a read-only baseline with `python -m ml.profile --json` and `python -m ml.replay`. Capture per-monitor counts, ID bounds, UP/DOWN totals and coverage. For the restore drill compute a deterministic checksum over the original columns in primary-key order using a canonical UTC/binary representation. Keep only the digest in the comparison report. Protect these records and the dump outside Git.
- Take a PostgreSQL 16 custom-format dump of the selected database. For Windows PowerShell, write the binary archive with `pg_dump --format=custom --file=<unique-container-path>` inside the verified db container, explicitly selecting its database and user. Use `docker cp` to copy it to protected host storage. Keep credentials out of commands, logs and source control. Record the archive size and SHA-256 with `Get-FileHash -Algorithm SHA256`. A dump contains sensitive original data, including monitored URLs.
- Require a nonempty backup, successful archive listing with `pg_restore --list`, and a successful restore drill before requesting the live upgrade. Set retention and restricted access with the operator. Back up any separately managed roles or deployment settings needed for disaster recovery.

## 2. Rehearse on an isolated restored copy

1. Choose a unique Compose project, unused loopback database/API ports and a **new** project-scoped database volume. Inspect resolved configuration and the actual mount before restoring. Start only the clone database. The normal Compose stack includes fixed Grafana/Prometheus ports and migration dependencies, so starting the entire stack would defeat isolation.
2. Restore to an empty database on the clone with the matching PostgreSQL client, `pg_restore --exit-on-error --single-transaction --no-owner` and explicit connection/database selection. Verify revision, counts and checksums against the cutoff **before** any migration. Preserve the original database and the dump.
3. Pin the migration target to `a02_incidents`. On the clone run `python -m alembic upgrade a02_incidents` using only the clone's configuration. The path from `386bf61684e4` passes through `a01_remediation`. Confirm one Alembic head at the target, the expected table/column/index shapes, and unchanged IDs, original-column checksums and counts.
4. Existing checks should all have `source=legacy`, `config_revision=0`, and null `check_url`. Existing monitors start at revision 1. The profiler should retain the old **raw** window count and report zero formal windows until new automatic evidence exists. The formal replay should exclude every migrated anchor.
5. In the disposable environment only, use the real worker and a controlled endpoint to collect at least ten distinct minutes of automatic checks on one revision. Include a manual check and change the target URL to create another revision. Verify provenance, failure/timeout handling, formal window warm-up and isolation across the change. Compare formal candidate totals and per-anchor features with Task 002A and the v1 tests. Run the existing Incident acceptance against its own disposable project and verify isolation before starting it.
6. Record actual downtime, restore time, migration duration, isolation identities, discrepancies and retained evidence. Stop on any mismatch. Get separate approval for a live change only after this drill succeeds.

## 3. Controlled live upgrade

Reconfirm target identity, the approved commit, quiescent writers and backup freshness. Obtain a fresh restorable backup if the baseline moved. Use the pinned migration in the maintenance window with only the database running. Recheck revision, original-column checksums, provenance defaults and raw/formal counts **before** restarting any authorized writer. Archive an acceptance record with the snapshot times and verification outcomes.

If anything fails, keep writers quiescent, preserve the database and logs, and inspect the actual committed Alembic state. A side-by-side restore of the verified backup allows comparison before an authorized cutover. Do not downgrade automatically, overwrite the existing volume, or redirect clients to an older cutoff while post-cutoff writes remain unaccounted for.

## 4. Prospective collection and acceptance

- Agree on owned, non-sensitive targets and a stable monitor/revision. Record the project/dataset identity, UTC start/end and planned maintenance separately. Run a single authorized worker at the existing 60-second cadence. Manual retries, legacy rows and missing observations remain identifiable. A silent worker creates a sampling gap rather than a DOWN result.
- As a first collection checkpoint aim for seven consecutive UTC days on at least one stable revision, at least 90% of expected automatic checks over the agreed active interval, and at least 90% of those automatic anchors passing formal minute coverage. These proposed operational thresholds can trigger further collection. They provide no model-quality guarantee.
- Re-run the profiler and feature replay on controlled snapshots. Report expected versus observed attempts, actual UTC days, gaps over 120 seconds, longest continuous run, formal windows per revision, and complete/partial/undefined feature counts. Investigate duplicate collectors and abnormal density separately: excess rows can inflate an attempt ratio. Review coverage per day and distinct occupied minutes alongside counts.
- Archive a reproducible input manifest with dataset identity, snapshot/cutoff, feature version, monitor/revision and eligible anchor IDs or checksum. Separate natural history, controlled experiments and unverified legacy history throughout analysis. Use an immutable copy for evaluation if the live dataset will keep changing.

## 5. Fault experiments and evaluation gate

Use only an explicitly approved disposable HTTP fixture and separate volume. The current incident fixture supports healthy 200 and failing 503. Delayed headers and intermittent response modes are proposed additions to that fixture for a later task. Keep the real monitor and recovery paths untouched.

| Scenario | Evidence to collect |
| --- | --- |
| Stable healthy baseline, then recovery | Confirm successful latency support and observed failure fractions before and after the event. |
| Sustained and intermittent HTTP 503 | Observe 5xx and failure fractions, incomplete latency during all-failure windows, and dilution during recovery. |
| Slow successful response | Delay headers below the checker's five-second timeout. Capture a latency increase with a successful status. |
| Read timeout | Delay headers beyond the timeout. Confirm persisted DOWN and the normalized timeout category. |
| Interrupted collector on the clone | Record the period without attempts and verify minute coverage/maximum gaps. Keep collection outages distinct from service failures. |

Maintain an external UTC event ledger with experiment ID, target/revision, planned and actual onset/end, fault mechanism, independent fixture evidence, recovery time and deviations. Avoid URLs, credentials or payloads in shareable reports. Repeated adjacent windows from one injected outage count as one event. Do not label ground truth solely from the same check outcomes used as features.

Repeat mechanisms in separated sessions and reserve entire later sessions/events for evaluation. At each chronological partition boundary, discard evaluation anchors whose 15-minute context overlaps the previous partition. Keep whole events, including recovery, on one side. Fit preprocessing on training data only. Agree on an event recall target, false alerts per monitor-day, detection delay and coverage of partial windows before comparing the fixed threshold, statistical baseline and Isolation Forest. If independent events or held-out healthy periods are scarce, record that limitation and collect more data before drawing model conclusions.
