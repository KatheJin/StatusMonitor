# Active local network diagnostics

Open the dedicated development Dashboard. It opens **Network diagnostics** by default. Review the scope beside **Start test**, then click once. A basic run reads device and interface counters, the default route and VPN/proxy settings, then performs only the checks authorized by the startup profile. **Inspect settings only** in lab mode reads connection metadata without sending probes. A saved report shows a plain-language conclusion and next check first. Expand individual stages for timings, proxy flags and missing measurements. Older runs retain their original evidence. Changing language, refreshing or choosing a previous run does not repeat its tests.

## Start the development Dashboard

From the checkout, with the project Python environment active and the frontend dependencies installed:

```powershell
npm.cmd --prefix web run build:network
python -m dashboard --port 8770 --network-mode lab
```

Visit [the local diagnostics page](http://127.0.0.1:8770/#netRun). Stop the development server with Ctrl+C. Its assets live in `web/dist-network`; the existing Dashboards use their own build. The diagnostics process has no dependency on PostgreSQL, Docker, a collector or an LLM account. The other pages in this development instance use the existing demo workspace.

### Optional read-only MCP client

An operator can share individual saved reports with an MCP client while 8770 is running or stopped. In **Raw measurement record**, copy the selected report's top-level `id`. Choose the history directory used for that run. The client launches a separate Python process over stdin/stdout. The normal installation and 8770 do not load the SDK. No additional listener, account, model key or scheduled job is needed.

For this developer release, create a separate Python 3.12 environment and install the pinned official SDK and project dependencies once:

```powershell
py -3.12 -m venv C:\Tools\StatusMonitor-MCP
C:\Tools\StatusMonitor-MCP\Scripts\python.exe -m pip install -r C:\GitHub\StatusMonitor\requirements-mcp.txt
```

Example for a client with an `mcpServers` configuration. Replace the example directory and synthetic run ID with the network diagnostics directory and IDs you explicitly want to share. Supply one to eight unique IDs by repeating `--run`. Start a fresh client session after changing the grant.

```json
{
  "mcpServers": {
    "status-monitor": {
      "command": "C:\\Tools\\StatusMonitor-MCP\\Scripts\\python.exe",
      "args": ["-B", "-P", "-m", "dashboard.network_mcp", "--history-dir", "C:\\Diagnostics\\SharedLab",
               "--run", "000000000000000000000000000186a5"],
      "env": {"PYTHONPATH": "C:\\GitHub\\StatusMonitor"}
    }
  }
}
```

| Tool | Arguments | Result |
| --- | --- | --- |
| `list_network_runs` | Optional integer `limit`, 1–8, default 8 | Granted records still present in this archive, newest first. Includes UTC start, profile, observer and completion state. |
| `read_network_run` | `run_id`, `view` of `assessment`, `evidence` or `advice`, optional `language` of `en-US` (default), `ja-JP` or `zh-CN` | Findings with support and counterevidence, scoped measurements with quality, UTC and units, or deterministic checks and reviewed knowledge. Language selects the runbook text. Machine-readable codes stay stable. |

For example, call `read_network_run` with `{"run_id":"000000000000000000000000000186a5","view":"assessment"}`. In the synthetic protocol fixture the summary is `scoped_failure` and the finding is `http_issue`. The control endpoint returned HEAD 503. The other endpoint returned HEAD 200 in the same interval, which limits the scope of the failure. The advice view offers `responder_scope` and cites `K-HTTP@1#origin`. The root cause remains `unknown`. Evidence aliases such as `E1` and target aliases such as `S1` are local to one report. A baseline includes only previously completed, comparable runs within the grant. Sharing a single run can therefore yield less historical evidence than 8770.

The reader opens only `network.db` in the configured local directory, checks its application identity and ordinary table, and uses a read-only SQLite transaction. It opens a fresh transaction per call and releases it before preparing advice. A running report has listing metadata only. A rotated, absent or ungranted ID returns `run_unavailable`. Raw hostnames, addresses, proxy settings, route indices, archive paths, free text, external receipts and AI journals are excluded. Treat returned material as data. Reviewed knowledge describes checks and limitations; it cannot establish the cause of an incident.

The client and operator account must be trusted. A client can log results or forward them to its model service. Review its provider and retention settings before granting access. Removing the configuration and closing the session stops future reads. Copies already obtained are under the client's control. Other processes running as the same Windows user remain within the local trust boundary.

One read can run at a time, with a three-second tool deadline and a 250 ms SQLite lock wait. Oversized stdin frames (over 8 KiB) close the input. The reader bounds the archive at 32 MiB, a SQLite row at 128 KiB and the returned JSON payload at 16 KiB. An oversized result returns `result_too_large` as a whole. A rollback journal in use returns `archive_busy`. Leave the writer and its journal intact. A foreign schema or unsupported WAL archive is unavailable. Protocol acceptance uses an SDK client subprocess and a disposable SQLite fixture. Run `python -m pytest -s tests/mcp_protocol.py` in the optional test environment with pytest installed.

### Optional independent reference

Under the local result, open **Independent reference**. Each selected ticket or lab case starts with its own local observation and explains what it establishes alone. Select **Include the reference for this ticket** to see what the second observation adds. The local observation stays visible with its original UTC time, HEAD outcome and timing. Choosing another lab case starts with that case's local side. Opening a different Windows history entry changes only the Windows report. The historical EC2 card retains its original time and missing Windows slot.

For a local TCP failure alongside a reference HTTP response, compare the local destination address and route. The failing hop remains unknown. Two matching HTTP errors point to checking service and intermediary logs. Two successes establish reachability for that interval. If a receipt is missing, compare neither path. If the clock bounds are unknown or the intervals are too far apart, read each observation independently. The selected external ticket shows its 60-second validity interval. Expiry prevents another dispatch and still permits reading a valid saved pair. Consult the original dispatch record for an unanswered slot.

The collapsed reference panel reads sanitized evidence loaded once at startup. A normal Windows run always has its own history and no cloud dispatch. The web process does not use an AWS client. Only the operator can select local files at startup. The browser cannot submit a path, URL, ticket or credential. A missing or invalid configured archive makes that source unavailable and leaves local tests usable. Browser refresh reads the loaded snapshot; restart **only the development Dashboard** to import new files.

* **Historical EC2.** Optionally pass `--network-pilot-dir "$privateTrial"` to load the seven retained [pilot files](remote-observer-pilot.md). The card identifies the observation time, HTTP result, duration, unknown clock bound and missing Windows slot. The local run selector never changes its identity.
* **Selected external ticket.** Optionally pass `--network-pair "$preparedTrial" "$approvedPolicy"` to read an owner-private PR #38 preparation with the original digest, parameter envelope and one-shot intent per supplied receipt. The remote result must match the archived successful SSM invocation. Supply only trusted dispatch records; matching files do not authenticate who acquired them. A missing side stays missing. A selected ticket identifies its **own** two slots even when viewed later. It cannot join a receipt to a current 8770 run. The present external policy requires null clock bounds. Two valid receipts can therefore yield `clock_unverified`. This path has offline fixture acceptance only.
* **Isolated comparison.** To save a fresh lab run, run `python -m scripts.verify_remote_observer --export "$newLabFile"` with the existing test image. Use a **new file** outside Git. Restart the development Dashboard with `--network-study "$newLabFile"`. Each case is checked against the repository lab catalog and the existing ticket, receipt and time alignment contract. Both lab nodes share one host clock. The last example intentionally withholds the reference receipt from the healthy case. It is a view of the same event.

| Isolated case | A · Local evidence | B · With the same-ticket reference | What the reference adds |
| --- | --- | --- | --- |
| Split path | TCP connection failed | Reference received HTTP 200 | The target answered elsewhere during the aligned interval; check path differences. |
| Target returns 503 | HTTP 503 | Both received 503 | Confirms a symptom shared by two paths. Application internals remain unknown. |
| Healthy | HTTP 200 | Both received 200 | Adds a second vantage; little changes in the immediate next check. |
| Slow response | HTTP 200 after roughly 550 ms | Both saw a similar delay | The delay was visible at both nodes. |
| Timeout | No completed HTTP response | Both timed out | A shared symptom has several possible causes. |
| Reference withheld | HTTP 200 | Reference absent | No additional diagnostic information. |

These are real HTTP transfers in two internal Docker networks and one deliberately omitted receipt. Their results do not measure real WAN diagnosis accuracy. [Local report screenshot (synthetic DNS case)](images/dashboard/local-network-workflow.png) · [Reference panel (measured lab paths)](images/dashboard/local-network-reference-lab.png)

### Profiles and traffic

Only the operator starting the process can choose a profile. Opening a historic report preserves that run's profile and vantage. All profiles require one local button press per run.

| Profile | Echo destination | Lookup and service requests |
| --- | --- | --- |
| `lab` | 127.0.0.1 on Windows | Two separately bound ephemeral HTTP services owned by this run. One HEAD to each numeric loopback address. OS DNS and TLS are unmeasured. |
| `gateway` | The unique active RFC 1918 IPv4 default next hop on Windows | Same two loopback HTTP services. This profile lets the operator check the local gateway without testing public endpoints. |
| `internet-once` | Same private gateway rule | One IPv4 OS resolver operation each for `one.one.one.one.` and `dns.google.`. For each eligible answer, send one HTTPS HEAD to `/` on port 443, using the first public unicast IPv4 answer, certificate verification and the original TLS/HTTP hostname. One run per explicit launch. |
| `vpn-once` | None | Same two names and HEAD budget. Requires an explicit active Windows tunnel interface index. Each selected public IPv4 must pass a fresh route and source check immediately before its HEAD. |
| `path-once` | None | One HEAD per fixed public hostname per selected path. Only paths explicitly enabled at startup appear in the browser. One submission per launch. |

### Choose a path on 8770

#### Windows acceptance and the next VPN trial

The December 8, 2026 ordinary-network history contains one completed internet run with seven stages and two HTTP 200 responses in 16.532 s. Three gateway Echo requests received three replies (median 2 ms). Timings below are milliseconds. The OS lookup was timed separately from the HTTPS transfer.

| Target | OS DNS | TCP | TLS | First-byte wait | HTTPS total |
| --- | ---: | ---: | ---: | ---: | ---: |
| one.one.one.one | 24.167 | 9.833 | 124.371 | 51.289 | 186.554 |
| dns.google | 21.287 | 7.892 | 54.695 | 9.318 | 72.242 |

The operator reported ExpressVPN was off for this run. The original stages did not retain the selected DNS answer or a destination route. The operator's separate VPN on/off comparison found the same default interface in both cases. With the VPN on, routes to two numeric test addresses and three resolver addresses selected a tunnel. Three other resolver routes were unknown. Split tunneling was reported off and the connected kill switch on. These are configuration and route observations. The saved HTTP responses establish reachability from the ordinary-network observer at the time of the run. The older records cannot establish the actual VPN path of an HTTPS request or DNS query.

For a **separately authorized VPN trial**, check the VPN client is connected, its DNS protection and Network Lock cover this process and the system resolver, and split tunneling is off. Use the following read-only inventory to identify the current active tunnel index. An interface index can change. If DNS protection or the intended tunnel remains uncertain, leave the active test unstarted.

```powershell
python -m reporting.paired_preflight inspect --path system
```

After approval, stop only the 8770 development server from its own console, then run from the checkout with the project Python environment active:

```powershell
npm.cmd --prefix web run build:network
$vpnIndex = [int](Read-Host 'Verified current VPN interface index')
python -m dashboard --port 8770 --network-mode vpn-once --vpn-interface-index $vpnIndex
```

Review the displayed scope, then press **Start test** once. This permits at most one OS IPv4 lookup and one HTTPS HEAD per fixed hostname, zero gateway Echo, redirects or retries. Each target can see the connection's egress address and HEAD request. The OS or VPN resolver can see its hostname. Resolver cache hits and OS-generated DNS packets need not correspond one-to-one to the two lookup calls.

The DNS stage retains the selected public IPv4. For each actual address Windows supplies its selected route and source. The VPN gate requires the expected active virtual tunnel, a single preferred IPv4 source on it, and no competing connected weak-host sender. curl pins that destination and binds that source, with ordinary hostname and certificate checks. A missing or mismatched route skips HTTPS for that target. Binding failure ends the attempt. Read the stage details for the route check time, selected interface, socket peer/source matches and HTTP outcome. Ordinary internet mode records a route lookup without requiring a VPN. A route lookup observes one routing decision in time. Socket addresses do not trace the packet path, and neither observation measures DNS egress or proves absence of DNS leaks. The other target is checked independently.

In **Test path**, choose **Inspect settings only** to read connection metadata without sending probes. **OS route**, **HTTP proxy tunnel** and **SOCKS5** in lab mode address the same disposable service. **Compare approved paths** runs the selected comparison in a fixed order (OS route first if enabled). Each path has its own outcome. A failed proxy attempt cannot trigger a direct connection. Standard staged tests and saved reports from earlier versions remain available.

**What can be established.** Windows reports the current user's manual proxy, PAC and auto-detect flags, WinHTTP default configuration, the current preferred IPv4 default route, connected native VPN profile count and candidate tunnel interface indices/link states. The collector never follows a PAC URL, inspects subscriptions, enumerates credentials or probes discovered listeners. A missing API/provider result stays unknown. Third-party policy, browser extensions, PAC decisions, split tunnels and destination-specific routes can differ. A profile, interface or listener alone cannot identify an application's path. [Windows per-user settings](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpgetieproxyconfigforcurrentuser) · [WinHTTP default configuration](https://learn.microsoft.com/en-us/windows/win32/api/winhttp/nf-winhttp-winhttpgetdefaultproxyconfiguration)

| Path | Target resolution | What the measurements establish |
| --- | --- | --- |
| OS route | Numeric loopback in the lab. For public targets, one OS IPv4 lookup per name followed by a pinned eligible IPv4 connection. | curl uses no application proxy or PAC. OS routing and VPN policy still apply. |
| HTTP proxy | HTTP CONNECT carries the target name to the approved loopback proxy. | On a successful transfer, the connected peer address **and port** matched the approved endpoint and CONNECT succeeded. |
| SOCKS5 | SOCKS5 hostname mode (`socks5h`) sends the name to the approved proxy. | A successful transfer matched the specified TCP peer. The proxy's resolver, upstream IP, egress and internal timings remain unknown. |

The isolated proxies accept a single connection for one owned target. Both map the lab name `fixture.invalid` to its ephemeral local service. For proxied measurements the report publishes total duration; target DNS/TCP/TLS phase durations are unknown. A refused local port, rejected HTTP tunnel, unsuccessful SOCKS negotiation, timeout, TLS error and missing tool/peer evidence have distinct meanings. A timeout does not locate the failing hop. Certificate verification remains enabled. [curl proxy and resolver options](https://curl.se/docs/manpage.html)

**Proposed first public trial, requiring separate authorization.** Confirm one numeric unauthenticated loopback proxy endpoint and its protocol with the operator. For example, in a dedicated development launch after approval:

```powershell
$proxyPort = Read-Host 'Approved local HTTP CONNECT port'
python -m dashboard --port 8770 --network-mode path-once --network-proxy "http://127.0.0.1:$proxyPort"
```

For SOCKS5 use `socks5h://127.0.0.1:PORT`. Select the single approved path and press **Start test** once. Budget: zero Echo, zero local target lookups, up to two proxy connections and two HTTPS HEAD requests (one each to `one.one.one.one:443/` and `dns.google:443/`), 3 s connection timeout and 5 s transfer limit per target. No automatic retry, redirect or response-body download. The proxy receives the requested hostname and port, determines the upstream address and can see connection metadata. Each target can observe the proxy's egress IP and ordinary HTTPS HEAD request. Proxy-side wire queries, certificate infrastructure and upstream policy are outside the observer's control. Requiring verified public IPv4 pinning is incompatible with delegated DNS; in that case leave this trial disabled.

Proxy-only startup denies direct mode, arbitrary browser addresses and a second start. A direct comparison requires separate operator authorization and the additional `--allow-system-path` startup switch. Enabling two paths makes the explicit comparison budget four HEAD attempts; three paths makes it six. Restore `--network-mode lab` after a public trial.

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

#### Reading the diagnostic assessment

The optional [network investigation panel](network-advice.md) compares the saved evidence with local runbooks and can exercise an offline, item-validated model simulation.

Open a saved run on 8770. The assessment gives a conclusion, the affected target, the next check and the limits of the observation. Expand **Reasoning and evidence** to see candidate explanations, controls that responded, rule identifiers, UTC timestamps, measurement quality and units. Switching language and reading history are local operations. The ordinary-network response, a lab fixture and synthetic acceptance data carry different provenance. The independent reference panel retains the identity and time of each optional ticket.

![Synthetic browser acceptance showing a 503 response and an independent latency change](images/dashboard/network-assessment-synthetic.png)

The read-only `network-run` response includes a versioned `network-assessment-v1` projection when a run finishes or is interrupted. The standalone Python entry point is `reporting.network_assessment.assess(run, history)`. Only completed earlier observations may contribute to a baseline. Each finding contains a rule, candidate explanation, suggested check, supporting IDs and any contrary evidence. Its IDs resolve to the returned evidence catalog; their prefixes identify the original run and stage. A historical reference resolves in the cited earlier run. `root_cause` remains unknown. The engine never dispatches a request or changes an archived stage.

| Observation | How to interpret it |
| --- | --- |
| TCP failure, TLS failure, HTTP error or deadline exceeded | The recorded phase narrows the next check. An HTTP status can originate at an intermediary. A timeout alone cannot identify the failed hop. |
| A successful control beside a failure | Restricts the scope of a broader outage explanation when the observations share a target or path within 90 seconds. A target failing across paths and two targets failing on one path are distinct comparisons. |
| Missing or conflicting evidence | A skipped VPN request, a failed proxy and conflicting DNS/HTTP evidence retain separate outcomes. No response to gateway Echo can reflect ICMP filtering. |
| Host and adapter readings | CPU ≥85%, disk latency ≥20 ms/op or available memory ≤512 MiB prompts inspection. A single reading measures local conditions. A separate or unmapped adapter signal stays contextual. Missing, stale and reset counters cannot trigger resource findings. |
| Historical or independent remote receipt | Remains available under its own ticket. A standalone local run has no matching remote slot. It cannot acquire one through a similar timestamp. |

**Historical latency** uses successful HEAD transfers with the same observer, profile, path, target, zone and response status. For direct public comparisons, the selected destination/interface and pin evidence must also match. VPN observations require matching source-bind evidence. Proxy comparisons require the same configured endpoint and a verified proxy peer; the proxy's upstream route remains unknown. A local interface index or address cannot identify an ISP or certify a stable WAN route.

The SQLite archive retains up to 20 runs. The reader uses one transaction and at most 19 earlier completed runs within 30 days. Each eligible transfer must finish before the selected run begins. One earlier run contributes at most one value per series. Five distinct comparable samples are required to publish the median and median absolute deviation (MAD). A current total strictly greater than `median + max(3 × MAD, 0.5 × median, 50 ms)` prompts phase comparison. Sample count, time bounds and supporting IDs accompany each estimate. The floor limits jitter around small values. This engineering threshold has no calibrated probability or bandwidth interpretation. With so few retained runs, tail percentiles are unstable. Rotating out older records can reduce coverage when rereading a report.

In the December 8 ordinary-network replay both targets responded, the gateway replied and the detached adapter did not match the default route. Neither target had sufficient comparable history. The synthetic screenshot instead contains five comparison samples, a slow successful transfer and a 503 from the other endpoint. The no-egress CI job separately checks the engine against real loopback HTTP, DNS, TCP and TLS outcomes.

The browser suite exercises real loopback HEAD requests, progress, persisted history and language switching. Python tests cover a closed loopback port, local 503, echo result categories, missing counters, pinned-public policy with a mock transfer, submission limits and crash recovery. The no-egress Linux CI container exercises an actual unavailable resolver, connection refusal, TLS verification failure, trusted fixture handshake and HTTP phases. Lab acceptance does not establish WAN availability or internet bandwidth.

The [example screen](images/dashboard/active-network-synthetic.png) uses a synthetic DNS failure and healthy control. To test while the production Dashboard uses an older build, build `web/dist-network` and set `DASHBOARD_TEST_DEV_ASSETS=1` before running the Playwright suite.

**Remote observer contract.** Path runs identify `observer-path-v1` in the environment stage. The run supplies the observation location and run ID. Each path stage has a stable evidence ID; each target observation carries target alias, scope, path, HEAD method, UTC start/end, DNS responsibility and result, HTTP status, measurement quality, millisecond timings and (where measured) proxy-peer verification. Null timings remain unknown. The summary compares outcomes for each target separately. Equivalent responses cannot establish equal performance or identical egress. Comparisons are sequential, so conditions can change between observations.

The [remote observer](remote-observer.md) wraps this evidence with a bounded ticket, independent observer identity, target catalog digest and clock uncertainty. Paired transfers have been tested in the local lab. A [real EC2-only pilot](remote-observer-pilot.md) produced one observed HEAD response. Windows VPN/proxy and real paired-path acceptance remain pending.
