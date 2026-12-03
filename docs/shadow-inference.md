# Independent shadow inference

The lab worker reads committed HTTP checks, scores them in its own process, and writes observational predictions. Run the short acceptance on Docker Desktop or Linux with Docker Compose 2.33.1+ and Python 3.12:

```powershell
python -m pip install -r requirements-dev.txt
python -m scripts.verify_shadow
```

The command creates a uniquely named Compose project, fresh database volume, random credentials and loopback ports. It checks the mount, identity and empty schema before migration. Successful runs release their owned disposable Docker resources. Failed runs stop and retain their volume. The synthetic artifact is generated outside the checkout. The acceptance uses a new 60-second monitoring cycle. The separately authorized fixed-v1 deployment is described in [Operating production shadow](production-shadow.md).

## Starting and stopping a lab worker

For a manually operated disposable lab, set a fresh `COMPOSE_PROJECT_NAME`, strong independent `LAB_OWNER_PASSWORD`, `LAB_GRAFANA_PASSWORD` and `SHADOW_DB_PASSWORD`, and an absolute `LAB_MODELS_DIR` outside Git. Use the same project and file for all commands.

```powershell
$lab = $env:COMPOSE_PROJECT_NAME
$file = 'demo/shadow/compose.yaml'
docker compose -p $lab -f $file build api
docker compose -p $lab -f $file up -d --wait db
docker compose -p $lab -f $file run --rm --no-deps api python -m alembic upgrade a02_incidents
docker compose -p $lab -f $file run --rm --no-deps api python -m alembic -n shadow upgrade head
docker compose -p $lab -f $file exec db psql -U lab_owner -d sm_shadow_lab
```

In that new cluster create the login with `CREATE ROLE sm_shadow_worker LOGIN;`, use the interactive psql command `\password sm_shadow_worker` with the lab worker password, then quit. Apply the scoped grants and start the desired processes:

```powershell
Get-Content -Raw shadow/grants.sql | docker compose -p $lab -f $file exec -T db psql -v ON_ERROR_STOP=1 -U lab_owner -d sm_shadow_lab
docker compose -p $lab -f $file up -d api worker prometheus grafana
docker compose -p $lab -f $file up -d --no-deps ai-worker
docker compose -p $lab -f $file logs ai-worker
docker compose -p $lab -f $file stop ai-worker
```

The ordinary application migration remains at its existing head. The separate Alembic entry point requires the verified core revision and the database name `sm_shadow_lab`. Its version table, `progress` and `predictions` live in the PostgreSQL schema `shadow`. The normal project has no AI service dependency. The lab AI service is opt-in, non-root, read-only, capability-dropped and attached only to its internal network. Its only bind mount is the read-only model directory. Its dedicated login can read selected check columns and write the two shadow tables. It cannot read target URLs, update checks, change incidents or recovery decisions, or run migrations.

## Consumption and evidence

A consumption stream is keyed by monitor, recorded configuration revision, feature version and immutable scorer identity. Fixed v1 uses the engineering threshold 1; a forest key includes its version and the externally trusted digest. Starting a new stream replays its own eligible history from the beginning. Returning to an existing identity resumes its saved progress. Manual checks, legacy checks and revisions below 1 are excluded at discovery. Disabled monitors' historical automatic checks remain eligible. In this release the worker reads historical revisions independently of the monitor's current configuration.

Within each stream IDs advance in ascending order. Official check writers acquire the Monitor lock before assigning the result ID and keep it through commit. Different monitors can commit out of ID order. The consumer never uses a global ID watermark. Out-of-band writers that bypass the per-monitor ordering rule, edit committed measurements or reuse IDs require a separately designed reconciliation process.

A bounded repeatable-read transaction copies the anchor and strictly causal window into memory. Its SQL applies the same monitor, revision, automatic source, open-left 15-minute interval and anchor ID upper bound. The transaction ends before calling the shared `extract_at()` and `Scorer.score()`. A short second transaction conditionally updates only the shadow cursor and upserts one logical prediction. The unique prediction key is the anchor, feature version and model key. A failed write rolls back both changes; stale work cannot rewind the cursor. Core foreign keys remove derived rows when the underlying records are legitimately removed. Historical check deletion remains governed by the application's existing policy.

