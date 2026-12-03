# Operating the fixed-v1 shadow worker

The opt-in production worker reads committed observations and writes derived predictions in a separate PostgreSQL schema. It has no recovery action. An operator must approve the physical cluster, database, Monitor, recorded revision and inclusive anchor-ID range. The same range applies to window members: a fresh forward-only deployment has a real warm-up period. Revision changes stop new intake until a separately reviewed scope is provisioned. The current release supports one authorization, one worker connection and one fixed-v1 scorer.

The owner installs `shadow.authorization` and a security-barrier view of the permitted automatic checks. The view returns a timeout category and omits URLs and raw errors. PostgreSQL row-level policies constrain the login's progress and prediction writes to the approved series, ID bounds and model identity. The worker verifies the expected database, live cluster, scope, migration, active row security, absence of core grants and role connection limit at connection time. A lab login still uses the dedicated `sm_shadow_lab` database. A production login has no artifact mount and refuses forest configuration.

## Authorization and rehearsal

Run `python -m scripts.verify_shadow_readiness --full` with the development dependencies and Docker Compose 2.33.1 or newer. The launcher creates a random project, a fresh internal network, random credentials and a project-owned volume. The **database name** is deliberately the same as production. Checks of the project labels, mount, published loopback port and independently read PostgreSQL system identifier distinguish the disposable cluster. The rehearsal uses generated data only. It hashes all core tables across a shadow upgrade, downgrade and repeat upgrade, tests the actual limited role, stops only its disposable database and proves the worker reconnects. `python -m scripts.verify_shadow` covers the legacy lab deployment, forest errors/retries, CAS rollback, ordering, real HTTP and provisioned Grafana.

## Future production change window

The [measured workload report](shadow-benchmark.md) includes replay distributions, core HTTP latency, CPU, memory, query plans and storage growth. Use its measured envelope when selecting the initial history range.

1. Record an independently verified PostgreSQL system identifier in a private operator manifest. Check the existing database container's Compose label, volume, database name and core Alembic revision. The expected database is `statusmonitor` on core `a02_incidents`. A fresh physical restore into another cluster requires a new authorization. Physical clones can share a PostgreSQL system identifier; independently verify the Docker volume and network before attaching anything. Take and verify a protected backup. Record the approved first ID; for forward-only collection choose the next ID after a consistent snapshot. Pin the historical bounds for every replay. Retain this manifest outside Git.
2. Set the following variables in a private operator shell. Values in angle brackets require a real approval. Store the random worker password in a file outside the repository with a private parent directory / ACL. The non-root container must be able to read the mounted secret. Supply the existing owner connection only to the two operator commands. The worker receives a dedicated file secret.
3. Run the following only in a separately authorized change window. The migration checks the configured database, physical cluster and core revision. The installer checks the Monitor revision, creates a new connection-limited login and inserts a single immutable-to-the-worker scope in one transaction. A conflicting existing scope or role aborts provisioning.

```powershell
$env:SHADOW_MODE = 'production'
$env:SHADOW_ENABLED = '1'
$env:SHADOW_CLUSTER_ID = '<approved PostgreSQL system identifier>'
$env:SHADOW_MONITOR_ID = '9'
$env:SHADOW_REVISION = '1'
$env:SHADOW_FIRST_ID = '<approved inclusive start ID>'
$env:SHADOW_LAST_ID = 'tail'  # or an inclusive numeric stop
$env:SHADOW_PASSWORD_FILE = '<absolute protected worker password file>'
$env:SHADOW_NETWORK = 'statusmonitor_shadow_private'
python -m alembic -n shadow upgrade head
python -m shadow.provision
```

4. Create a dedicated internal bridge and attach only the verified PostgreSQL container, the AI Worker and optionally Prometheus. Record and verify its membership using `docker network inspect`. This attaches an additional interface to the running database. If the database container is recreated, verify its replacement and reattach the alias. The independent Compose project has no API, monitoring writer, detector, Docker socket, host port, model mount or owner credential. The process runs as a non-root user with a read-only root filesystem, dropped capabilities, 0.5 CPU, 192 MiB memory, 64 PIDs and bounded container logs. The role is deliberately limited to one concurrent session. Database reads have a five-second statement timeout and a 1.5-second lock timeout.

```powershell
docker network create --internal $env:SHADOW_NETWORK
docker network connect --alias shadow-db $env:SHADOW_NETWORK statusmonitor-db-1
$ai = 'deploy/shadow/compose.yaml'
docker compose -p statusmonitor-shadow -f $ai --profile shadow build ai-worker
docker compose -p statusmonitor-shadow -f $ai --profile shadow up -d --no-deps ai-worker
docker compose -p statusmonitor-shadow -f $ai logs --tail 30 ai-worker
docker compose -p statusmonitor-shadow -f $ai stop ai-worker
```

