# Multi-source evidence and anomaly explanations

The reporting CLI can combine a local capture, timestamped Prometheus scrapes and the existing PostgreSQL snapshot. The report runs independently of both workers. Collection is operator-initiated and bounded. The feature schema, incident rules and recovery authorization stay independent of these diagnostic observations.

## Capture and report

Use the same Windows host as the monitored Compose deployment. Save the new capture outside the checkout in a private directory. The command requires the existing Python environment, an installed PowerShell with permission to run the local script, and ordinary read access to the relevant counters. It does not install an exporter.

```powershell
$start = [DateTimeOffset]::UtcNow
$file = Join-Path $env:LOCALAPPDATA ("sm-evidence-" + [guid]::NewGuid() + ".json")
python -m reporting.host --output $file --interval 3 --samples 12 --container-snapshot
$end = [DateTimeOffset]::UtcNow
python -m reporting --monitor 9 --revision 1 --start $start.ToString("o") --end $end.ToString("o") --route local --evidence-file $file --prometheus
```

Add `--format json` for machine-readable output. Omit `--container-snapshot` to run without Docker access. With no capture, the HTTP report and its denominators remain available. An invalid or unreadable optional capture sets `capture_status=invalid_or_unavailable`. Only use a capture whose host, clock and observation path match the investigation. The file format validates structure and provenance categories. It does not authenticate the operator or a remote host.

## Sources and units

| Component | Measurement and scope |
| --- | --- |
| Host | Formatted Windows CIM total processor utilization (%) and available physical memory (bytes). Class/property identifiers avoid localized display names. |
| Disks | PhysicalDisk `_Total` raw byte deltas per performance-clock second. Average read/write latency in ms per completed operation is `1000 × delta(timer ticks) / frequency / delta(operation count)`. No completed operations yields a missing latency. Windows cache and aggregate disk activity limit application-level attribution. |
| Network | Enumerate physical hardware nonvirtual interfaces. Keep each per-interface received/sent B/s, current link state and negotiated bit/s separate. WSL, Hyper-V virtual switches and Docker bridges do not contribute to physical totals. Interface GUIDs become local pseudonyms. Disconnected adapters may have unavailable capacity. |
| Power | Last 24 hours, up to 64 Kernel-Power 42/107 suspend/resume events, event time converted to UTC. An empty query and an inaccessible event log carry different reasons. Other power modes may have different event coverage. |
| Containers | Optional one-shot CPU (% of one logical CPU) and memory (% of container limit) for the four fixed local Desktop containers. A snapshot has observation-time precision. Host and container percentages have different denominators. The reporter and provider do not need Docker access. |
| Prometheus | Existing scrape targets and datasource. With `--prometheus`, read the current runtime snapshot plus at most four 120-second ranges around the first distinct event times (recent range if no events). Use raw scrape timestamps from range vectors. Completed ranges with zero samples and request failures remain distinguishable. There is no additional continuous host series or dashboard. |