| Status | Stored result and progress |
| --- | --- |
| `normal` / `anomaly` | Finite score and threshold, decision and inference time. Advance. Equality with the threshold is anomalous. |
| `insufficient_data` | Window lacks minute coverage. Null score and decision. Advance. |
| `invalid_input` | Unusable timestamp, incompatible input, unknown outcome or an input outside scorer range. Null score and decision. Advance. |
| `temporary_failure` | Scorer exception, contract-invalid output or context over the resource bound. Null score and decision. Keep the anchor pending. |
| `model_unavailable` | A scorable anchor awaits the configured artifact. Persist the failure and keep the anchor pending. The threshold is unknown until the file loads. |

Rows retain the anchor and member IDs, UTC anchor microseconds, named feature values, window quality, model provenance, score time, attempt count and the latest retry error/time even after recovery. A resource-bound failure records its bound and anchor before feature extraction. The evidence excludes URLs, raw errors and response bodies. No fallback score is substituted. The built-in baseline uses the existing five scales. A forest uses the existing data-only verified loader. File absence, digest mismatch, malformed bytes and incompatible contracts are distinguished. Readiness only means the scorer can be invoked. All prediction evidence with a loaded model marks quality approval false. The worker only connects to the dedicated lab database with its restricted role. Artifact pins must come from a trusted operator channel.

To test a forest, provide its private local file and set `SHADOW_SCORER=forest`, `SHADOW_VERSION` and `SHADOW_SHA256` before recreating only `ai-worker`. A valid loaded model is fixed for that process. Failed loads retry with capped backoff. A restored artifact under the same pin resumes the blocked anchor. No live quality approval or production forest is supported.

## Operational limits and observability

The default batch is 64 attempts shared across pending series. The worker bounds context at 4,096 checks per window and refuses to score a truncated window. The CLI supports `--batch`, `--context-limit` and `--once` for one bounded pass. Retriable heads use durable exponential backoff up to 60 seconds. A permanently broken artifact requires operator repair. Other streams can progress. Connection and SQL waits are bounded; metrics and structured JSON logs expose errors. Evidence and version replays consume storage. Exact backlog aggregation and historical lookups should be load-tested against the intended retention before enabling a long-running deployment.

The lab Prometheus scrapes the AI exporter on internal port 8002 through file discovery. The target file is mounted only in the lab. Grafana Explore uses the repository's provisioned Prometheus source. Get the lab Grafana port with `docker compose -p $lab -f $file port grafana 3000`. No new dashboard is required for these queries:

| PromQL | Interpretation |
| --- | --- |
| `statusmonitor_ai_model_ready` | Configured scorer loaded successfully. Pair with Prometheus `up` and the last successful poll time. |
| `rate(statusmonitor_ai_prediction_attempts_total[5m])` | All attempts, including retries and warm-up. |
| `rate(statusmonitor_ai_prediction_success_total[5m])` / `rate(statusmonitor_ai_prediction_failures_total[5m])` | Committed scores / committed retryable failures, as two separate queries. |
| `increase(statusmonitor_ai_anomaly_predictions_total[1h])` | New committed anomalous scores. |
| `sum by (status) (rate(statusmonitor_ai_skipped_predictions_total[5m]))` | Terminal unscored anchors by reason group. |
| `histogram_quantile(0.95, sum by (le) (rate(statusmonitor_ai_inference_duration_seconds_bucket[5m])))` | Scorer call latency, seconds. |
| `statusmonitor_ai_backlog` / `statusmonitor_ai_consumer_lag_seconds` | Pending eligible anchors / age of the oldest pending finite event timestamp, as two separate queries. Backlog includes anchors waiting for retry. |
| `time() - statusmonitor_ai_last_poll_timestamp_seconds` | Age of last successful backlog sample. Database failures increment `statusmonitor_ai_database_errors_total`. |

Prometheus counters are process-local. The database provides the durable prediction count. Structured logs carry IDs for local investigation; metric labels are bounded. The short HTTP acceptance exercises warm-up and monitoring independence. Scored and retried examples use deterministic isolated history. Neither proves natural anomaly recall or the effectiveness of slow-200 detection.

In the local Docker acceptance, the 15-anchor deterministic series produced nine warm-up rows, two normal scores and four anomalous scores with fixed v1. Grafana queried the AI readiness gauge through the provisioned Prometheus source. The separate real HTTP target produced a successful automatic check, then another after the AI process was stopped. A missing pinned forest survived process restart as pending work and the same logical prediction succeeded after the file was restored. The lab used a generated synthetic artifact. Production migration, quality approval and long-running deployment remain separate decisions.
