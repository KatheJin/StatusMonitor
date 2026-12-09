# Daily Windows runtime

Run these commands as the Windows account that owns the existing local deployment. They work from any directory in Windows PowerShell 5.1. The execution-policy option applies to that invocation only.

```powershell
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\GitHub\StatusMonitor\scripts\local-runtime.ps1 Start
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\GitHub\StatusMonitor\scripts\local-runtime.ps1 Status
powershell.exe -NoProfile -ExecutionPolicy RemoteSigned -File C:\GitHub\StatusMonitor\scripts\local-runtime.ps1 Stop
```

Start Docker Desktop in Linux-container mode first. This manager targets the installed local projects and the repository's existing `.venv-test` and `.venv` interpreters. It uses the private Dashboard operator's launcher at `%LOCALAPPDATA%\StatusMonitor\dashboard-production\ops\runtime.ps1` for both the publisher and port 8766. Keep that provisioned launcher and its protected configuration in place. Status reads process identities, local health endpoints, and read-only database evidence. It does not load the launcher's credentials.

## Daily recovery and shutdown

1. **Start** identifies existing containers by Compose project, service and one-off labels, and checks the PostgreSQL volume mount. It starts PostgreSQL and waits for its healthcheck. Before starting API and HTTP Worker it compares the live core revision against the migration scripts shipped in their containers and checks the active Monitor scope (9, revision 1). After API readiness it brings up the Worker, Prometheus, Grafana, then the separate Shadow Worker with its own schema check. It starts the single Host Monitor, Snapshot Publisher, production Dashboard and the 8770 lab Dashboard. The final health check allows up to 160 seconds plus probe time for collection and publication to resume.
2. **Status** is read-only and can also be used after an interrupted operation. Exit code zero means all required checks passed. A nonzero result can reflect a brief lag between an HTTP check and its Shadow prediction. Repeat Status to distinguish momentary lag from stalled progress.
3. **Stop** verifies the inventory before changing state. It stops 8770, the publisher, 8766 and Host Monitor, then stops Shadow, Grafana, Prometheus, HTTP Worker, API and finally PostgreSQL. The database receives its normal stop signal without a forced-kill deadline. The CLI has a bounded wait; on timeout inspect Status before retrying. An active lab run or a publisher still marked as refreshing can delay or block shutdown. Committed history and volume contents are retained. Terminating a standalone Windows sampler can interrupt an uncommitted sample; account for shutdown time as a sampling gap.

Start and Stop serialize with one another and skip already running or stopped components. A Windows venv launcher and its Python child count as one service. Port ownership, module arguments, interpreter location and process owner are checked before changing process state. Other dashboards (including 8765 and 8767), Docker Desktop itself and cloud resources are outside the manager's scope. Starting 8770 in lab mode starts the interface; it does not click the active test button.

## Reading health results

The manager starts a missing 8770 in lab mode. It also recognizes an existing gateway, internet-once, vpn-once (with its interface index), or path-once launch (with explicit OS path or approved loopback proxy arguments). Extra options, multiple launchers, a foreign listener, a profile mismatch, missing history or an active run block automatic shutdown. Custom archive/debug launches remain operator-managed.

If the installed StopWeb helper reports an error, the manager checks the original process IDs, current component identity and port 8766 again for up to five seconds. Only a confirmed exit and released listener allow shutdown to continue. Identity conflicts and an unconfirmed exit leave downstream services running.

| Component | Evidence behind the status |
| --- | --- |
| PostgreSQL and API | Docker health plus database read and API `/db-health`. Current supported deployed heads are `a02_incidents` (core) and `s02_scope` (Shadow). |
| HTTP Worker | Latest committed automatic CheckResult ID/time for 9/1. “Recent” means at most 150 seconds old. A DOWN observation also proves that the Worker saved a check. |
| Shadow Worker | Independent `fixed:v1` / `http-checks-v1` progress, retry count, and prediction status at that cursor. Caught up means the cursor matches the latest authorized check with a persisted prediction. Insufficient data can be a legitimate recorded outcome. |
| Prometheus and Grafana | Readiness endpoints on ports 9090 and 3000. “Docker health not measured” means the container has no healthcheck; the HTTP probe is reported separately. |
| Host Monitor | Owned process and latest CPU event in the existing private SQLite history. A recent sample must be within 90 seconds with quality `ok`. This is a collection heartbeat for the host, not a guarantee for every counter. |
| Publisher and Dashboard | Owned processes plus the production workspace on 8766, publication result, as-of time and bridge freshness. Port 8770 must return the expected lab history contract on loopback. |

If Docker Desktop is off, bring it up and rerun. If another process owns a port, the manager reports a conflict or the container fails to start; identify the existing listener before proceeding. Missing containers require a separate deployment decision. On an incompatible database, unexpected monitor scope, failed healthcheck or ambiguous identity, inspect Status before retrying. A successful partial start is left available for inspection. The manager does not repair the deployment, change permissions, run Alembic, pull/build images or recreate containers.

## Why the Compose start failed

The project file requires a successfully completed `migrate` service for both API and Worker. On the affected installation, inspection of **all** containers in the core project (including exited ones) found db, api, worker, prometheus and grafana, with no container labelled as the migrate service. The live database and the deployed applications had matching revision heads.

On Docker Compose v5.6.1 an isolated project reproduced the result with the same dependency and four selected services. The substitutes ran only sleep/exit commands without networking or a database. With the selected containers present and the migration dependency absent, `docker compose start api worker prometheus grafana` exited 1 with `api is missing dependency migrate`. With an existing, successfully exited one-shot container, the identical command exited 0. This establishes the missing dependency at startup. The observations do not establish when or why that container disappeared. A fresh installation and an intentional schema upgrade still follow their respective deployment guides.

## Before real Windows network tests

Use 8770 in lab mode for daily operation. For a later public-path trial, confirm VPN Network Lock, split-tunnel policy, DNS protection, the route/interface for each allowed destination and whether a direct probe would bypass the intended path. For proxy trials, approve the exact endpoint, proxy protocol and DNS location and keep direct fallback disabled. Agree on targets, methods, counts, timeout and data transfer before switching modes. The daily health checks require no public probe.
