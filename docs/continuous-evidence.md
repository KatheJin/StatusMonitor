# Continuous Windows host evidence and resumable diagnostic evaluation

## Collect and read host history

From the checkout, activate the project Python environment and use a separate ordinary-user PowerShell window.

```powershell
python -m reporting.host_monitor
# Stop with Ctrl+C in this window. Run the same command to append again.
```

The foreground process samples every five seconds plus acquisition time. The private default archive is `%LOCALAPPDATA%\StatusMonitor\telemetry\history.db`. The OS releases its single-writer lock on exit. Readers can run concurrently. A custom path can be shared between the collector and reporter via `STATUSMONITOR_HOST_HISTORY`. Explicit `--history` (collector) and `--host-history` (reporter) override it. Choose a local, user-protected, non-synchronized directory outside Git. Keep the archive and its SQLite sidecars together. Sampling ends on user logoff, shutdown or Ctrl+C. Collection resumes when the operator starts it again.

```powershell
$end = [DateTimeOffset]::UtcNow
$from = $end.AddMinutes(-30).ToString("o")
$to = $end.ToString("o")
python -m reporting --monitor 9 --revision 1 --start $from --end $to --route local --prometheus
python -m reporting.host_monitor --interval 2 --samples 8 --history "$env:TEMP\sm-limited-host.db"
python -m scripts.verify_host_history
```

The offline reporting CLI discovers the archive even after the collector exits. `--no-host-history` opts out. An explicit one-off `--evidence-file` takes precedence. Frozen synthetic LLM evaluation never reads this archive. The optional `--prometheus` flag adds the existing scrape evidence independently.

| Evidence | Source and meaning |
| --- | --- |
| CPU, available memory | Native formatted CPU utilization (%) and available physical memory (bytes). |
| Physical disk | Aggregate native physical-disk counters. Byte rates use the performance clock. Latency in ms/op requires completed operations. |
| Physical network | Read and write B/s, negotiated link speed and link state per hashed physical adapter. Virtual WSL/Docker interfaces are excluded. |
| Suspend/resume | System Kernel-Power 42/107 events, including a bounded 24-hour lookback (up to 64 events) on startup, refreshed roughly once a minute. Re-reading the same event preserves its first observation. Absence or denied access cannot establish a power transition. |

Each completed sample commits atomically. Event and observation timestamps are UTC. A restart needs a fresh counter pair. A decreasing counter, clock break or prolonged interval yields an explicit unavailable rate. Reports select by event time in `[start,end)` and observations available by the report snapshot. Host correlation retains the existing prior-only freshness limits. First/last sample and internal gaps longer than twice the configured cadence plus four seconds describe observed coverage. Leading/trailing unobserved time and gaps are unknown. Reports over 8,192 observations retain bounded neighborhoods of report events, include the coverage summary, and label their selected maxima. Oversized neighborhoods degrade to the HTTP report.

Age and row limits apply on each append, with defaults of seven days and 750,000 observations, whichever expires first. Multiple physical interfaces increase rows per sample. At 17 observations every 5 s the row limit covers about 2.55 days before allowing for acquisition time. Configure `--retention-days` (1–90), `--max-rows` (32–2,000,000) and `--interval` (1–30 seconds) before choosing the history horizon. Freed SQLite pages are reused. Disk usage includes indexes, free pages and the temporary write-ahead log. A row cap is not a byte quota. Unobserved history preceding first use cannot be reconstructed.

Optional `--metrics-port 9187` exposes the latest valid readings and last archive timestamp on `http://127.0.0.1:9187/metrics`. Stale samples expire. A host-local scraper can query `statusmonitor_host_measurement{metric="cpu"}`. Existing containerized Prometheus and Grafana keep their current configuration. Docker-to-host reachability of a loopback-only listener depends on the host networking setup. Durable local association works without scraping this listener. Collector failure has no dependency path to monitoring or Shadow.

The short Windows acceptance reads eight real samples and requests one slow HTTP 200 from an ephemeral loopback fixture. It closes the writer before re-reading the samples, verifies prior CPU alignment, and prints archive bytes plus a process-tree CPU-time/working-set snapshot. It uses only temporary private files. A 907 ms response aligned with twelve metric kinds in the implementation run. This checks historical association. Attribution to a download, resource contention, or a WAN outage needs independent path or process evidence.

## Evaluate the frozen suite

The suite uses the existing 15 synthetic stimuli, independent oracle and three held-out cases. `preview` shows every exact outbound body, per-case digest, dataset identity, model and total budget in one local JSON document. A batch approval binds these bodies, the oracle, selected case order, mode and request ceiling. Nothing in a preview opens a network connection. All batch commands are synthetic-only.

```powershell
$model = 'gpt-5.4-mini-2026-03-17'
$dir = Join-Path $env:LOCALAPPDATA 'StatusMonitor\evaluation'
$mock = Join-Path $dir 'frozen-v1-mock.db'
python -m reporting.batch run --mode mock --model $model --budget 15 --new --journal $mock
python -m reporting.batch summary --journal $mock
python -m reporting.batch show --journal $mock --case mixed-path
```

For a separately authorized live trial, exclude the previously billed pilot. These two commands only prepare and inspect its remaining 14 synthetic requests.

```powershell
$scopeArgs = @('--mode','openai','--model',$model,'--budget','14','--exclude','mixed-path')
$preview = python -m reporting.batch preview @scopeArgs | ConvertFrom-Json
$preview.requests | ConvertTo-Json -Depth 40
$live = Join-Path $dir 'frozen-v1-live-remaining.db'
```

After separate authorization, with an environment key supplied by the operator, start at most one new case if desired. The application never opens a key store.

```powershell
python -m reporting.batch run @scopeArgs --journal $live --new --approve-transfer $preview.approval_sha256 --limit-this-run 1
# Continue the same approved scope and budget; omit --new on every resume.
python -m reporting.batch run @scopeArgs --journal $live --approve-transfer $preview.approval_sha256
python -m reporting.batch summary --journal $live
```

For a fresh independent 15-case cohort, preview with `--budget 15` and omit the exclusion. This would bill the pilot case again. Each case can issue at most one request in this journal, including fallbacks. Transactions reserve a slot before dispatch. An interrupted request without a durable receipt stays `unconfirmed`, counts against the cap and is never automatically retried. A completed fallback or grading failure retains its individual report. Authentication, quota and other persistent configuration errors stop the current invocation. Resuming processes only previously unreserved cases. Preserve the original journal: a deliberately new file is a new budget with no knowledge of prior charges. Keep it local; do not restore an older copy over live progress or use multiple file copies for the same trial.

Exit 0 means all selected cases returned validated results. Exit 3 means there are pending, unconfirmed, fallback or ungraded cases (including an intentional per-invocation limit). Exit 2 indicates invalid configuration or journal access failure. Summary and show operate offline. Quality rates use the frozen oracle and their reported denominators: inspect selected, reserved, completed and published counts together. API latency uses nearest-rank p50/p95 on confirmed external attempts; mock timings do not enter that distribution. Missing receipts keep totals unknown and known-cost subtotal separate. No API charges occur in mock mode.

The user-reported one-case pilot used 748 input tokens, 179 output tokens and an estimated USD 0.0013665. At exactly that usage per case, 14 more cases would cost USD 0.019131, or USD 0.0204975 for a fresh 15-case run. These are planning scenarios. The API receipt and applicable rate determine each estimate. The pilot and offline mock do not establish quality for the remaining real responses.
