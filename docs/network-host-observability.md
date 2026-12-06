# Network and host observability

The monitoring Worker records the result of its own HTTP request. An optional observer now measures a fresh request from a named network location. Both observations retain their UTC time, origin and scope. They can disagree, for example when Windows can reach a service that its container cannot. Neither collector changes a CheckResult, Shadow prediction, Incident or recovery decision.

## What the runbooks can measure

| Diagnostic question | Source and measurement | Interpretation and gaps |
| --- | --- | --- |
| Was the host busy during a slow HTTP 200? | Existing host CPU, available memory, total physical disk throughput and latency. Optional selected process CPU (% of one core) and total read/write transfer (B/s). | The process identity covers one PID lifetime. CPU can exceed 100% on several cores. Process transfers include file, device and network I/O. Ownership of physical disk waits remains unknown. |
| Did the disk queue grow? | Optional total physical disk outstanding requests at the sampling instant, plus completed reads/writes over the interval. | A snapshot can miss a short queue. Existing average latency (ms per completed operation) is unavailable during an interval with no completions. |
| Was there pressure on the interface used? | Existing physical NIC bytes/s, capacity and link state. Optional receive/transmit packet discards and errors, totals and rates. Adapter identities are pseudonyms. | A discard is local to that interface. End-to-end packet loss and network queue depth remain unmeasured. Elevated throughput alone establishes traffic, not its application or a slowdown. |
| Which interface did the observer use? | Windows can compare the completed socket's local IP and current best route with the physical hardware interface index. | Requires a unique match. Loopback, WSL/Docker virtual interfaces, multi-route ambiguity, or missing permissions can leave the binding unknown. A later lookup cannot recover past routing changes or establish the original Worker's path. |
| Where did the request fail? | Per-attempt lookup, TCP, TLS, first-byte wait, total elapsed, HTTP status and outcome from a fresh direct HTTP/1.1 HEAD. | A timeout without a completed stage remains a timeout with unknown location. Negative resolver results, connection refusals and certificate rejection have distinct outcomes. HEAD support and intermediary behavior can differ from the Worker's GET. |
| Was the target or a larger path affected? | An explicit target, optional independent control in the same declared zone, optional context path, measured from Windows or a container. | A gateway's HTTP listener only tests that listener. It cannot establish LAN forwarding. Two failing paths still leave shared causes unknown. Operator approval must cover the actual endpoint, viewpoint and purpose. |
| Why is there a sampling gap? | Existing suspend/resume events plus optional Kernel-Power event 41. | Event 41 indicates an unclean restart. Power loss, a crash, a stopped collector and unavailable event logs remain distinct possibilities. A gap does not count as a failed service check. |

