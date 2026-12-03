# Local monitoring reports

Run the CLI from the checkout using the existing Python environment and PostgreSQL configuration. The default reads the local database and uses deterministic calculations. No API, paid provider, network probe or Docker command is required by the reporter. Choose the Monitor, recorded revision and two offset-aware timestamps. The example dates below are illustrative.

```powershell
python -m reporting --monitor 1 --revision 1 --start 2025-01-01T00:00Z --end 2025-01-01T01:00Z
python -m reporting --monitor 1 --revision 1 --start 2025-01-01T00:00Z --end 2025-01-01T01:00Z --format json --prometheus
```

Text defaults to Simplified Chinese. Use `--lang zh-CN|ja-JP|en-US` for reports, saved cases and evaluation summaries. See [diagnostic plans](diagnostic-plans.md) for offline re-rendering and PowerShell 5.1 export. JSON uses stable English field names. Support references in each claim resolve to keys in `supporting_evidence`. Empty findings, unknown state and zero observed incidents have distinct meanings. Schema or required data access failures return a nonzero exit code and a redacted incomplete result. The optional Prometheus snapshot can fail independently.

### Reading and exporting a report

Text is the terminal default for monitoring reports, saved cases and batch summaries. Use `--format markdown` for Markdown on stdout, or `--format json` for the complete machine-readable contract. The same evidence supports all three views. The Chinese report identifies its origin, presents measured health and coverage, and links timeline observations, alternative explanations and counterevidence to local evidence IDs. A validated live answer, a local mock and a deterministic fallback have distinct authorship labels. A paid request that fell back contributes a receipt but no published model diagnosis.

```powershell
$dir = Join-Path $env:LOCALAPPDATA 'StatusMonitor\evaluation'
$old = Join-Path $dir 'frozen-v1-live-remaining.db'
python -m reporting.batch show --journal $old --case steady
python -m reporting.batch show --journal $old --case service-503 --output (Join-Path $dir 'service-503.md')
python -m reporting.batch summary --journal $old --format markdown

$end = [DateTimeOffset]::UtcNow
$from = $end.AddMinutes(-30).ToString("o")
$to = $end.ToString("o")
python -m reporting --monitor 9 --revision 1 --start $from --end $to --route local --output (Join-Path $dir 'monitor-9.md')
```

The Markdown writer creates a new UTF-8 file in an existing private directory outside the checkout. This avoids PowerShell redirection changing the encoding. Choose a fresh name for each export. Reading saved cases and generating default monitoring reports makes zero provider requests. Private reports may contain precise event times and local evidence identifiers.

## What the numbers measure

| Field | Definition |
| --- | --- |
| Period and scope | Half-open UTC interval `[start,end)`, at most 31 days, for automatic checks of one Monitor and recorded revision. Manual and legacy rows are excluded. The database uses a single repeatable-read, read-only snapshot with connection, lock and statement timeouts. Over 50,000 selected checks requires a shorter period. |
| Availability | UP / actual checks, or null with zero checks. DOWN describes the result at the observing client. An HTTP error or timeout alone cannot identify which system failed. |
| Sampling coverage | Occupied 60-second slots / ceiling of interval duration in minutes. Slots start at the requested start. Duplicate samples in a slot count once. Expected coverage assumes continuous enablement; past enablement intervals are unavailable. Gaps over 120 seconds include both period edges. The longest has its own UTC bounds. |
| Success latency | Linear-interpolated p50, p95 and p99 over finite, nonnegative UP durations in milliseconds. The count of invalid/missing UP durations is separate. Successful requests taking at least 500 ms are reported as slow observations. This per-request indicator is independent of fixed-v1 window scoring. |
| Shadow coverage | Normal plus anomaly / authorized automatic anchors in this interval. Null if none are authorized. Pending, warm-up, invalid input, temporary failure and unavailable model remain distinct. A missing schema or authorization is recorded explicitly. Consecutive anomalous anchors within 120 seconds form an episode; an intervening unscored/normal anchor or longer gap breaks it. Episodes are clipped to the reporting interval. |
| Incidents | Count recorded incidents with positive overlap with the interval for this Monitor and revision. Show up to 20 IDs and times. Status of the detector process requires its own observation. |
| Knowledge time | Selection uses check event time. Predictions and incidents reflect what the database snapshot knows when the report runs. A rerun after a late prediction can change coverage. This is not an as-of historical reconstruction of the consumer. |

The optional `--prometheus` switch reads an allowlisted query at the snapshot timestamp from loopback port 9090. It returns only recent, uniquely identifiable scrape status, scorer readiness and backlog measurements with their sample times. A missing sample stays unknown. The CLI does not infer earlier component availability from these readings. If an operator has just inspected the correct Compose project, they may supply `--detector-state stopped` or `running` together with `--detector-observed-at <offset timestamp>`. The CLI accepts observations within the preceding 120 seconds and identifies their operator provenance. With no observation the state is unknown.

## Provider boundary

The optional [OpenAI diagnostic provider](openai-reporting.md) adds an exact transfer preview,
a separate grounded Chinese composition contract and a synthetic-only evaluation command.

For optional Windows, network and retained scrape evidence, see the
[multi-source contract and operating guide](multisource-evidence.md).
The additive JSON `correlation` object has its own evidence dictionary and version.

`--mock-provider` exercises an in-process provider with zero API cost. Its only output is a priority selection from the diagnostic checks already supported by the deterministic report. This keeps numerical values, facts, hypotheses and their evidence references under program control. The JSON contract contains a summary, confirmed facts, observed anomalies, possible causes, supporting evidence, missing evidence, diagnostic checks and limitations.

The priority-selection mock and the optional grounded adapter share the bounded asynchronous provider boundary. The grounded adapter uses its own evidence schema, token/cost receipts and local claim validator. The diagnostic choice cannot affect monitoring, incident state or recovery. See the [wire contract and limits](openai-reporting.md).

For example, a synthetic interval with 3 UP checks and 1 DOWN check in 3 of 5 slots has observed availability 75% and sampling coverage 60%. One failed observation and two empty slots support different findings. Neither an HTTP timeout nor an empty slot establishes an internet outage, CPU contention or disk saturation.

## Tests

Run `python -m pytest tests/test_reporting.py` and the full `python -m pytest`. CI additionally checks the CLI on a core-only physical PostgreSQL database and on the scoped production-shaped fixture in `python -m scripts.verify_shadow_readiness`. Only synthetic inputs are used there. Store actual reports, manifests and backups outside Git.
