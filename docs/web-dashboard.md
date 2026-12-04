# Local observability dashboard

The dashboard serves a React and TypeScript workspace and a scoped FastAPI reader from one loopback address. The standalone entry point leaves the monitoring API, collectors, Shadow, and Grafana running independently. The default workspace is a repeatable six-hour **synthetic demo**. Its clock is frozen. Refresh re-reads the selected snapshot.

## Run on Windows

Use Python 3.12 with the project's development dependencies, Node 24 and npm. From the repository root, build once and start the local process in the foreground.

```powershell
npm.cmd --prefix web ci
npm.cmd --prefix web run build
.\.venv-test\Scripts\python -m dashboard --port 8765
```

Open [the dashboard](http://127.0.0.1:8765). Press **Ctrl+C** in the server terminal to stop it. On a fresh checkout create a virtual environment first and install `requirements-dev.txt`. The built page loads its fonts, icons and scripts locally. Source links in the Knowledge Base open only when selected.

## Read an observation

| Page | Working with the data |
| --- | --- |
| Overview | Choose a Monitor, revision and UTC range. The chart shows measured successful request latencies. Hover or use the arrow keys for timestamps. The outcome distribution uses automatic checks. The worker panel shows runtime evidence at the snapshot time. |
| Monitors | Switch targets, inspect the recorded configuration reference, enabled flag and per-check history. Create, edit, pause and probe controls are disabled. The server exposes only reads. |
| Host & network | Select an archived CPU, memory, disk, adapter or optional process series. Compare the recorded target and control from each observation point. Missing protocol timings remain empty. Host and Docker vantage points have distinct meanings. |
| Anomalies & incidents | Page through timestamped events, expand evidence and counterevidence, inspect fixed:v1 scores and thresholds, or open a focused diagnosis. Incident details are limited to the existing report projection. |
| AI diagnostics | Generate the deterministic local report or exercise the validated local RAG mock. Read conditional checks and cited runbook paragraphs. Export the result as UTF-8 Markdown or JSON, including its source and as-of time. Broad evidence sets may trigger the existing deterministic fallback. |
| Knowledge base | Search approved, current runbook sections by citation, scope, tag or text. Inspect applicability, limitations and official source links. Unmatched searches have an empty state. |
| Settings | Change the language, check the data source and review collection, retention and diagnosis boundaries. Language preference is saved in the current browser. |

The same evidence can be rendered in Simplified Chinese, Japanese and English. The demo's last hour on Checkout API r2 contains **52 UP and 4 DOWN**, **56/60** occupied sampling slots and **54/56** eligible checks scored. The four absent slots contribute no UP or DOWN observations. Monitor 2 has synthetic target and control observations. Monitor 3 is disabled and has no checks. To explore overlapping resource signals, select Monitor 1 r2 and **2026-12-04 11:47–11:48 UTC**, then generate a report in AI diagnostics. The evidence supports competing explanations and a conditional investigation. It cannot establish a root cause.

[Desktop overview](images/dashboard/overview-en.png) · [Japanese diagnostic report](images/dashboard/diagnostics-ja.png) · [Chinese mobile overview](images/dashboard/overview-mobile-zh.png)

## Data access and deployment boundary

| Approach | Trade-off and choice |
| --- | --- |
| Read Windows history from an existing Docker service | A live SQLite database can depend on its WAL and locking semantics. Exposing a user directory would give a container access beyond the requested series. The dashboard needs no Docker mounts. |
| Provide a separate live host telemetry API | This can offer fresh measurements, but introduces another cross-boundary service with authentication, deadlines, retention and availability requirements. Defer until there is a specific freshness requirement. |
| Export one bounded database scope and serve verified local archives | Implemented. A separate operator-side exporter opens a read-only PostgreSQL snapshot. A host FastAPI process serves a sanitized, immutable dashboard snapshot and optional checkpointed lab archives. Browser reads never connect to PostgreSQL or a live collector. Snapshots trade freshness for isolation and repeatable diagnosis. |

The operator configures files at process startup. The HTTP contract accepts no file, hostname, connection URL or provider endpoint. The exporter accepts only the loopback lab databases `sm_dashboard_lab` and `sm_shadow_lab`, and checks the physical database name, fixed database login, membership and absence of table/column write privileges. It reads a single Monitor/revision in a `REPEATABLE READ READ ONLY` transaction with a 3 s connection timeout, 1 s lock timeout and 5 s statement timeout. The export uses generic monitor labels and includes category codes in place of raw error text. It omits target URLs, individual prediction feature payloads, database secrets and private monitor names. A scope without a Shadow authorization has no scores. Outputs are published to new files outside Git. Keep the destination in a directory with owner-only permissions.

For an already provisioned **isolated** lab with the reader's libpq authentication configured locally, the following illustrates a one-scope export. Supply its actual host port, a time range in the past, and a new private file. The automated rehearsal below provisions its own lab and role.

```powershell
.\.venv-test\Scripts\python -m dashboard.export --database sm_shadow_lab --port 55432 --monitor 1 --revision 1 --start 2026-01-01T00:00Z --end 2026-01-01T00:15Z --output "$env:TEMP\dashboard-lab.db"
.\.venv-test\Scripts\python -m dashboard --lab-snapshot "$env:TEMP\dashboard-lab.db" --port 8765
```

For host or path data in the same lab, use a private dedicated directory and place consistent, checkpointed SQLite copies beside the exported file. Supply `--host-archive FILE` and optionally `--path-archive MONITOR REVISION FILE` (up to two). The reader validates the existing archive contracts. It never auto-discovers the user's live history. An unavailable archive is shown explicitly. Runtime metrics in the demo are synthetic timestamped samples. A PostgreSQL-only export has no Prometheus observations. Grafana remains the engineering interface for live metrics.

## HTTP and metric contract

Requests under `/api/dashboard/v1` require `X-Dashboard-Client: dashboard-v1`. Successful envelopes carry `version`, `source`, `as_of` and `data`. Range bounds use timestamps with explicit offsets, normalized to UTC and interpreted as `[start,end)`. Use `workspace` to discover valid monitors, revisions and the available time range.

| GET | Inputs and results |
| --- | --- |
| `workspace` | Source metadata, read-only mode, range and selector options. |
| `summary` | Monitor, revision, start, end. Returns observed outcomes, latency, occupied slots, scored/eligible counts, authorized sample series, archive quality and recent events. |
| `timeline` | Same scope, optional limit (1–50) and opaque cursor. Returns events and their evidence dictionary. Cursor is bound to scope and snapshot; order uses UTC event time and anchor ID. |
| `diagnosis` | Same scope, language and mode (offline or mock). Returns the existing `monitor-report-v1`, its localized presentation and Markdown. External models are unavailable through this API. |
| `knowledge` | Optional language and bounded search query. Returns accepted paragraph citations, localized guidance and sources. |

Observed availability uses UP / automatic checks. Sampling coverage counts distinct occupied 60-second slots / expected slots. Shadow coverage uses normal plus anomaly / authorized anchors. Latency percentiles use finite, nonnegative successful responses. A missing denominator yields null. Empty/stale series keep gaps. Host series join samples only for a known collection cadence. Runtime scrape times are separate from the history range. The existing event budget is 128 anchors with an omission count; the incident display carries up to 20 details. A snapshot with more incident details than the bridge can preserve must be exported in a shorter range.

The service accepts up to three concurrent API reads, bounded SQLite queries, up to 12,000 checks per scope, at most seven days per snapshot, and up to 96 MiB for the main file. Host and path reads share a four-second query budget and preserve the existing archive bounds. Loopback client/Host and same-origin checks, a custom request header, fixed query parameters, no CORS, a same-origin content policy and disabled access logs protect the local boundary. They assume a trusted local user. Do not publish or reverse-proxy this local application on a shared interface.

## Acceptance

```powershell
.\.venv-test\Scripts\python -m pytest -q
.\.venv-test\Scripts\python -m scripts.verify_dashboard_postgres
npm.cmd --prefix web test
npm.cmd --prefix web run build
$env:DASHBOARD_TEST_PYTHON=(Resolve-Path .venv-test/Scripts/python.exe).Path
npm.cmd --prefix web run e2e
```

The PostgreSQL 16 rehearsal creates and removes one RAM-backed disposable container. It checks the core-only projection and then the real independent Shadow migration with a bounded authorization, historical scores outside that authorization, and an unscored backlog. Playwright uses installed Edge on Windows and Chromium in Linux CI. It starts a separate instance on port 18765. Set `DASHBOARD_SCREENSHOTS=1` to regenerate the three synthetic screenshots. The browser suite checks empty and error states, range selection, gaps, HTTP 503/slow responses, overlapping hypotheses, disabled path collection, paired observations, multilingual reports and local downloads.

## Next authorization decisions

1. **Production snapshots.** Approve the precise database and cluster, read-only role and column grants, Shadow read policy, Monitor/revision, retention, refresh frequency and protected destination. Rehearse authorized and unauthorized rows, export cost and freshness on an isolated copy first. Switch atomically to a newly verified snapshot. Keep audit records outside the web root.
2. **Network visibility.** Approve each target and independent control, vantage, cadence, time budget and rollback procedure. Preserve the current host writer until a scheduled handover, then validate timestamps and resource cost. A healthy internal service cannot establish WAN reachability.
3. **AWS.** Start with a private snapshot reader and protected storage. Require identity, TLS, scope authorization, rate limits, audit and cost controls before any shared deployment. A separately approved, narrowly scoped collector can push minimized host snapshots. Keep Windows files and database credentials out of the web tier.
4. **Future mutations.** Require per-action authorization and an explicit confirmation including the target, revision and effect, plus CSRF protection, audit and independent acceptance before enabling monitor changes or manual probes.
