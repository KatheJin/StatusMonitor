# PostgreSQL backup, restore and migration rehearsal

Run this drill from the repository root on Windows with Docker Desktop, Windows PowerShell, the project Python environment (including pytest), and the existing `.env`. Allow about 10–12 minutes for the real worker. The source project must be `statusmonitor` with only its healthy database running, using `statusmonitor_postgres_data` on revision `386bf61684e4`. Quiesce all other writers, including host processes. Check disk space for the archive and a second PostgreSQL volume.

```powershell
python -m scripts.ml_rehearsal
```

For a fresh pre-upgrade backup after a successful full drill, use
`python -m scripts.ml_rehearsal --migration-only`. This restores the new archive
to an empty clone and repeats the physical Alembic upgrade and all-legacy checks.
The full mode also runs the local HTTP fixture and tests newly collected checks.
Both modes recheck the source and stop the clone. The private manifest records
the mode and completion status. All source database clients must be disconnected.

Each invocation creates a new `sm-ml-<id>` project and an unused loopback port. Only PostgreSQL runs in this Compose project. The driver compares the source and clone container IDs, volume mounts, Compose labels, PostgreSQL cluster identifiers and image IDs, then verifies the host connection reaches the intended cluster and database. An empty clone is required for restore. The official application, Alembic and ML CLIs receive clone-specific connection settings in separate processes. A new password is generated for each clone.

## Evidence at each gate

| Gate | Verification |
| --- | --- |
| Archive | Compare the source host connection with the actual source container. Export one read-only repeatable-read snapshot for both profiling and `pg_dump -Fc`. Stream the binary archive directly to a new file. Verify the private Windows directory ACL before opening it, compute SHA-256 and inspect the archive catalog. |
| Restore | Use `pg_restore --exit-on-error --single-transaction --no-owner` on the fresh clone. Compare schema metadata, profiler and replay totals, table counts, highest IDs and both original-table digests with the source baseline. |
| Upgrade | Apply `386bf61684e4 → a01_remediation → a02_incidents` on the clone and run `alembic check`. Reconcile the same original fields again. Check every historical row for legacy source, revision zero and null URL snapshot, plus revision one on every existing monitor. The old schema has unknown formal coverage. The migrated all-legacy clone has measured zero formal coverage. |
| Constraints | In rollback-only test transactions exercise the Monitor name constraint, CheckResult foreign key, single active Incident per monitor and single decision per Incident. Resolving an Incident releases the active-Incident uniqueness restriction. |
| Acquisition | Temporarily disable the restored monitors **on the clone**. Create a new monitor for an ephemeral loopback HTTP server. Allow only the two exact fixture URLs at the HTTP call boundary, with proxies disabled. The real scheduler runs at 60 seconds. One manual request, a 503, a delay beyond the checker's timeout and a URL revision change exercise the production check and update paths. |
| Feature acceptance | Wait for ten distinct UTC minutes within one revision. Verify the failure, 5xx and timeout fractions against actual attempts. The manual check stays excluded and revision two starts with a single observation. Run both profile and replay CLIs and the separate PostgreSQL pytest verification against the physical migrated database. |
| Closeout | Restore the cloned monitors' previous active flags and verify their original fields and history again. Stop the verified clone. Recheck source schema, original-table digests, inventory, replay coverage, cluster and volume identity. Recompute the backup file's SHA-256. |

The SHA-256 input for each table is a streaming PostgreSQL binary COPY sorted by primary key. It includes row framing and null flags. For monitors the columns are ID, name, URL, active flag and creation time. For checks they are ID, monitor ID, HTTP status, UP flag, response time, error and check time. New provenance columns are checked separately. After the fixture writes new rows, the final original-field comparison uses each table's original highest ID.

The driver prints the backup directory relative to `%LOCALAPPDATA%` and a completion message. It retains `source.dump` and the private `evidence.json` under `%LOCALAPPDATA%\StatusMonitorBackups\<id>`. The archive contains original URLs and monitoring data. Restrict access to the host account and authorized Docker administrators, protect the underlying disk, and agree on retention or encrypted offline storage with the owner. A partial run can leave an incomplete archive or manifest. Require a successful exit and a completed manifest for the requested mode before scheduling an upgrade. Preserve evidence on failure and use a new project for the next rehearsal.

The separate `scripts/verify-incidents.ps1` exercise uses an empty database, its own Compose project and an internal HTTP fixture. It covers real worker failure/recovery, concurrent detector processes and dry-run decisions. It takes around six minutes and retains its volumes.

## Observed rehearsal on 2026-12-02

On Docker Desktop with PostgreSQL 16.15, the source held 8 monitors and 1,596 checks (1,379 UP and 217 DOWN). The restored database matched both original-table SHA-256 digests, including after the pinned upgrade. Restoring the 37,379-byte archive took 0.266 seconds and the Alembic command took 2.438 seconds. These measurements exclude setup and validation.

| Dataset | Checks | Raw covered anchors | Formal covered anchors |
| --- | ---: | ---: | ---: |
| Original and restored legacy snapshot | 1,596 | 1,191 | Unknown |
| Migrated clone before new checks | 1,596 | 1,191 | 0 |
| Migrated clone after local fixture | 1,609 | 1,193 | 1 |

The first fixture revision produced 11 automatic checks in 600 seconds. Ten distinct UTC minutes were needed for coverage. The complete window included one HTTP 503 and one timeout, giving a failure fraction of 2/11 and a fraction of 1/11 for each mechanism. One manual check was excluded. The first automatic check on revision two started a fresh window. Both ML read-only PostgreSQL tests passed on the physical migrated schema. The separate Incident project passed its real worker, concurrency, dry-run decision and passive recovery checks. Final verification matched the original volume identity, logical schema, history and backup digest. The source stayed on the legacy revision.

## Live upgrade decision

A successful drill establishes compatibility for the observed database snapshot, PostgreSQL image and migration revision. Before an authorized live maintenance window, reconfirm the source container/volume, application commit and migration target. Stop all writers, verify backup freshness and available disk space, take a private restorable backup at that cutoff and record the two original-table digests. Rehearse the fresh backup if the schema, migration code or dataset materially changed. Record elapsed times to size the window.

Only with explicit approval, upgrade the identified database to `a02_incidents` while its writers are still stopped. Repeat the original-field digests, provenance checks, raw/zero-formal reconciliation, schema inspection and Alembic metadata check before enabling any writer. On disagreement, keep writers stopped, retain evidence and restore the approved backup side-by-side for diagnosis. An operator must authorize any cutover, accounting for all writes since backup. This database-level dump does not cover cluster roles, host settings, Grafana or Prometheus volumes, disaster-site availability or throughput at larger scale.

Obtain separate approval for continuous collection. Start with one owned target and one worker, log the UTC cutoff and monitor revision, and verify the first automatic formal window. Review daily coverage, gaps, latency support and error provenance. The proposed first checkpoint is seven continuous days, at least 90% of scheduled attempts and at least 90% formal window coverage for a stable revision. See the [collection and fault-experiment plan](ml-data-collection-plan.md).