Native CIM and NetAdapter provide the required adapter identity, raw disk timers and Windows event access in a short-lived process. psutil is a useful cross-platform alternative for CPU, memory and byte counters, but would add a dependency and would still need Windows-specific power and adapter classification. A continuously scraped windows_exporter could supply retained history after separate operator approval. [Microsoft WMI counter types](https://learn.microsoft.com/en-us/windows/win32/wmisdk/wmi-performance-counter-types) · [NetAdapter statistics](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterstatistics) · [psutil](https://github.com/giampaolo/psutil) · [windows_exporter](https://github.com/prometheus-community/windows_exporter)

## Data and alignment contract

`monitor-evidence-v1` has a stable ID, allowlisted source and component scope, UTC `event_at` and `observed_at`, metric, numeric value, unit, measured interval in seconds, quality and reason. An instantaneous gauge or event uses interval zero. The sampler timestamps a CIM read on receipt; raw disk timing is independently checked against elapsed wall time. The observation time can be later than an event recovered from a log. Values exist only for valid observations. Zero traffic, no previous counter, no completed I/O, unsupported platform, expired interval and decreased counter are distinct. Rates require two observations of the same component and a valid elapsed interval. No counter delta spans more than the smaller of 60 seconds and twice the requested interval plus four seconds. A new adapter requires a fresh pair. Capture import limits are 4 MiB, 8,192 records and 128 series.

The JSON report adds `correlation` with its own version, host/network summaries, counts, bounded timeline, evidence dictionary and omitted-detail count. Existing top-level claims retain their aggregate references. IDs inside the correlation and narrative sections resolve in `correlation.evidence`. The database snapshot supplies knowledge time for check, prediction and incident observations. Input samples outside the half-open report period or observed after its snapshot are excluded. An event matches the latest preceding sample per series within twice its measured interval, bounded to 5–30 seconds (30 seconds for a scrape). Exact timestamp distances and excluded stale/reset readings are recorded. A newer invalid sample breaks the chain. Gauge maxima describe the report interval only.

HTTP and Shadow events join on exact check identity. Incident overlap is a temporal association. For a sampling gap, only power events and actual scrape observations inside its bounds may describe what was observed inside it. Counts cover the selected checks; details are capped at 128 events and the existing query limits incident detail to 20. Sampling gaps keep their measured duration. Neither an empty slot nor missing Shadow output changes HTTP availability.

## Rule interpretation

| Observation | Candidate and boundary |
| --- | --- |
| A slow success (existing 500 ms cutoff) or failed request plus CPU ≥85% or physical-disk latency ≥20 ms/op | Flag the particular resource for investigation. These are exploratory thresholds. Busy bytes/s alone cannot establish contention, nor identify a download or process. |
| Reported external route with operator-bound physical adapter, traffic ≥80% of matching negotiated directional capacity, and an HTTP symptom | Possible network contention. Specify `--route external --path-adapter nic-<12 hex digits>` only after verifying that route independently. Negotiated capacity is an estimate. Local-stack or unknown routes are ineligible. |
| Target transport failure plus failed independent same-path control | Possible path failure. A successful control favors a target-specific issue. A local Compose success gives no external-path coverage. `isolated-control` and `external-control` have separate scopes. The CLI never probes an external control. |
| Target returned an error status | Possible target or intermediary failure. A simultaneously failed control is counterevidence to a target-only explanation. |
| Gap >120 seconds | Observed sampling interruption. Power events in its bounds support a sleep association; storage, scheduler and worker availability require independent evidence. |
| Anomaly score, slow response, or timeout without discriminating observations | Report insufficient evidence and name the missing control or target logs. |

Multiple candidates can coexist. The JSON includes supporting and contradictory references, time alignment, missing evidence, limitations and suggested checks for each. Exposure of a verifier's ground-truth ledger to the diagnosis would invalidate a controlled comparison; the engine accepts observations, never phase labels.

## Optional language interface

`--mock-provider` retains the earlier priority-only contract. `--mock-explanation` exercises `evidence-explanation-v1`. A local builder derives up to four distinct fact/candidate pairs, sends only enumerated fact categories, qualitative states and ephemeral evidence aliases to the mock, and supplies a closed output schema. Each paragraph chooses a verified claim, its supporting and opposing aliases, an explicit uncertainty and an observation-first or investigation-first presentation. A validator checks the complete set of clauses and citations against the local catalog. It then renders Chinese using deterministic values and diagnostic wording. Missing opposition, invented facts, extra properties, duplicate claims, timeouts and invalid usage receipts trigger the existing bounded fallback. The full deterministic timeline remains available even when the bundle is shortened or has no candidate.

This is controlled-language composition. Free prose from a real model has not been validated. A future adapter can use the same provider timeout, usage, limits and schema, behind explicit data-transfer approval. To admit freer summaries, keep checkable claim type, polarity, evidence aliases, quantities, denominator and uncertainty structured, verify each against the local bundle, and render or discard unverifiable clauses. Evaluate on held-out labeled cases, including conflicting and missing evidence, before publishing model-authored explanations.

## Short controlled acceptance

Run `python -m scripts.verify_multisource` on the authorized Windows Desktop setup with the existing local image. It writes the plan, independent UTC ledger, bounded host capture and reports under a fresh private temporary directory outside Git. The fixture provides a separately recorded HTTP stimulus. The loopback transfer is limited to 8 MiB. Disk I/O uses a new 8 MiB file, eight flushed writes and one bounded read pass, with a 512 MiB free-space guard. Baseline and recovery have five samples each with a one-second pause. The workload has a 180-second deadline check and each Docker operation has a finite timeout. Each load chunk checks API/database health (<750 ms), the latest successful recorded check (<500 ms, age ≤125 s) and recent consumer progress (zero failures, at most one pending check, age ≤125 s). The separate path project uses internal-only networking, a single test client and two local HTTP servers, 0.15 CPU/64 MiB per container, no capabilities, volume, published port or host network change. A successful run removes only the newly created project. A failing path run stops and retains its lab resources for inspection.

In a completed short run, the fixture returned 200 on all five baseline and five recovery requests. Three sustained slow requests remained UP (maximum 405 ms, below the existing cutoff). One approximately 905 ms success entered the anomaly timeline. The intermittent phase returned one 503 in three requests. All eight loopback-phase and eight disk-phase probes succeeded. The target and independent control were both reachable before and after disconnecting only the disposable client. During disconnection both failed from that client while a request inside the target continued to return 200. These measurements validate the isolated path and fixture. No WAN path was exercised and the modest disk/loopback workloads did not demonstrate a causal resource bottleneck.

Deterministic tests cover counter reset, zero, idle disk, long gaps, wrong-route controls, simultaneous CPU/disk/network signals, counterevidence, stale sources, synthetic sleep, duplicate timestamps, references and mock failure. CI also joins an explicitly synthetic power event to a real PostgreSQL fixture's gap. Private host and production observations remain local.
