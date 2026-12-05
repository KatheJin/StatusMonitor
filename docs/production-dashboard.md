# Production dashboard snapshot bridge

For an event-specific, offline transfer preview and the separately authorized one-shot invoker, see [On-demand diagnosis](on-demand-diagnosis.md).

**Activation requires separate operator approval.** The standard dashboard command still starts the synthetic demo. A production-mode UI reads a private published file. An operator starts the database/host exporter separately. Neither component joins the monitoring Compose project.

## What is published

| Source | Scope and representation |
| --- | --- |
| PostgreSQL | The physical cluster pinned by the operator, database `statusmonitor`, core `a02_incidents`, independent Shadow `s02_scope`. The SQL projection enforces Monitor 9, revision 1, automatic checks and a rolling 24-hour UTC interval. |
| HTTP and incidents | Check ID, timestamp, UP/DOWN, HTTP code, valid duration and a finite error category. Incident ID, open time and observed closure for overlapping incidents. The monitor is labeled “Monitor 9”. |
| Shadow | `fixed:v1` / `http-checks-v1` with the authorization's actual first/last anchor. Missing authorization has no eligible scores. A missing prediction keeps its null score. |
| Windows | Optionally read one operator-specified host archive under a short SQLite read transaction. Publish CPU, available memory, disk throughput and latency, physical adapter throughput, link and capacity. Per series and UTC minute, select the last actual observation visible at the cutoff. Preserve its event time, observation time, stable ID, unit and quality. No interpolation. Brief spikes and sub-minute changes may be missed. |
| Other sources | No path observer, Prometheus snapshot, external provider, power event log or process-level archive is attached by the production bridge. The existing Grafana continues to serve live engineering metrics. The dashboard shows unknown runtime values or unavailable evidence where appropriate. |

The exporter reads PostgreSQL once per cycle in a `REPEATABLE READ READ ONLY` transaction, then closes it before processing host data. The separate SQLite read uses event bounds and an observation-time cutoff equal to the PostgreSQL as-of time. Independent stores do not share a distributed transaction. A delayed host commit may first appear on a subsequent cycle. Report correlation continues to use the original timestamps and alignment checks. Knowledge citations support diagnostic hypotheses and investigation steps. A focused event can return reviewed citations when a broad report exceeds the existing knowledge budget.

### Why publish snapshots

| Design | Cost and security |
| --- | --- |
| Direct reads per browser request | Freshest at query time. Each filter, page load, retry or user can add another database transaction. Reads across HTTP, Shadow and host archives would need consistent boundaries, identity checks and per-client budgeting. The web process would need database access and host archive access. |
| Selected snapshot design | A single reader exports at most once per 120 seconds. Browser requests use local SQLite, a three-scope cache and no database login. Each generation has an explicit cutoff. A publication costs a bounded database read, host compaction and local disk write, even when no browser is open. Freshness lags the source. |

A snapshot uses at most 12,000 checks, 500 overlapping incidents, 32,000 retained host measurements and 96 MiB. A limit breach fails the publication. Host queries have an eight-second SQLite instruction deadline and a one-second lock timeout. PostgreSQL has three-second connection, four-second statement and half-second lock timeouts. A single writer holds an OS lock. It creates and checks the complete file, then replaces the previous one on the same filesystem. Windows sharing violations receive a short bounded retry. A failed publication preserves the last completed file and records a sanitized failure state. A process crash can leave its small staging directory or a “refreshing” marker. The age of the last complete snapshot still advances.

## UI and status contract

The production banner shows source, UTC cutoff, freshness, publication failure and the optional one-minute browser refresh. A refresh reads the published generation. It cannot trigger a database export. A snapshot at least six minutes old is stale. Missing, unreadable or misidentified snapshots have no usable data. A failed publication with a previous snapshot permits inspection of the last known observations. While polling is paused the age indicator continues to advance. Scope reads can include the exact `as_of` returned by `/api/dashboard/v1/workspace`. A newer generation returns HTTP 409 for an old pin. Refresh metadata and retry. The same-origin and loopback protections continue to apply. The live reader admits three concurrent reads and a shared token bucket of 30 requests with a two-request-per-second refill.

The browser uses the existing observed availability, sampling coverage and scored/eligible calculations. The score history retains breaks at unscored anchors. The deterministic diagnosis and its local knowledge citations can be exported as Markdown or JSON in Chinese, Japanese or English. A stale or failed-publication warning also accompanies the export. Production rejects the mock and external model modes. Refresh metadata and diagnostics contain no filesystem location, secret or raw error message. A one-shot export exits with 0 after publication, 1 on failure, or 3 when another recent attempt limits the refresh rate.

[Production-mode browser acceptance using isolated synthetic observations](images/dashboard/production-rehearsal-en.png)

## Minimum change requiring approval