Counter decreases invalidate the derived rate for that interval. Long intervals, wall-clock discontinuities, inaccessible processes and PID reuse yield explicit quality states. Each counter preserves its measurement time. The archive reader restricts evidence to the report snapshot and never fills a missing interval. The Windows providers are documented in [Win32_Process](https://learn.microsoft.com/en-us/windows/win32/cimwin32prov/win32-process), [Get-NetAdapterStatistics](https://learn.microsoft.com/en-us/powershell/module/netadapter/get-netadapterstatistics) and [Find-NetRoute](https://learn.microsoft.com/en-us/powershell/module/nettcpip/find-netroute).

## Diagnose a local network symptom from archived observations

From the checkout with the project Python environment active, run this command near the time of the symptom:

```powershell
python -m reporting.local_network --minutes 5
```

The command reads the existing Windows host archive used by `reporting.host_monitor`. It takes one snapshot per source, prints the UTC window and exits. It requires no database login, API service or probe configuration. Use `--lang ja-JP` or `--lang en-US` for Japanese or English text, and `--format json` for the language-independent `local-network-diagnostics-v1` contract. Keep exported reports private.

For a past symptom, supply an ISO 8601 end time with an explicit offset. To inspect an existing authorized observer archive, supply its configured Monitor and revision as well. Example for the disposable lab:

```powershell
python -m reporting.local_network --at 2026-12-04T10:15:00Z --minutes 5 --path-history .\lab-path.db --monitor 1 --revision 1 --format json
```

* The window includes its start and excludes its end. Only measurements observed by the end can enter the report. Choose 1–15 minutes. Each reader has a three-second query deadline and a two-second SQLite lock timeout. If the host archive exceeds the bounded reader's record limit, shorten the window.
* Each physical interface has its own pseudonym, latest reading per counter, source time, quality and evidence ID. A recent measured zero, a counter reset, a stale measurement and an uncollected counter have different meanings. An omitted counter has no observation in the window. The host archive's sample/gap metadata describes the collector's CPU heartbeat.
* Traffic share uses the same interface, direction and timestamp: bytes per second × 8 / nominal bits per second. The report flags 80% or higher when the link is up. Establishing a service impact also requires latency or queue evidence from the relevant path. A disconnected secondary adapter can coexist with a working primary adapter.
* Host readings remain current for 30 seconds relative to the requested end. A path attempt remains current for 120 seconds. Each role retains its outcome counts for the entire selected window. Comparisons additionally require the two latest qualifying results to be within ten seconds of each other. The report shows the vantage, zone and same-attempt DNS, TCP, TLS, first-byte wait and elapsed time when available. An archive containing a Docker-local success only establishes the result for that path. A missing independent control leaves the wider network state unknown.
* A missing default archive or an empty period produces an explicit no-evidence result. An explicitly requested unreadable file, scope mismatch or oversized period exits with code 2 and preserves usable evidence from the other source. Normal reports exit 0 even when a measured path failed. Inputs are trusted local archives. The CLI accepts no probe destinations and starts no collector.

## Run an isolated observer

For a one-click local run and browsable history, see the [active diagnostics Dashboard](active-network-diagnostics.md).

Create a private plan outside the checkout for a disposable service you control. Use the Monitor/revision whose symptoms you intend to compare. The example expects an existing local service that handles HEAD.

```json
{"version":"network-path-v1","monitor":1,"revision":1,"vantage":"windows","endpoints":{"target":{"zone":"loopback","url":"http://127.0.0.1:18080/health"}}}
```

```powershell
$dir = Join-Path $env:LOCALAPPDATA 'StatusMonitor\telemetry'
$plan = Join-Path $dir 'lab-plan.json'
$archive = Join-Path $dir 'lab-path.db'
$preview = python -m reporting.network_path --config $plan --preview | ConvertFrom-Json
# Review the private endpoints before approving this exact plan.
python -m reporting.network_path --config $plan --approve-config $preview.approval --history $archive --interval 60 --cycles 2
```

Preview sends zero requests. The digest binds the complete plan, including destination and vantage. A changed plan needs a new approval and archive. Supported zones are `loopback`, `docker`, `gateway`, `lan` and `external`. Select `vantage: docker` inside Docker. For a default gateway, first verify the current route locally and authorize a specific private address and HTTP service. There is no discovery scan or default external destination. A different control hostname is required. Verify independent operation and shared-path assumptions separately. A completed external-labeled connection to a non-global address is recorded as unknown.

One curl process makes one bounded request per configured endpoint per cycle, with normal certificate validation, direct transport and no redirects or retries. The default wait after a cycle is 60 seconds. The minimum is 15 seconds. Connect timeout is three seconds and the transfer deadline is five. Process-local connection reuse is excluded. DNS results and TLS state can still depend on the OS, resolver or TLS backend. A proxy-dependent application follows a different path. Lookup, connect, handshake and transfer-ready-to-first-byte are intervals from the **same transfer**. First-byte wait includes transfer and server time. A literal IP has no measured lookup and plaintext HTTP has no handshake. Missing milestones are null. Timings do not reconstruct the production GET. See the [curl timing definitions](https://curl.se/docs/manpage.html).

Use `--map-route` on Windows to attempt physical attribution after a completed connection. Only the adapter pseudonym is stored. The archive keeps no URLs, IPs, response bodies or headers. SQLite commits each observation locally. The single writer keeps seven days or 50,000 rows, whichever is reached first. A stopped process leaves an observable absence of samples. Ctrl+C stops the foreground collector. A host history file cannot be repurposed as a path archive.

For a **separate, finite Windows lab capture** with a known process ID, set `$observedPid` to the PID of your own test process and run:

```powershell
python -m reporting.host_monitor --history (Join-Path $dir 'lab-host.db') --interval 5 --samples 6 --process-id $observedPid --network-counters --disk-counters --boot-events
```

All four options are independent. No command line, executable path, names of files being accessed or communication payload is collected. Historical evidence comes from the selected archive. A new capture cannot explain a past event without samples from that time.

## Reporting and dashboard contract

```powershell
python -m reporting --monitor 1 --revision 1 --start 2026-12-04T00:00Z --end 2026-12-04T00:10Z --host-history (Join-Path $dir 'lab-host.db') --path-history $archive --lang en-US --format json
```

Choose the actual time bounds of your local experiment. Repeat `--path-history` for a second vantage, or add `--provider mock --rag` for an offline knowledge-grounded differential. These new observations stay local. Reports support zh-CN, ja-JP and en-US. For physical-interface pressure on the original Monitor, an operator must independently establish that Monitor's route and supply `--route external --path-adapter <verified-pseudonym>`. Discovering the observer's adapter alone is insufficient.

| Field in `monitor-report-v1` | Reader contract |
| --- | --- |
| `scope` | Monitor and recorded revision, UTC inclusive start, exclusive end and snapshot time. The existing scope limit is 31 days. |
| `correlation.path_archives[]` | Optional, up to two distinct vantages. Each `network-path-v1` projection has a load status. Per-role counts use all attempts in that role and time range. An empty count map on a loaded archive means no observed attempts. An unavailable archive has no counts. |
| `endpoints[role].latest`, `attempts[evidence_id]` | Latest in-period observation and bounded event neighborhoods. Values include UTC start/end/observation times, zone, status, outcome, reason, optional adapter and stage times in milliseconds. Missing timing is null. The latest historical outcome is not a live status. |
| `correlation.path_comparisons[]` | A pair of evidence IDs, both observation times, a finding code and observation-only certainty. Target/control comparisons use attempts within ten seconds. Context can show a local success alongside a failed declared external path. |
| `correlation.timeline[]`, `evidence` | The original HTTP event anchors the timeline. Only the latest prior probe within 30 seconds can inform an event. A healthy control supports narrowing the investigation; a failing control weighs against a target-only explanation. Only matching HTTP codes corroborate a specific status failure. Counterevidence stays attached. |
| Local RAG differential | E points to measured facts, H to untested hypotheses and K to a reviewed runbook paragraph. An observer DNS/TCP/TLS failure can select a phase-specific check on the original Worker path. Independent probe results cannot establish its failure phase. |

For Task 013, use a read-only scope-based handler backed by the same report builder. Resolve trusted archive locations server-side from Monitor/revision and vantage. Accept explicit time bounds and language, return the versioned projection and its as-of time, and link evidence IDs from each timeline row. Paginate longer timelines using the timestamp and event ID and expose any existing omission counts. Preserve missing and stale states. A dashboard read must not accept client filesystem paths, run a probe, change a configuration, start a collector or call an external model. The [local dashboard](web-dashboard.md) implements these reads over frozen snapshots and explicit lab archives.

## Reproduce acceptance

The ordinary regression suite uses deterministic fixtures for resets, PID reuse, sampling gaps, time alignment, reference integrity, control evidence, split DNS, route boundaries and HTTP-method disagreement. The original frozen diagnostic and retrieval cases remain unchanged.

```powershell
python -m pytest -q tests/test_network_observability.py
python -m scripts.verify_extended_host
docker build -f deploy/path-observer.Dockerfile -t sm-path-observer:task012 .
$scriptPath = (Resolve-Path scripts/verify_network_observer.py).Path
docker run --rm --network none --dns 127.0.0.1 --read-only --cap-drop ALL --security-opt no-new-privileges --memory 192m --cpus 0.5 --pids-limit 64 --tmpfs /tmp:rw,size=16m --mount "type=bind,source=$scriptPath,target=/opt/observer/verify.py,readonly" --entrypoint python sm-path-observer:task012 /opt/observer/verify.py
$project = 'sm-path-lab-' + [guid]::NewGuid().ToString('N').Substring(0,12)
docker compose -p $project -f deploy/path-lab.compose.yaml up --abort-on-container-exit --exit-code-from probe
docker compose -p $project -f deploy/path-lab.compose.yaml down
```

The first container uses only its own loopback. The second lab uses three unprivileged containers in a new internal network with no published ports or named volumes. It exercises both a target 503 and a closed target port while the independent control remains healthy. If Docker has exhausted its default address pools, select an unused small private subnet after checking Docker IPAM and local routes and supply it in a project-only Compose override. Cleanup applies exclusively to the new project.

The Windows acceptance runs a bounded CPU and temporary-file workload on a dedicated test process. It measures counter availability and archive cost. It does not induce host saturation. The Docker acceptance prints actual classifications, timings, storage growth and a short ABBA comparison of the existing checker on an isolated SQLite fixture with and without overlapping probes. WAN congestion, real carrier loss, network queue occupancy, power loss and the cause of any previous production gap remain unverified.

### Measurements from the isolated acceptance

| Experiment | Observed result |
| --- | --- |
| Windows, five samples per configuration, one-second requested wait after each read | Original collection took 13.75 s, produced 89 records and a 64 KiB archive. With one selected process and the extra counters, it took 15.75 s, produced 200 records and a 128 KiB archive. These times include PowerShell and provider startup. |
| Counter availability | All five queue samples were readable. Four of five process and disk-delta samples had a previous reading. For each NIC discard/error field on two physical adapters, 10/10 totals and 8/10 rates were available. |
| Container, half a CPU and 192 MiB memory limit | Injected 550 ms HTTP 200 delay yielded 551.396 ms from transfer-ready to first byte. Trusted fixture handshake took 5.643 ms. DNS failure, refused connection, TLS validation failure, HTTP 503 and timeout each had its own outcome. |
| Local path archive | 12 observations used 28 KiB. Mean fresh loopback probe plus commit was 33.35 ms over 11 further observations, with 14.02 ms of curl child CPU per attempt. Python peak RSS was 41,176 KiB. A separate 1,024-row synthetic sizing run grew by 428 bytes per row after closing the archive. Live WAL and the host archive have different costs. |
| Original checker plus SQLite, 12 requests per arm | p50/p95 were 82.34/97.91 ms alone and 80.14/103.85 ms with overlapping probes. The small sample and shared CPU limit do not establish a production overhead bound. |

These measurements describe this machine and these workloads. Two endpoint names in a local lab demonstrate selective failure. Testing an independent WAN path or diagnosing real packet loss requires an authorized external control and new observations.

## Production change proposal

Leave the running collectors on their current settings. To enable more evidence, first approve each endpoint and its owner, purpose, vantage, zone, method, cadence, time limit and independent control. Review the private plan digest and storage location. For host collection, agree on the PID lifetime and optional counters. At a separately approved handover stop the existing host writer, preserve its archive and start exactly one replacement. Start with a bounded run, observe sample age, archive growth and core check timing, then decide whether to continue. Stop the optional observer or revert host arguments if coverage or core timing degrades. No database migration or monitoring-Worker restart is required.
