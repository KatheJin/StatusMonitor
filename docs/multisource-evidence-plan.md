# Task 010B proposal: correlating HTTP, host and network evidence

The deployed Monitor observes the API on the local Compose network. A success there establishes local HTTP reachability from the monitoring container. It does not exercise the public resolver, ISP, external application or an off-host client's path. The current report keeps those unknowns explicit.

## Smallest useful collection

| Source | Proposed signals and interpretation |
| --- | --- |
| Windows host | Begin with short operator-run samples of CPU utilization, available memory, physical-disk read/write bytes per second and I/O latency. Keep the sampled disk class and units. Page cache and queue depth can complicate interpretation. Verify counter names on the localized host. [Microsoft Get-Counter](https://learn.microsoft.com/en-us/powershell/module/microsoft.powershell.diagnostics/get-counter) |
| Network interface | Select the relevant physical adapter, record operational state and the difference in receive/send bytes over measured elapsed time. Separate the Docker/WSL virtual adapters to avoid double counting. Treat a changed adapter or reset counter as a break. Link-up does not prove an external destination is reachable. [Adapter state](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapter) · [Adapter statistics](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterstatistics) |
| Windows sleep | Obtain UTC suspend/resume evidence from the host event log or an operator-generated sleep diagnostics report. During sleep, a local Prometheus and its targets may all stop recording. An unobserved interval alone cannot establish the reason. [Microsoft power diagnostics](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/powercfg-command-line-options) |
| Container resources | Use short operator-run Docker stats snapshots for the selected project and service. Record CPU, memory/limit and network/block I/O deltas. Container memory accounting on Linux differs from the host's physical memory. Keep Docker access out of both the reporter and model interface. [Docker stats](https://docs.docker.com/reference/cli/docker/container/stats/) |
| Retained series | If continuous host collection is approved later, evaluate the standard Windows exporter and only the CPU, memory, disk and network collectors needed. Limit labels and restrict access to the authorized Prometheus peer. Verify collector availability for the pinned version. [Windows exporter collectors](https://github.com/prometheus-community/windows_exporter) |

Reuse the existing Prometheus 15-second scrape and 15-day retention setting. Store UTC event time, observation time, source, unit, scope and sampling interval. For counters, derive rates across valid adjacent samples; keep raw reset markers and missing intervals. For time alignment, start with a one-minute join window and record exact timestamp distance. Do not forward-fill across sleep, link loss or retention expiry. Use a per-series freshness bound (initially two scrape intervals) and measure host/container clock skew before cross-source attribution. Save a private, short aggregate evidence record before source series expire. [Prometheus local storage and retention](https://prometheus.io/docs/prometheus/latest/storage/)

## Controlled experiments after separate approval

Use an isolated project, a synthetic target, an independent UTC event ledger and healthy baseline/recovery periods. Predefine the load ceiling and stop if the original monitoring path slows. No public probe or host service installation is part of Task 010A.

| Hypothesis to test | Manipulation and discriminating observation |
| --- | --- |
| Bandwidth competition | Transfer a bounded test file between two controlled peers across the interface under study. Record achieved bytes/s and compare path-specific latency while disk load is held stable. A same-host bridge transfer cannot validate WAN contention. |
| Disk contention | Use a quota-limited disposable volume for a bounded I/O workload, keeping network traffic nearly constant. Compare disk latency, container block I/O and target HTTP latency. Preserve inconclusive outcomes. |
| External-path loss | Isolate only a disposable client's test route to a controlled remote-side fixture. Keep local HTTP and host sampling running. Compare local success, remote-path failure and adapter state. This demonstrates the selected path only. Any actual external target needs explicit authorization. |
| Target fault | Make only the isolated fixture slow, return 503 or time out. Compare independent local controls and host counters. Align the failing requests with the fixture's independently recorded event times. |
| Host sleep | Use an approved disposable host or an existing recorded sleep event. Correlate host power events, missing local samples and independent peer observations if available. Without independent power or path evidence, retain unknown cause. |

A follow-up report should cite timestamped source observations, express correlations as hypotheses and identify what could distinguish alternatives. Require tested unit conversions, clock-skew handling, missing-source fallback and an unchanged original monitoring stream before adopting continuous collection.
