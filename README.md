# <img src="docs/images/desktop/mark.png" width="32" height="32" alt=""> Status Monitor

**Find out what happened when a call cut out or a game stalled.** Status Monitor records your gateway, two public references and PC load on one timeline. Select a moment in a saved session to see which paths slowed down, which probes went unanswered and where evidence is missing.

## Download for Windows 11 x64

**[0.4.2 Public Beta 2](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.4.2-beta.2)** · Unsigned · English, 日本語, 简体中文

| | Installer · recommended | Portable |
| --- | --- | --- |
| English | **[Download installer (.exe)](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [Download ZIP](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |
| 日本語 | **[インストーラーをダウンロード](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [ポータブル版をダウンロード](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |
| 简体中文 | **[下载安装程序](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Setup-x64.exe)** | [下载便携版](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/StatusMonitor-Portable-x64.zip) |

[SHA-256 checksums](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/SHA256SUMS.txt) · [Build details](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/build-source.json) · [Third-party notices](https://github.com/KatheJin/StatusMonitor/releases/download/v0.4.2-beta.2/Third-Party-Notices.zip) · [Previous beta](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.3.6-beta.1)

Check the SHA-256 of your download before opening it. Both packages are unsigned. Keep Windows protections enabled and stop if the hash differs or Windows blocks the app. Both editions need the WebView2 Evergreen Runtime. The desktop app includes Python and runs without Docker, a database server or an API key.

![The Windows app opens with monitoring off and offers a 60-second offline rehearsal or a review of monitoring targets](docs/images/desktop/042-home.png)

## Start on Windows

1. **Install or extract.** Run `StatusMonitor-Setup-x64.exe` for the current Windows user. Before upgrading, export important sessions and close the app and its readers. Use the existing installation folder. For portable use, extract the entire ZIP into a new folder and open `StatusMonitor.exe`. Both editions use the same Windows user's history.
2. **Try it offline.** Choose **Run offline rehearsal** for a 60-second check on this PC. It does not test your internet connection.
3. **Record a session.** Choose **Start continuous monitoring**. Review the destinations, intervals, duration and hourly request limit. Only authorize targets you have permission to probe. Minimize to keep recording. Closing the app stops monitoring.
4. **Review the symptom.** Note the time of the problem. In **Report history**, select the session, then open an event or drag over the timeline to zoom in. Choose **Full session** to return to the entire retained recording.

| What happened? | What to check |
| --- | --- |
| Audio cut out during a call | Compare gateway and public replies at that moment with PC load and the meeting app's audio statistics. |
| The connection slows down in the evening | Compare the same network and targets at 19:00–20:00 and at other hours. Collect more sessions if coverage is sparse. |
| One website will not open | Open **Quick checks** and choose the website symptom to examine name resolution, connection setup and the HTTP response. |

## Read a result

![Synthetic example of ten unanswered probes on both public paths while the gateway continued to reply](docs/images/desktop/042-timeline.png)

In this **synthetic example**, both public targets missed 10 of 30 probes in the same ten rounds. The gateway replied to all 60. The highest successful public round-trip time was just 12 ms. Reading only the delay would hide the missing replies.

- **Coverage** tells you how many scheduled probes produced a usable result. A timeout is a usable result, so 100% coverage can still include unanswered probes.
- **Peak RTT** uses replies only. Peaks in the same minute can occur at different times. Missing evidence stays unknown.
- **Unanswered ICMP probes** help locate a period to investigate. They cannot establish the length of an outage, prove an audio or game packet was lost, or identify the responsible provider.

Reports open on the full retained session. Export a summary CSV or a self-contained HTML report with charts. For a selection of up to one hour, samples CSV includes retained raw observations. The UI uses local time and exports use UTC. Review destinations and timestamps before sharing.

## Data and optional tools

| Feature | What stays local and what can leave the PC |
| --- | --- |
| Continuous monitoring | The multi-target report uses local rules. Network probes go to the approved targets. The app does not send this timeline to an AI model. |
| Troubleshooting | Under **Advanced tools**, eligible reports can retrieve relevant local guidance. Preview the evidence, selected references and cost before authorizing a single optional OpenAI request with your own key. Local results remain available if the model response fails validation. |
| Optional MCP | A read-only stdio server exposes up to eight explicitly shared one-time reports. A client can retain or forward the information it reads. |
| Remote comparison | An [owner-managed node](docs/self-hosted-node.md) provides a second observation point when configured separately. |
| Backup and recovery | The logical backup excludes monitoring sessions, credentials and grants. Keep exports and backups private. |

[Report an issue](https://github.com/KatheJin/StatusMonitor/issues/new)

When reporting an issue, include the app version, Windows version, language and steps to reproduce it. Remove addresses, network names, keys, user paths and private reports.

## Architecture

```mermaid
flowchart TB
  subgraph Windows["Windows desktop"]
    UI["WinForms · WebView2 · React"] --> API["Private loopback API"]
    API --> Engine["Windows counters and approved tests"]
    Engine --> Local["Per-user SQLite history and time series"]
    Local --> Rules["Window comparison and deterministic rules"]
    Rules -->|Eligible reports| Guide["Local knowledge and guidance"]
    Guide -->|One approved request| Model["Optional checked V3 report"]
    Local -->|Granted one-time reports| Reader["Read-only MCP"]
  end
  subgraph Server["Separate service installation"]
    Worker["HTTP worker"] --> PG["PostgreSQL"]
    Rest["FastAPI service"] --> PG
    PG --> Dash["Dashboard and historical analysis"]
    Worker --> Metrics["Prometheus and Grafana"]
    PG --> Shadow["Optional isolated shadow scoring"]
  end
```

The Windows app installs no service or startup task. The server stack uses a scheduled worker, service history and a separate host monitor. The experimental HTTP model uses service-level features and shadow records. The desktop uses its own deterministic analysis and never trains or runs that model.

[Windows installation and recovery](docs/windows-desktop.md) · [Multi-target monitoring](docs/task-025.md) · [Single-target monitoring](docs/desktop-035.md) · [AI evidence contract](docs/network-product-ai.md) · [Controlled study](docs/ml-controlled-study.md) · [Operator runbook](docs/windows-runtime.md) · [MIT](LICENSE) · [Third-party notices](THIRD-PARTY-NOTICES.md)

The instructions below apply to a separate developer or operator installation.

## HTTP monitoring architecture

`HTTP client -> FastAPI routes -> shared checker / SQLAlchemy -> PostgreSQL`

`Standalone worker -> shared checker / SQLAlchemy -> PostgreSQL`

- `app/main.py`: monitor CRUD, manual checks, history and health endpoints.
- `app/checker.py`: HTTP check execution and persistence, shared by API and worker.
- `app/worker.py`: standalone serial scheduler with a fixed 60-second cycle.
- `app/schemas.py`: request validation and explicit response contracts.
- `app/models.py`: monitors and check history. `app/incident_models.py`: incident evidence and dry-run decisions.
- `app/database.py`, `app/config.py`: sessions and environment configuration.
- `alembic/`: versioned database migrations; no automatic create_all at startup.
- `tests/test_api.py`: isolated API regression tests with simulated HTTP outcomes.
- `tests/test_worker.py`: SQLite persistence and mocked scheduling/shutdown tests.
- `Dockerfile`, `.dockerignore`: shared non-root Python 3.12 application image.
- `compose.yaml`: PostgreSQL 16, one-shot core migrations, API, worker, Prometheus and Grafana. The Shadow deployment has its own Compose project.
- `prometheus/prometheus.yml`: scrape the API through the Compose network every 15 seconds.
- `scripts/verify-docker.ps1`: real Docker acceptance checks in an isolated project.

## Docker setup for a separate monitoring installation

For daily use of the installed Windows deployment, use the [Start, Status and Stop commands](docs/windows-runtime.md). The following setup and lifecycle examples are for developers provisioning a separate environment. Select an isolated Compose project, ports and volumes before running them on a machine with an existing deployment.

Use Docker Desktop with Linux containers and Docker Compose v2. From the repository
root, copy `.env.example` to `.env` **only if you do not already have `.env`**, then
set your database credentials. Existing database volumes retain their original
credentials; changing `.env` does not change PostgreSQL users in an existing volume.

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose ps -a
docker compose logs migrate
Invoke-RestMethod http://127.0.0.1:8000/db-health
```

Allocate free host ports and run one worker per installation to avoid collisions and
duplicate checks. Use an installation's original Compose project name to reuse
its existing `${project}_postgres_data` volume. The volume key `postgres_data`
is unchanged; the old fixed container name has been removed so independent
projects can coexist. Do not change project names when trying to reuse old data.

| Service | Responsibility and startup condition |
| --- | --- |
| `db` | PostgreSQL 16; named volume mounted at `/var/lib/postgresql/data`; `pg_isready` healthcheck |
| `migrate` | Same app image; waits for healthy db, runs `python -m alembic upgrade head`, exits 0 on success |
| `api` | Same app image; waits for healthy db and successful migration; runs Uvicorn on `0.0.0.0:8000` |
| `worker` | Same app image; same db/migration gates; runs `python -m app.worker` |
| `prometheus` | Waits for healthy API; scrapes `api:8000/metrics`; persists samples in `prometheus_data` |

Compose creates a project-scoped default network. Its DNS resolves service name
`db` to PostgreSQL, so all application services explicitly use `POSTGRES_HOST=db`
and `POSTGRES_PORT=5432`, regardless of local `.env` hostname values. `localhost`
inside a container means that container itself. The healthchecks use loopback
intentionally: each probes its own service. No database IP address is hard-coded.

Host ports default to `127.0.0.1:8000` (API) and `127.0.0.1:5432` (database).
Set `API_PUBLISHED_PORT` / `DB_PUBLISHED_PORT` to avoid conflicts; these do not
change ports used between containers. `.env` and local virtual environments are
excluded from the image; credentials are passed at container runtime.

API health probes `/db-health`, checking that HTTP and a database query succeed.
Worker readiness is gated by db/migration startup; no misleading worker HTTP
healthcheck is added. Its logs and new history rows demonstrate actual progress.
Compose health status does not automatically restart unhealthy services. This
stage does not add a restart supervisor or worker heartbeat. Docker allows the
worker 30 seconds to stop gracefully before force-killing it; a stuck operation
may exceed that allowance.

### Migration and lifecycle commands

On startup, `migrate` must exit successfully before API/worker start. An exited
`migrate` container with status 0 is expected. A migration failure blocks dependent
startup: inspect its logs, fix the cause, and rerun `docker compose up --build -d`.
Migrations do not run inside API/worker entrypoints. The startup conditions follow
the [Docker Compose startup-order documentation](https://docs.docker.com/compose/how-tos/startup-order/).

To apply migrations explicitly while updating application code:

```powershell
docker compose stop api worker
docker compose build
docker compose up -d db
docker compose run --rm migrate
# Continue only if the migration command succeeded.
docker compose up -d api worker
```

Useful commands:

```powershell
docker compose logs --tail=100 api worker migrate
docker compose stop worker
docker compose start worker
docker compose restart db api worker
docker compose down
docker compose up -d
```

`restart` reuses containers and does not apply new migrations or rebuild code.
`down` without `-v` preserves PostgreSQL data; `down -v` deletes the project's
database and Prometheus volumes. Run only one worker instance. Containers run the copied code;
after code changes use `docker compose up --build -d`.

### Clean-volume and persistence acceptance check (Windows)

The following script creates a unique Compose project with a fresh named volume,
using ports 18000 and 15432. It does not delete or reuse your development volume.
It explicitly starts only db, migrate, API and worker; Prometheus is outside this
acceptance check and does not compete with your development instance for port 9090.
It requires an existing `.env`. Run it in PowerShell:

```powershell
.\scripts\verify-docker.ps1
# If those host ports are busy:
.\scripts\verify-docker.ps1 -ApiPort 18001 -DbPort 15433
```

It checks configuration, builds/starts all services, waits for database/API
readiness, creates a monitor for `http://api:8000/health`, and waits up to 150
seconds for the real worker to persist an HTTP 200 result. This target exercises
Docker DNS, HTTP and PostgreSQL without depending on the public internet. It then
disables the monitor, stops the worker, restarts db/API, verifies the original
monitor and result IDs, and repeats the data check after `down` and `up` recreate
the containers using the retained volume. Any failed assertion exits with an error.

Resources are deliberately retained, including on failure. The script prints the
unique project name and commands to stop its containers and optionally remove
only its test volume. Use `docker compose -p <printed-project> logs` for diagnosis.

**Verification status:** Codex passed the existing 32 mock/SQLite tests and checked
the PowerShell script syntax. Docker CLI/Desktop is unavailable in that environment;
image build, Compose runtime validation, clean-volume startup and persistence
acceptance checks must be run on your Windows Docker Desktop. No successful Docker
run is claimed. Python/PostgreSQL image tags and transitive pip dependencies are
not digest/lockfile pinned, so this provides repeatable setup rather than a
byte-for-byte reproducible build.

## Alternative: local Python processes (Python 3.12)

Copy `.env.example` to `.env` and set your development database password.
Docker Desktop must be installed and running.

```powershell
python -m venv .venv
.venv\Scripts\Activate.ps1
python -m pip install -r requirements-dev.txt
docker compose up -d db
python -m alembic upgrade head
python -m uvicorn app.main:app --reload
```

Database host defaults to `localhost`, port `5432`. Override using
`POSTGRES_HOST` / `POSTGRES_PORT`. Never commit `.env`.
If you change `DB_PUBLISHED_PORT`, match `POSTGRES_PORT` for local Python processes.
Do not also run the Compose API/worker when using this alternative.
Swagger UI: <http://127.0.0.1:8000/docs>.

## Run API and worker separately

Run both commands from the repository root in separate PowerShell terminals,
using the same `.env` and virtual environment. Start PostgreSQL and apply migrations
as shown above before starting the worker. The worker does not require the API
process to be running.

Terminal A — API:

```powershell
.venv\Scripts\Activate.ps1
python -m uvicorn app.main:app --reload
```

Terminal B — worker (start **one instance only**):

```powershell
.venv\Scripts\Activate.ps1
python -m app.worker
```

Press `Ctrl+C` in terminal B to stop only the worker. It wakes immediately if it
is waiting; if a check is in progress, it finishes that check before exiting.
SIGTERM and Windows Ctrl+Break also request a graceful stop. Forced process
termination cannot guarantee graceful completion. Stop the API separately with
`Ctrl+C` in terminal A.

### Worker behavior

1. Start a cycle immediately; query IDs of currently active monitors in ID order.
2. Open a fresh session per monitor, re-read it and skip deleted/inactive records.
3. Call the existing `run_check()`, which commits one CheckResult, including
   target timeouts and HTTP failures. Log the saved result ID and up/down status.
4. Close the session after each check. If a check or its database transaction
   fails, close/roll back that session, log the error type and continue with the
   next monitor. A failed discovery query is retried in the next cycle.
5. Wait for the remainder of 60 seconds measured from cycle start using a
   monotonic clock and an interruptible event. If the cycle takes over 60 seconds,
   start the next cycle after completion; never overlap or queue missed cycles.

Newly created/enabled monitors are picked up on the next discovery query. A monitor
disabled after its check has already started may still receive that final result.
Each restart immediately begins a fresh cycle; missed checks are not backfilled.
Scheduling is in memory and there is no cross-process lock: running two workers
will create duplicate checks. Manual API checks can also coincide with worker
checks. Serial execution is intended for a small number of targets; it does not
guarantee an exact 60-second interval per target when checks are slow. Shutdown
waits for an in-flight HTTP/database operation; there is no hard shutdown deadline.

### Verify against a disposable local Docker PostgreSQL

These examples create monitors and send requests. Use an isolated project and an
authorized test target. Stages 1 and 2 were verified on Windows Docker PostgreSQL.
For a new installation, use the clean-volume acceptance check above.

First prepare the database, then run terminal A and terminal B as above:

```powershell
docker compose up -d db
python -m alembic upgrade head
python -m pytest -q
```

In terminal C, create a dedicated monitor so existing history is not confused
with this verification. This sends real HTTP requests from the worker to example.com.

```powershell
$base = 'http://127.0.0.1:8000'
$monitor = Invoke-RestMethod -Method Post -Uri "$base/monitors" -ContentType 'application/json' -Body '{"name":"Worker verification","url":"https://example.com"}'
$monitorId = $monitor.id
# Wait for discovery and completion; allow longer if many targets are configured.
Start-Sleep -Seconds 70
$first = @(Invoke-RestMethod -Uri "$base/monitors/$monitorId/checks?limit=100")
$first | Format-Table id, monitor_id, status_code, is_up, checked_at
Start-Sleep -Seconds 70
$second = @(Invoke-RestMethod -Uri "$base/monitors/$monitorId/checks?limit=100")
$second | Format-Table id, monitor_id, status_code, is_up, checked_at
```

Expect new result IDs without calling `/check`, roughly one per minute. A target
network failure should still produce a stored down result. Verify the rows directly
in PostgreSQL too (replace 123 with `$monitorId`):

```powershell
docker compose exec db sh -c 'psql -U "$POSTGRES_USER" -d "$POSTGRES_DB" -c "SELECT id, monitor_id, status_code, is_up, checked_at FROM check_results WHERE monitor_id = 123 ORDER BY id DESC LIMIT 10;"'
```

Disable the monitor, allow any in-flight check to finish, then compare the latest ID:

```powershell
Invoke-RestMethod -Method Patch -Uri "$base/monitors/$monitorId" -ContentType 'application/json' -Body '{"is_active":false}'
Start-Sleep -Seconds 15
$before = @(Invoke-RestMethod -Uri "$base/monitors/$monitorId/checks?limit=1")
Start-Sleep -Seconds 70
$after = @(Invoke-RestMethod -Uri "$base/monitors/$monitorId/checks?limit=1")
$before.id
$after.id
```

Expect the same latest ID (allow more settling time for a stuck network operation).
Re-enable with `{"is_active":true}` and verify results resume. Then press `Ctrl+C`
in terminal B and wait for `Worker stopped`. Confirm `/health` still responds from
terminal A and the latest result ID stays unchanged across 70 seconds. Restart
`python -m app.worker` and confirm an immediate new result. Finally deactivate this
verification monitor to retain its history without further checks.

## API

| Method | Path | Behavior |
| --- | --- | --- |
| GET | `/health` | Process liveness |
| GET | `/metrics` | Prometheus text-format metrics for the API process |
| GET | `/db-health` | Database readiness; 503 if unavailable |
| POST | `/monitors` | Create with name (1-100 characters) and HTTP(S) URL |
| GET | `/monitors` | List, using limit (default 50, maximum 100) and offset |
| GET | `/monitors/{id}` | Read one monitor |
| PATCH | `/monitors/{id}` | Update name, URL or is_active; explicit null rejected |
| DELETE | `/monitors/{id}` | 204 when deleted; 409 if history exists |
| POST | `/monitors/{id}/check` | Execute and persist a check |
| GET | `/monitors/{id}/checks` | Newest first; limit and offset pagination |

Example create body:

```json
{"name": "Example", "url": "https://example.com"}
```

Checks read response headers without downloading the body or following redirects.
HTTP 200-399 is up; other HTTP codes are down. HTTPX uses a 5-second timeout
for network phases, not a guaranteed total wall-clock deadline. Timeout results
store `error: "timeout"`; other transport failures store the exception class
name, without leaking raw exception details. Both failures are persisted with
`is_up: false` and `status_code: null`. A recorded failed check still returns
HTTP 200 from the API; its result describes the target's health.

History is retained: deactivate monitors with `{"is_active": false}` instead of
deleting ones with results. Manual checks remain available for inactive monitors;
the worker skips them. Editing a URL retains history under the same
monitor ID. New checks capture the URL and configuration revision at check time.
Migrated legacy rows have unverified provenance. See the [incident and provenance contract](docs/persisted-incidents.md).

## Metrics

`GET /metrics` exposes the default `prometheus_client` registry using
`generate_latest()` and `CONTENT_TYPE_LATEST`, scraped by the Compose Prometheus service.
It includes `python_info` and Python garbage-collection metrics. Default `process_*`
metrics (CPU, memory, etc.) are available in Linux containers; they are not provided
on native Windows by the library's default process collector. See the
[official collector documentation](https://prometheus.github.io/client_python/collector/).
These describe the API process, not the separate worker or monitored targets.

### Business check metrics

`app/metrics.py` defines two metrics, recorded once by the shared `run_check()`
after committing CheckResult. Manual API checks and scheduled worker checks both
use this path; no scheduling interval has changed.

| Metric | Meaning |
| --- | --- |
| `statusmonitor_checks_total{result="up"\|"down"}` | Committed checks, split by result; HTTP 200–399 is up, other statuses and transport errors/timeouts are down |
| `statusmonitor_check_duration_seconds` | Histogram of HTTP check time in seconds, including failed HTTP attempts; excludes database writes |

No URL, monitor ID or monitor name labels are used. Database commit failures do
not increment these metrics. They are process-local counters, reset on process
restart, not an authoritative count of all historical database rows. A crash
between commit and metric update, or before a scrape, may leave an unobserved check.

API `/metrics` exposes manual checks only. The worker starts a separate metrics
HTTP server on port 8001, scraped internally as `worker:8001/metrics` with job
`statusmonitor-worker`. Port 8001 is not published to the host in Compose. When
running `python -m app.worker` locally, that port must be available. The metrics
server shuts down with the worker and does not change the 60-second schedule.

PromQL examples across both processes:

```promql
# Current process-lifetime totals by result
sum by (result) (statusmonitor_checks_total)

# Checks per second by result over the last five minutes
sum by (result) (rate(statusmonitor_checks_total[5m]))

# Failed checks observed over the last hour (estimated by Prometheus)
sum(increase(statusmonitor_checks_total{result="down"}[1h]))

# Mean HTTP check duration in seconds
sum(rate(statusmonitor_check_duration_seconds_sum[5m]))
/ sum(rate(statusmonitor_check_duration_seconds_count[5m]))

# Approximate p95 duration across API and worker
histogram_quantile(0.95, sum by (le) (rate(statusmonitor_check_duration_seconds_bucket[5m])))
```

Rates need multiple scrapes; duration queries have no useful value without checks
in the selected window. For local verification:

```powershell
python -m pytest -q
docker compose up --build -d
docker compose restart prometheus
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
```

Confirm both `statusmonitor-api` and `statusmonitor-worker` are UP on Targets.
Create an active monitor for `http://api:8000/health` using Swagger UI, note its ID,
and invoke `POST /monitors/{id}/check`. After the next scrape, query
`statusmonitor_checks_total{job="statusmonitor-api",result="up"}` and verify it
increased. Wait at least 60 seconds plus the 15-second scrape interval, then
verify `statusmonitor_checks_total{job="statusmonitor-worker",result="up"}` and
`statusmonitor_check_duration_seconds_count` increased too. A monitor targeting
`http://api:8000/nonexistent` exercises the down counter (HTTP 404). Deactivate
test monitors when done. No manual request is needed for the worker increment.

After installing updated dependencies and restarting the API, or rebuilding with
`docker compose up --build -d`, inspect the endpoint:

```powershell
curl.exe -i http://127.0.0.1:8000/metrics
```

Expect HTTP 200, a Prometheus text content type, `# HELP` / `# TYPE` lines and a
`python_info{...}` sample. No Prometheus server or Grafana is needed for this check.

### Prometheus service

Start the stack from the repository root:

```powershell
docker compose config --quiet
docker compose up --build -d
docker compose logs --tail=50 prometheus
```

Open [Prometheus](http://127.0.0.1:9090) and its
[Targets page](http://127.0.0.1:9090/targets). After API readiness and one scrape
interval (15 seconds), the `statusmonitor-api` target should be **UP** with endpoint
`http://api:8000/metrics`. Compose DNS resolves `api` on the internal network;
the scrape target does not use the host's published API port or `localhost`.

In the query page, evaluate:

```promql
up{job="statusmonitor-api"}
```

Expect `1`. Then query an existing Linux process metric:

```promql
process_cpu_seconds_total{job="statusmonitor-api"}
```

This cumulative API-process CPU time can be zero on an idle process. You can also
query `python_info{job="statusmonitor-api"}`. These are existing runtime metrics,
not worker or business metrics. For a DOWN target, inspect the error on Targets,
`docker compose logs api prometheus`, and the API's `/metrics` response.

Configuration is mounted read-only at `/etc/prometheus/prometheus.yml`; after
editing it, run `docker compose restart prometheus`. Validate it with:

```powershell
docker compose exec prometheus promtool check config /etc/prometheus/prometheus.yml
```

The UI is published only on `127.0.0.1:9090`. The named `prometheus_data` volume
stores samples at `/prometheus`, following the
[official Docker storage setup](https://prometheus.io/docs/prometheus/latest/installation/).
Retention is 15 days. Ordinary `docker compose down` followed by `up -d` reuses
that volume within the same Compose project; `down -v` deletes it. To verify
persistence, query a graph time range containing samples from before down/up;
those samples should remain, with a gap while Prometheus was stopped.

Docker execution is unavailable in the Codex environment; target UP, real scraping
and retained samples must be verified locally using these steps.

## Grafana (Stage 4.4a)

Grafana queries Prometheus; Prometheus continues to scrape API and worker every
15 seconds. Grafana does not query the application's PostgreSQL database.
Compose connects the services on its default network, where `prometheus` resolves
to the Prometheus container. The data source therefore uses
`http://prometheus:9090`, not localhost (which would mean Grafana itself).

```powershell
docker compose config --quiet
docker compose up -d
docker compose logs --tail=50 grafana
Invoke-RestMethod http://127.0.0.1:3000/api/health
```

Open [Grafana](http://127.0.0.1:3000). On a fresh Grafana volume, sign in with
username `admin` and password `admin`, then choose a new password when prompted.
The port is bound only to host loopback. Subsequent logins use your changed password.

Under **Connections → Data sources**, `Prometheus` should already exist and be the
default. In **Explore**, select it, switch to the PromQL code editor, and run:

```promql
up{job=~"statusmonitor-api|statusmonitor-worker"}
```

Expect two series with value 1 when both targets are healthy. You can also query
`statusmonitor_checks_total` to inspect existing business metrics. If no data appears, wait one scrape interval and check
[Prometheus Targets](http://127.0.0.1:9090/targets) and `docker compose logs grafana prometheus`.

Configuration details:

- `grafana/grafana:13.3.0` pins the image version instead of using `latest`.
- `grafana_data:/var/lib/grafana` persists Grafana's users, settings and local
  database. It is separate from `prometheus_data`, which stores metric samples.
- The read-only provisioning directory contains version-controlled data-source
  configuration, automatically applied on startup. `uid: prometheus` is a stable
  identity for future dashboards; `access: proxy` makes Grafana's server send queries;
  `editable: false` keeps this configuration managed by the file.
- `timeInterval: 15s` matches Prometheus's scrape interval; it does not change scraping.
- `depends_on: service_started` starts Prometheus first but does not guarantee it
  is ready yet; queries can briefly fail during startup and work once it is ready.

After editing provisioning, run `docker compose restart grafana`. Ordinary
`docker compose down` preserves named volumes for the same project; `down -v`
deletes Grafana, Prometheus and PostgreSQL data. To test Grafana container recreation
without deleting data, use `docker compose up -d --force-recreate --no-deps grafana`,
then confirm your changed password and the provisioned data source still work.
See [Grafana provisioning documentation](https://grafana.com/docs/grafana/latest/administration/provisioning/).

## Status Monitor Overview (Stage 4.4b)

```powershell
docker compose config --quiet
docker compose up -d --no-deps grafana
docker compose logs --tail=100 grafana
```

The command recreates Grafana when its mounts have changed, retaining its volume.
Open [Status Monitor Overview](http://127.0.0.1:3000/d/statusmonitor-overview), or
find it under **Dashboards → Status Monitor**. Use your existing Grafana login.
Default time range is one hour, auto-refresh is 15 seconds, timezone is your browser's.

| Panel | Query meaning and units |
| --- | --- |
| API / Worker — scrape status | Instant `up`: 1 = UP, 0 = DOWN; missing series = No data. This is scrape availability, not target website health or proof the worker is scheduling checks. |
| Check rate by process and result | `sum by (job, result) (rate(statusmonitor_checks_total[5m]))`, filtered to the API/worker jobs: checks/second, separated by process and up/down result. |
| HTTP check duration — p95 by process | `histogram_quantile(0.95, sum by (job, le) (rate(statusmonitor_check_duration_seconds_bucket[5m])))`, filtered to the two jobs: duration in seconds. |
| Checks in the last hour — estimated | `sum by (job, result) (increase(statusmonitor_checks_total[1h]))`, filtered to the two jobs: estimated checks over one hour ending at the selected end time. |

Counters accumulate until a process restart. `rate` computes a per-second rate;
`increase` estimates the increment within the window. Both handle counter resets,
and are applied before aggregation. The one-hour panel always uses `[1h]`, even
when you choose a different dashboard time range. Extrapolation can produce
fractional counts: use PostgreSQL history when exact historical counts are needed.

Histogram buckets count checks below each duration boundary (`le`). The p95 query
first computes bucket rates, preserves `le` and process (`job`), then interpolates
the duration below which approximately 95% of observed checks fall. It is not an
average, maximum, or average of per-process percentiles. Bucket spacing and small
sample sizes limit precision. No checks in the window means an undefined p95;
missing data is deliberately not replaced with zero. Rates require multiple scrapes.

`grafana/provisioning/dashboards/statusmonitor.yml` tells Grafana to load JSON from
`/var/lib/grafana/dashboards`, mounted read-only from `grafana/dashboards`.
The JSON uses data-source UID `prometheus` and stable dashboard UID
`statusmonitor-overview`. Grafana imports it at startup and polls every 30 seconds.
Edit the repository JSON to change panels: UI saving is disabled so Git remains
the source of truth. Restart/recreation restores the definition from these files.
Removing the JSON also removes the provisioned dashboard on reconciliation.
This follows [Grafana dashboard provisioning](https://grafana.com/docs/grafana/latest/administration/provisioning/#dashboards).

To verify, check both status values, run a manual check and wait for a worker cycle
plus a scrape, then inspect the rate/count series. Allow several minutes for the
5-minute rate/p95 panels. Restart Grafana and confirm the same dashboard URL loads.
No business code or Prometheus scrape configuration changes are required.

## Tests

```powershell
python -m pytest -q
```

The default suite uses deterministic fixtures, in-memory SQLite and mocked HTTP calls.
It runs without Docker or public websites. Worker persistence tests use SQLite,
and cadence, retry and signal tests use mocks without sleeping for 60 seconds.
The ML replay tests against the configured PostgreSQL require explicit opt-in
and run read-only. See the feature contract below for the command.
Upstream Starlette/AnyIO deprecation warnings are currently visible.

## Deployment status

Currently intended for trusted local development. The API has no authentication
or target-network restrictions: accepting URLs enables requests from the server's
network, including private addresses. Do not expose it as a public write API.
Before deployment, add access controls and an explicit outbound network policy.
The installed single-operator environment includes Prometheus, Grafana, an independent
Shadow Worker and a read-only Dashboard. Its operator permissions and snapshot bridge
are specific to that installation. The [handover](docs/handover.md) distinguishes
this deployment from the Windows product and the isolated test environments.

## Worker reliability assessment (Stage 5a)

See [the assessment and fault-injection plan](docs/worker-reliability-assessment.md)
for existing recovery behavior, limitations, test evidence and proposed minimal changes.
This assessment adds tests only; it does not change the runtime reliability policy.

## Disposable automated remediation MVP

See [the demo and audit documentation](docs/remediation-mvp.md). Run
`scripts/demo-remediation.ps1` to create a separate local blue/green demo, detect
three failed checks, roll back traffic once to a verified baseline, and verify
three successful recovery checks. This does not give the existing API or worker
Docker access. Containerized execution remains unverified until Docker Desktop
is available; the implementation includes automated SQLite tests.

## Persisted Incident + Dry-run Recovery Decision (Stage A)

The separate detector consumes committed automatic CheckResults, opens an Incident
on three consecutive failures, and passively resolves it after three consecutive
successes. Manual/legacy checks are excluded; configuration revisions prevent
mixing evidence across target changes. Recovery is denied by default. A local
administrator may configure a managed-service mapping for a dry-run recommendation;
no Docker operation is executed. See [design, policy and acceptance steps](docs/persisted-incidents.md).

```powershell
# Disposable PostgreSQL migration, concurrency and real worker HTTP acceptance:
.\scripts\verify-incidents.ps1
```

The script requires Docker Desktop and preserves independent test volumes.
Docker execution was unavailable during implementation; real integration results
must be obtained before enabling a recovery executor in Stage B.

## ML data readiness assessment

With the existing PostgreSQL running, run `python -m ml.profile` from the repository root.
Add `--json` for machine-readable output. The CLI reads a single database snapshot and
reports sampling gaps, latency distributions and candidate-window coverage.
See the [data readiness guide](docs/ml-data-readiness.md) for schema support, eligibility rules and an actual report excerpt.

## ML feature replay

With the existing database running, use `python -m ml.replay` to count which
anchors yield complete or partial HTTP feature vectors. The old schema supports
diagnostic replay only. The current schema uses automatic checks within each
recorded monitor revision. For the five features, window rules and Python API,
see the [v1 feature contract](docs/ml-feature-contract.md). The
[Task 002C plan](docs/ml-data-collection-plan.md) covers a restore rehearsal,
an approved migration and prospective data collection.

## Offline anomaly baselines

The [baseline and evaluation guide](docs/ml-baseline-evaluation.md) describes the
fixed thresholds, robust median/MAD scorer, time-purged splits and independent
event labels. Run `python -m scripts.verify_ml_evaluation` for a disposable
PostgreSQL and loopback HTTP experiment. Production collection runs separately.

For the real 60-second worker experiment, four-method comparison and trusted
local Isolation Forest artifacts, follow the [controlled study guide](docs/ml-controlled-study.md).
The Python 3.12 CI job runs regression and disposable PostgreSQL tests on pull requests.

The [independent shadow inference guide](docs/shadow-inference.md) covers the opt-in
lab worker, separate migration, prediction evidence, retries and Grafana Explore queries.
Run `python -m scripts.verify_shadow` for the short isolated Docker acceptance.
The [production Shadow runbook](docs/production-shadow.md) covers fixed-v1 authorization,
the provisioned Grafana dashboard, retention, rollback and independent startup.
Run `python -m scripts.verify_shadow_readiness --full` for the disposable migration and load rehearsal.

Use the [local reporting CLI](docs/monitoring-reports.md) for Simplified Chinese, Japanese or English text, Markdown or structured JSON
with check coverage, latency, Shadow predictions, incidents and evidence references.
The [multi-source evidence guide](docs/multisource-evidence.md) covers short Windows captures,
time-aligned diagnostic reports, the local language mock and bounded fault experiments.
The [grounded OpenAI reporting guide](docs/openai-reporting.md) covers offline reports, private transfer previews,
synthetic evaluation and explicitly authorized one-shot Responses API requests.
Use the [continuous evidence guide](docs/continuous-evidence.md) to retain Windows host samples,
correlate historical HTTP events and run the resumable, budgeted synthetic evaluation suite.
The [network and host observability guide](docs/network-host-observability.md) covers independent path probes,
process and interface counters, isolated acceptance and the original Dashboard read contract.
Run `python -m reporting.local_network --minutes 5` to inspect recent physical interface readings
and optionally compare archived target and control probes from the same observation point.
Add `--knowledge` to a local report to show cited runbook checks alongside its evidence.
The [runbook guide](docs/local-runbooks.md) covers scope, citations and offline retrieval evaluation.
Use `python -m reporting --synthetic-case overlap --provider mock --rag --lang en-US`
to try an event-scoped differential with conditional follow-up checks. See the
[RAG diagnosis guide](docs/rag-diagnosis.md) for the three-arm comparison and bounded synthetic pilot.
