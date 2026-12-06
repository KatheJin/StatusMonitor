# Active local network diagnostics

Open **Network diagnostics** in the dedicated development Dashboard and choose **Start test**. The server saves the observed stages as they finish. Select a previous run to read its measurements, evidence IDs, next check and one-sentence conclusion. Changing the language or refreshing the page reads the same run. Loading the page never starts a test.

## Start the development Dashboard

From the checkout, with the project Python environment active and the frontend dependencies installed:

```powershell
npm.cmd --prefix web run build:network
python -m dashboard --port 8770 --network-mode lab
```

Visit [the local diagnostics page](http://127.0.0.1:8770/#netRun). Stop the development server with Ctrl+C. Its assets live in `web/dist-network`; the existing Dashboards use their own build. The diagnostics process has no dependency on PostgreSQL, Docker, a collector or an LLM account. The other pages in this development instance use the existing demo workspace.

### Profiles and traffic

Only the operator starting the process can choose a profile. Opening a historic report preserves that run's profile and vantage. All profiles require one local button press per run.

| Profile | Echo destination | Lookup and service requests |
| --- | --- | --- |
| `lab` | 127.0.0.1 on Windows | Two separately bound ephemeral HTTP services owned by this run. One HEAD to each numeric loopback address. OS DNS and TLS are unmeasured. |
| `gateway` | The unique active RFC 1918 IPv4 default next hop on Windows | Same two loopback HTTP services. This profile lets the operator check the local gateway without testing public endpoints. |
| `internet-once` | Same private gateway rule | One IPv4 OS resolver operation each for `one.one.one.one.` and `dns.google.`. For each eligible answer, send one HTTPS HEAD to `/` on port 443, using the first public unicast IPv4 answer, certificate verification and the original TLS/HTTP hostname. One run per explicit launch. |

For a live trial, obtain separate authorization for the exact profile, host, destinations and one run before launching `--network-mode internet-once`. A missing or out-of-scope resolver answer skips that HTTPS request. Targets, ports, DNS servers, proxies and command arguments cannot be supplied in browser requests. The diagnostic client does not follow redirects, send cookies, upload content, download a test file or change network settings. DNS operators can observe the names, and HTTPS endpoints can observe the source public IP, handshake, hostname, method, path and ordinary curl headers. The configured OS resolver can use caches or perform implementation-dependent wire transactions; OS certificate validation can involve its own trust infrastructure.

### What the measurements mean

* **Device resources.** Reuses the existing host collector's two bounded Windows samples, counter conversion and per-physical-interface projection. CPU, available memory, disk throughput and completed-operation latency have individual timestamps, units and quality. A reset, missing read or interval with no completed I/O can leave a rate or latency unknown. Nominal link speed is the adapter's negotiated link capacity. Internet throughput remains unmeasured.
* **Route.** Reads connected IPv4 default routes from the active Windows routing table and selects the lowest combined route/interface metric. Ties remain ambiguous. The interface index and, when available, the physical adapter pseudonym identify the observation. More-specific routes, VPN policy and later route changes can select a different path to a given destination. No routing-table entries are changed. [Windows route query](https://learn.microsoft.com/en-us/powershell/module/nettcpip/get-netroute)
* **Echo.** At most three 32-byte echo payloads, 800 ms timeout each, in sequence. Counts distinguish replies, timeouts, explicit unreachable responses and unavailable attempts. RTT is the median of replies only. The non-reply percentage uses three known outcomes as its denominator. With a local execution error that percentage is unknown. Filtering, rate limits and the small sample limit the interpretation. [Windows ICMP statuses](https://learn.microsoft.com/en-us/dotnet/api/system.net.networkinformation.ipstatus)
* **DNS, TCP, TLS and HTTP.** An OS lookup runs in a child process capped at four seconds. The subsequent direct HEAD has a three-second connection deadline and five-second transfer deadline. The pinned public request bypasses proxy environment settings and curl's DNS lookup. Its TCP, TLS, first-byte and total timing come from that one fresh transfer. DNS duration is separate; cached answers can be fast. The existing HTTP Checker's 2xx/3xx success rule applies to completed HTTP outcomes. The regular Worker still measures its own GET. [curl address pinning](https://curl.se/docs/manpage.html#--resolve)
* **Comparison.** Target and control are measured sequentially from the same observer. Local fixtures share one host. Success on one path narrows a follow-up investigation; it cannot prove the cause of another path's failure. Public reference sites can redirect, rate-limit or decline HEAD at their discretion.

### Storage, boundaries and recovery

The local API uses `active-network-v1`. An immutable run ID, profile and observer identify the run; stage evidence uses `run-id/stage`, UTC observation times, units, source scopes, sanitized outcomes and nullable measurements. The target/control observations include their separate start and end times. A partial run keeps its observations.

The private owner-only SQLite directory defaults to `%LOCALAPPDATA%\StatusMonitor-network-diagnostics` on Windows. Use `--network-state` for a dedicated local directory outside Git. Keep the directory private: real observations can include the LAN gateway address, timestamps and device metrics. The history retains the newest 20 runs. A single writer owns it. Another start during a run or within 60 seconds of its start is rejected. The cooldown persists across a restart. A hard exit leaves an interrupted record on next startup; no request is replayed. Retry a failed history read before deliberately starting another run.

The Dashboard binds to loopback and checks the remote address, Host, Origin and the browser client header. A start requires an empty same-origin POST with a separate action header. Reads never initiate traffic. The formal Dashboards and their snapshot publisher have no active test service. Fixture listeners accept one connection at a time and exist only during a lab/gateway run. Each expensive operation has a subprocess timeout. A full resource sample can take longer than the HTTP probes, particularly when Windows providers are cold.

A 90-second elapsed-time and wall-clock budget prevents a resumed host from starting another stage using an old route or resolver observation. In one Windows lab measurement the run completed in 16.48 seconds. Windows Job Object accounting measured 16.66 CPU-seconds across the Python process and its children, including PowerShell. Python alone consumed 0.44 CPU-seconds. The first SQLite file used 20,480 bytes with 6,991 bytes of serialized stage evidence. These are single-run observations; the file grows in pages and CPU-seconds can exceed wall time on multiple cores.

### Acceptance and remote observer boundary

The browser suite exercises real loopback HEAD requests, progress, persisted history and language switching. Python tests cover a closed loopback port, local 503, echo result categories, missing counters, pinned-public policy with a mock transfer, submission limits and crash recovery. The no-egress Linux CI container exercises an actual unavailable resolver, connection refusal, TLS verification failure, trusted fixture handshake and HTTP phases. Lab acceptance does not establish WAN availability or internet bandwidth.

The [example screen](images/dashboard/active-network-synthetic.png) uses a synthetic DNS failure and healthy control. To test while the production Dashboard uses an older build, build `web/dist-network` and set `DASHBOARD_TEST_DEV_ASSETS=1` before running the Playwright suite.

A later AWS observer can publish the same versioned stage records with its own authenticated observer ID, approved target IDs, path type, clock quality and independent request budget. Compare two vantages for the same target and overlapping UTC interval, keeping each one's missing evidence. VPN, proxy or VPS routing requires explicit path identity and authorization before collecting or comparing it. This release has no remote executor, inbound agent or AWS infrastructure.