1. Approve the cluster and database, scope 9/1, rolling 24 hours, the five reviewed views, and one read connection. Confirm the current Compose project, volume and the independently recorded PostgreSQL system identifier. Agree on the host archive, owner-only local destination, access to retained reports and cutover time. The exporter and web reader should run with only the OS rights needed for their respective files.
2. After approval only, connect as an authorized provisioner to the verified PostgreSQL database. Set the session setting `statusmonitor.expected_cluster` to the independently pinned identifier. In **that same session**, execute [reader.sql](../dashboard/reader.sql). The transactional script rechecks identity, revisions, target and authorization, then creates the separate `dashboard_read` namespace and the `sm_dashboard_live` role initially with **NOLOGIN**. A conflicting role or schema aborts the transaction. Existing core tables, Shadow tables, RLS policies and migrations receive no DDL.
3. Approve one local reader credential and enable LOGIN for this role only. Use an owner-protected PostgreSQL passfile for the exact loopback address, port, database and role. Keep secrets out of command history, source control and the web process. Verify existing PostgreSQL authentication/network rules before enabling LOGIN. Limit access to the approved local endpoint. PostgreSQL roles are cluster-wide; identify any existing PUBLIC privileges in other databases before enabling this login. Do not grant table privileges or membership to the reader. The only dedicated definer function returns the cluster identifier and fixes its search path. A grant that makes a core table readable or a projection writable causes the exporter to reject the login.
4. Prepare a private, non-synchronized local directory outside the repository, accessible only to the authorized exporter/reader accounts. The exporter requires an existing directory. Check ownership and inheritance, protect the passfile separately and size free disk space for the current and staged generation. Approve read access only to the existing host archive and its SQLite read dependencies. Do not mount a user directory or provide the browser with archive paths.
5. Publish **one** approved snapshot and verify the cutoff, source, missing values, score bounds, host timestamps and one focused multilingual report. Then approve the foreground periodic process. No scheduled task, Windows service, Docker mount or collector restart is necessary.

### Commands after authorization

From the repository root, supply the approved values in the operator's PowerShell. The reader credential is resolved locally by libpq. These commands do not provision privileges. The dashboard process only needs the snapshot directory.

```powershell
.\.venv-test\Scripts\python -m dashboard.bridge --directory "$snapshotDir" --cluster "$expectedCluster" --port $dbPort --host-archive "$hostHistory"
.\.venv-test\Scripts\python -m dashboard --production-dir "$snapshotDir" --port 8766
```

Check the new loopback UI alongside the existing demo. To run subsequent publications from a separate terminal after the one-shot check, add `--watch` to the first command. A recent attempt is rate-limited, including after exporter restart. Press Ctrl+C in the appropriate terminal to stop publishing or serving. If the collector or core write timings regress, stop the publisher first. Revoking the reader's LOGIN prevents new connections. Stop the UI and restrict access to the last private snapshot as part of revocation. A derived snapshot already on disk remains readable to its authorized filesystem users until it is withdrawn. No automatic deletion of source data or archives is performed.

## Docker gateway changes and recovery

The approved Windows-to-Docker address is the client address observed **by PostgreSQL**. A Docker network recreation can change it. Retain the reader-specific host rejects for all other IPv4 and IPv6 sources, the local socket reject, and explicit physical replication rejects. Keep the single permitted database, role and `/32` SCRAM rule ahead of broader existing rules. The published server port must stay bound to loopback.

If publication fails after a network change, stop the publisher. The web reader can still display the last complete generation with its cutoff and age. Through an independently authorized administrator connection, verify the Compose project, original volume, physical cluster ID, core and Shadow revisions, endpoint binding and actual Windows client address (`inet_client_addr()`). An address in Docker network inventory alone is insufficient. Obtain authorization for the replacement address before changing it.

Back up and checksum the current HBA file. Verify the reader has no additional grants, memberships, replication or administrative attributes. Change only its allowed host address, retaining all rejects. Check the parsed ordered rules in `pg_hba_file_rules` before hot reload. Test correct and incorrect passwords from Windows, a different database, local socket, other IPv4/IPv6 and replication paths, then fresh original-service authentication. A Shadow login at its configured one-session limit must leave the active worker's session intact.

After a failed authentication acceptance, set the reader to `NOLOGIN`, end any remaining reader sessions, restore the checksum-verified original file after checking for concurrent edits, and reload. Verify the restored rules and original services. Before resuming periodic publication after an approved address change, publish a single snapshot, reconcile it at its cutoff, and repeat browser acceptance. Reusing an old snapshot age or loosening the network mask cannot establish recovery.

## Reproducible acceptance

Run the complete Python and browser suites and the disposable PostgreSQL exercise from [the dashboard runbook](web-dashboard.md#acceptance). The database script builds its own RAM-backed PostgreSQL 16 instance, creates a representative database there, applies the real independent migrations on the lab template, and checks the live reader SQL. Its random loopback port and fixture role are isolated from the production project. The browser suite starts its own synthetic live-mode reader on port 18766 and discards the test directory on exit. No live service, private snapshot or API key is required for CI.

A Windows rehearsal on a PostgreSQL 16 container limited to 1 CPU and 256 MiB used 1,436 eligible-source HTTP records (2 scored), an overlapping incident and 17,280 synthetic host observations across six series. The resulting single snapshot occupied 3,563,520 bytes. One cold 24-hour summary took 311 ms and its cached projection 0.01 ms before HTTP serialization. Publication and 12 concurrent isolated check inserts together took 753 ms. Median insert-commit time was 3.89 ms alone and 3.45 ms in the concurrent trial. This short test checks contention and bounded operation. It does not establish a production latency bound. Record actual source volume, bridge duration, generation age, missed slots and Monitoring Worker latency during an approved first run.