5. To enable scraping during that deployment, create or update only Prometheus with `docker compose -p statusmonitor -f compose.yaml -f deploy/shadow/observability.yaml up -d --no-deps prometheus`. The overlay mounts the optional discovery file and connects Prometheus to the private bridge; the exporter is reachable there as `ai-worker:8002`. Start Grafana separately if desired. Open **Status Monitor → Shadow Inference**. The availability panels use Prometheus `up`. Model readiness records whether a scorer loaded. Quality approval requires separate evidence. Missing series, stale last-poll time, warm-up skips and an increasing queue have different meanings. Examine the database error counter and structured logs if backlog/lag go missing.
6. Validate one scoped prediction, cursor movement, ongoing core HTTP checks and a successful scrape. Stop only the AI service on repeated database errors, unexpected scope, sustained backlog growth, disk pressure or core latency regression. Stopping preserves all evidence and leaves core collection independent. For immediate credential suspension use the owner to disable the dedicated login and terminate its remaining session. For an intentional schema rollback, stop AI, archive and verify the evidence, then run `python -m shadow.provision --retire` with the identical owner configuration, cluster and scope. This removes only the dedicated grants, policy assignment and login. The migration refuses a production downgrade while the role exists. An explicit `python -m alembic -n shadow downgrade base` subsequently removes the shadow tables and their contents. The core migration is independent. A routine stop or software rollback needs no downgrade.

## Retention, replay and evidence

| Data | Initial operator policy |
| --- | --- |
| Original CheckResult, Monitor, Incident and Recovery Decision | Existing core ownership and retention. Shadow has no direct table access or write grants. Protect original data and backups independently. |
| Shadow predictions and window evidence | Start with a **30-day review horizon**, inspect relation/index sizes weekly and review before any deletion. Keep retrying heads. Archive version, anchor/member IDs, values, provenance and outcomes outside Git for any required reproduction period. No automatic production deletion is installed. |
| Shadow progress and authorization | Retain for the entire lifetime of the approved stream, including its absence from service. Never delete progress to free space; its FK cascades to predictions. Deleting terminal predictions alone leaves progress advanced: restart will skip those anchors, and their former evidence/uniqueness record is gone. |
| Model artifacts and configuration | Retain the exact version/digest, feature contract, training metadata, evaluation and approval record while any predictions depend on them. Production accepts only the built-in fixed v1. Keep experimental artifacts private in the lab. |
| Operational evidence | Keep a sanitized report with system/version, bounds, counts, aggregate timing, storage and test outcome. Keep private scope manifests, dumps, credentials, labels and row-level samples outside Git. |

In the lab an unused model key replays all eligible history; a returning key resumes its own cursor. Production limits both discovery and feature context to the authorized interval. Its first release rejects other model identities before loading. A future approved model with a distinct immutable key needs its own reviewed scope, capacity budget and progress. Select all retained eligible history for a full replay or pin both bounds for a limited replay. An existing cursor will not backfill newly extended historical bounds. Use an isolated replay or separately designed namespace for a deliberate rerun; never reset a live cursor or silently widen the current authorization. Deletion of core anchors or Monitors has the inherited foreign-key cascades, so raw history retention also bounds reproducibility.

## Docker evidence lifecycle

Inventory with `docker system df -v`, `docker compose ls -a`, `docker volume ls` and `docker network ls`. Check the project/service labels, actual mounts and data owner before deciding disposition. Image sizes share layers. Docker's reclaimable count is not evidence of authorization. Networks have membership and driver metadata; Docker does not report a per-network disk allocation.

Protect all three `statusmonitor` volumes even when Prometheus or Grafana is stopped. Preserve failed real-time studies, migration/recovery evidence, private backups and unclassified or anonymous volumes until an owner has verified a recoverable report. Completed, reproducible synthetic CI/replay projects are candidates for later explicit release after evidence review. Never select objects for deletion by age or name prefix alone.

The two short Shadow verifiers write a compact synthetic `summary.json` to the run's temporary directory. They release **only their own newly created project** after successful acceptance, with a fresh UUID and a second project-label and volume-mount check before disposal. Shared base images and build cache remain. On failure, they stop their owned containers and retain the dedicated synthetic volume for investigation. Redirect the console output to a protected report outside the checkout if needed. Docker Desktop disk-image allocation on the host can differ from Docker's logical usage.

The verifiers take two /28 subnets from a reserved local test pool (default `10.203.0.0/16`) per UUID. Before running, check host and VPN routes. If that pool is routed, set `SHADOW_TEST_POOL` to a reserved RFC1918 /16 through /24. Docker rejects overlapping allocations. Retry with a fresh project or a different reserved pool without changing Docker's global network configuration.
