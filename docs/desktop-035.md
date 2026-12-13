# Desktop 0.3.5 RC · Task 022A-5

**Subsequent operator results.** [Task 022B](beta-checklist.md#operator-evidence) records the completed 0.3.5 Windows trial. The open items below describe the earlier engineering checkpoints.

Base 66dc273, PR #60. The operator confirmed 0.3.4 upgrade, saved history, public check, retrieval, actual provider response and safe fallback. The operator also confirmed real Codex access to two authorized reports, comparison and live revocation after removing leading whitespace from an argument. No MCP or launch contract changes. No permission for public distribution.

## Component map

| Existing capability | Desktop decision |
| --- | --- |
| reporting.host_monitor streams PowerShell batches, host_history persists signals with retention | Keep counter reset and timing semantics from reporting.host. Use GetSystemTimes, GlobalMemoryStatusEx, English PDH counters and GetIfTable2 directly inside the window job. No exporter, system log access, process enumeration or service. |
| HTTP Worker and Shadow Worker | Their scheduled PostgreSQL records, source and revision filtering and http-checks-v1 success latency, short-window delta and failure/5xx/timeout fractions do not match this cadence, HEAD targets or host counters. Do not run the model or write training data. |
| Dashboard timeline and reporting.correlation | Reuse the separation of observation and event, adjacent windows and missing intervals. No connection to either development Dashboard. |
| active_network, network_path and network_assessment | Reuse Winsock lookup, public address checks, pinned direct curl HEAD with no redirects, stage timings, median/MAD limits and pressure thresholds. A single echo is separately budgeted. |
| Existing network runs, RAG, sender, installer | Keep the original database, grants, key and single-use journal separate. No automatic sharing or dispatch. |

## A · Acquisition checkpoint

Monitoring is off on each launch. One manually started series runs on a daemon thread in the existing desktop engine. Closing stdin cancels it and the native job terminates remaining child processes. On the next launch an unfinished row becomes interrupted. No replay. The desktop private Monitoring/series.db uses a distinct application ID, foreign keys, secure deletion, seven-day expiry on open and writes, 75,000 rows, 512 sessions and a 96 MiB database ceiling. Allow extra space for temporary rollback journals. Explicit clear while stopped removes only series and compacts this database. The existing logical backup covers one-shot history, language and inert accounting, not monitoring, keys or grants. Keep private data on uninstall to preserve monitoring.

Each public round authorizes one system A lookup, one echo and at most one HEAD on the same approved site. Resolver caches and transport packets are not individual application requests. Budget reservations precede each attempt. Duration limits dispatch, outstanding bounded work can finish later. The active default route must be physical and match the destination. Ambiguous routes, explicit proxy/PAC, unsafe addresses, route changes and suspend events withhold further active work. Auto-discovery is not executed. This direct path cannot establish which path a browser or split tunnel used. Gateway scope uses a private IPv4 next hop only. Local simulation uses numeric loopback. Gaps do not create failures. Missing counters stay null, including latency without disk operations.

Local disposable tests passed 12 cases. Windows sandbox, 60.06 s loopback, six samples, six HTTP 200, no confirmed Echo replies, no external requests, 12 reserved operations. Python process CPU 0.219 s (0.36% of one core), peak working set 37,314,560 bytes, file grew 8,192 bytes to 36,864 bytes. CPU and interface rates 5/6, memory 6/6. PDH counters unavailable in this sandbox. This measures the sampler process with the fixture, excluding WebView and child curl CPU. No long-duration claim.

## B · Timeline checkpoint

Choose Monitoring from the sidebar or the test page. The offline check runs for 60 seconds (six rounds by default). A website requires its own approval. Choose a session, its trailing 15 minutes, hour, day or an intersecting local-time incident window. Coverage uses the selected portion of that session. No unobserved time is classified as downtime. Each chart shows up to 240 time buckets. Statistics and anomaly intervals use raw data. A gap breaks a run of consecutive RTT pairs. Echo jitter here is the median absolute change between adjacent answered samples. Unknown ICMP results do not enter the unanswered denominator.

Only earlier successful requests matching target, cadence and the path fingerprint can form a baseline. Require five, keep the most recent 120, and use the network assessment median/MAD threshold. Two events in the same sample are a temporal association only. Adjacent windows use up to five minutes on each side. A short trial cannot establish long-term reliability.

Fourteen isolated tests passed, including missing ICMP, aligned host pressure, HTTP 503, earlier-only baseline, timing gaps and before/after comparisons. Desktop TypeScript checked locally. The separate existing mock sender test hit a Windows sandbox ACL restriction creating its temporary journal. Keep the full CI case and its private-root guard.

## C · Evidence and report checkpoint

The earlier trial established rejection, not a specific validator code. The v2 wire schema could legally separate a finding from the first plan or repeat an alias. V3 binds an investigation option and optional follow-up to the same finding. Each ordered reference role has a single exact encoding. The model writes an observation including counterevidence, a comparison and a limitation in the selected language and orders the latter two. Local parsing checks each clause, the joined paragraph, relationships, values, evidence and knowledge digests. This remains constrained generation, not arbitrary prose. Static failure codes provide feedback without storing rejected text. Existing validated plan/paragraph shapes still pass the original local checks.

Selected, settled monitoring intervals are rebuilt from local observations on preview, approval and dispatch. The request contains aggregate counts, minimized representative observations and relevant knowledge, never the session ID, address, URL, raw interface list or timestamps. A selected interval can have more anomalies than the focused model explanation. Consult the local timeline for all categories. A changed selection or changed evidence needs a new preview. No new model, credentials, MCP scope or training data. No evidence of improved accuracy or real paid v3 acceptance.

Local targeted tests passed 44 cases including synthetic multilingual compositions and forged fields. Two journal integration cases require the isolated runner as noted above. TypeScript and a desktop bundle built locally.

## D · Distribution checkpoint

The hosted workflow measures a separate loopback process and captures desktop-monitoring.png on the extracted portable app and desktop-installed-monitoring.png after installation. It checks abrupt shutdown, process identity, stopped or interrupted state and no restart, a separate manual stop, original installer upgrade when available (verify the SHA and record the actual input), rollback, retained data and explicit removal. Read the exact PR and main workflow results before declaring acceptance. No change to the operative monitoring stack or the MCP tool list.

Operator qualification remains open for physical Windows 11 performance counters, suspend/resume, route changes, a separately approved public budget and real BYOK v3 output. Test recovery with retained data before considering publication.

### D review · Empty and interrupted windows

The first PR review found an empty-session return path that could leave Start disabled. The API now returns state before the first reading and after clear. The empty interval has an empty source catalog. Tests also exercise window-only HTTP access, cross-origin rejection and suspension during a simulated DNS operation. Network identity now includes the adapter and Windows network identity, discarded except for the comparison digest. Recheck cancellation and deadlines after recording each reservation. Missing permissions are distinct from a missing reply. Capacity pruning starts before the page ceiling.

### D review · Measurement boundaries

Preserve the two exact SQLite time bounds across preview, approval and reconstruction. Rounding could lose an event at the start of a selection. Tests check the full multilingual projection, cross-check counts and reject altered numbers and evidence after deletion. Consecutive echo times differing by more than both 50 ms and half the smaller time are marked for inspection. No pair is formed across a missing reply or time gap. This is a descriptive flag, not a service-level objective.

A synthetic 8-day replay at 15-second cadence retained 40,320 points across seven sessions (26,787,840 bytes), with 60, 240 and 5,760 points in the three requested views. Explicit clear reduced the database to 28,672 bytes. The replay simulated time. The initial x64 hosted sampler observed six HTTP 200s, six echo replies and five valid disk deltas over 60.02 seconds. The same initial workflow subsequently exposed the empty-window UI failure above. Check the final run for RC measurements.
