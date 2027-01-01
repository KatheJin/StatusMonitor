# Saved monitoring evidence · 026D.4 integration candidate

[Operator guide](windows-desktop.md) · [A1 contract](evidence-query.md) · [Offline decisions](task-026a.md)

## Read path

`desktop.history_read.Archive` applies A1 grant validation and range resolution once per selected session. The host selects a closed quality session. The desktop supplies Unix seconds and the reader clips inward to session slots. Client offsets are whole seconds from the authorized start. The visible end is exclusive and cannot exceed the recorded stop. The saved projection `quality-window/2` uses absolute UTC times and keeps scheduled offsets separate from observed milliseconds. A1 fixtures retain their synthetic origin and independent decision tests.

The reader opens the existing local v1 archive with SQLite `mode=ro` and query-only mode. It rejects redirections, sidecars, mismatched schemas, changed snapshots and missing files. A snapshot uses file identity, modification time, size and header. It detects ordinary concurrent writes, with no protection against a hostile process controlling the same user's files. The desktop uses one verified SQLite handle per result and releases statements between blocks. An in-flight change can still cause a temporary refusal. A persistent share binds file identity, session metadata and a digest of the contributing compressed blocks. A commit to an unrelated session preserves the share between calls. A change to a selected block, even at its edge, requires a fresh preview. The checks protect normal archive use and do not provide a tamper-proof audit trail. Each request has a cooperative three-second budget with short SQLite waits, up to eight blocks per statement, 1 MiB per compressed or expanded block and 64 MiB total expanded data. A budget error discards the result.

Counts use gateway and two reference roles. Valid observations are replies, timeouts and unreachable results. No reply uses valid observations as its denominator. Missing and unavailable counts remain separate. Missing edge samples never cause an adjacent summary to enter a smaller selection. Only exact retained slots can support same-slot events. A longest run's nominal coverage and elapsed span cannot measure an outage. The reader reuses distributions from `quality_stats` and imports no sampler. Never infer packet loss for an application or identify a responsible party from this evidence.

## Access and transport

Only the trusted desktop owner previews, enables or revokes history grants. The one-use preview ticket lasts up to 90 seconds. The term starts at preview and can be 5 or 15 minutes, or 1, 6, 12 or 24 hours. The private preference is separate from report grants. It stores up to 32 windows. Restoring or clearing invalidates history grants. No user history is copied into the preference. Reissuing the same interval changes its generation. A local client has no grant-management, SQL, file, probe or model tool. Returned data can persist at a client after revocation.

The separate `--history` entry takes newline-delimited JSON-RPC via stdio only. Initialize and send the initialized notification before listing or calling tools. Tool results use JSON text. Unknown and unavailable aliases share a closed error. The store rechecks the grant set and archive before returning. Per process, the input reader handles cancellation while one worker processes tool calls sequentially. Up to 16 requests can be outstanding, with at most 60 store calls per trailing minute. The cooperative budget starts at queueing. A cancellation notification suppresses a pending reply. Data delivered earlier cannot be recalled. Limits are 8 KiB input, 16 KiB result content and 32 KiB encoded frame. Narrow a rejected request. No partial retry runs in the background.

| Tool | Scope |
| --- | --- |
| `list_sessions` | Approved aliases, bounds, resolution, roles, fields, comparison permission and expiry |
| `get_session_summary` | Entire visible interval by default, up to 24 hours per request |
| `get_monitoring_history` | Up to 480 seconds of minute blocks per page |
| `get_incidents` | Event-enabled windows, up to 900 seconds scanned and 32 details. With a margin of 1–300 seconds, return context inside the same window |
| `compare_sessions` | Both windows must permit comparison. Strict differences require an earlier matching reference. Descriptive mode omits the difference |
| `get_baseline` | UTC references with comparison and latency approved for each window. Use the desktop for local calendar hours |

Check `scanned`, `complete` and `truncated` on pages. A cursor is opaque, process-local and bound to request and grant. Use the same arguments. Narrow the interval for omitted details. A digest identifies the result and grants no access.

## Comparisons

`desktop.history_compare` uses the same selection and statistics for direct, desktop and protocol reads. Match recorded cohort, cadence and rehearsal state. The cohort represents saved configuration and route information, with no guarantee about unobserved upstream path changes. Reject overlapping contributors to an hour. Use complete dates before the focus date. Keep an unavailable hour blank. Reject irregular wall hours when the mapped duration differs from 3,600 seconds or the start hour fails to round trip.

Merge reply histograms before computing an hourly median or P95. Never bridge jitter across sessions. Method `equal-day-medians-v2` checks unrounded counts. Both trends require at least 1,800 monitored seconds and at least 80% valid observations among planned slots. No-reply rate uses the existing valid and reply counts when quality is `ok` or `few_replies` and the denominator is positive. Only `ok` qualifies for latency (three replies or more, covering at least half of valid observations). Partial hours describe the covered sample. A change within the gap can reverse the full-hour comparison. A one-minute recording with every slot valid has a valid ratio of 100% and a monitored time ratio of 1.67%. Its measurements remain reviewable. Missing days stay blank. Low reply rates can exclude a severe incident from the latency comparison, so review the no-reply counts separately. Days with both hours contribute one target-minus-control median difference each. At least three eligible target dates are needed for the median of daily medians. The 20 ms daily rise and 150 ms incident flags are candidate display rules. No inference of statistical significance is made.

## Reproduce offline

### Local history client checks

Run `python -B -S -m unittest discover -s tests -p test_history_client.py -v` from the repository root. This checks predeclared synthetic cases through the tool dispatcher. The optional fixture writer uses the same desktop Writer with predetermined rows. No workstation archive, client registration or active measurement is needed. The contract in `demo/offline/client_contract.py` accepts a synchronous client callback and an independent synthetic owner. Discover aliases via `list_sessions`. Supply only the requested arguments and check explicit error expectations. Exercise one live connection through revocation and regrant.

From `web/` use `node history-config-offline.mjs BROWSER_EXECUTABLE EMPTY_OUTPUT_DIRECTORY` with the locked dependencies and Python 3.11 or newer. The offline harness replaces the clipboard and native messaging, parses copied TOML and JSON, and captures preview and settings in all three languages. It cannot verify an installed client's configuration or model behavior. For operator steps see [Connect a local history client](windows-desktop.md#connect-a-local-history-client).

### Hosted Windows history check

The temporary `windows-history-mcp` job in Desktop Alpha runs only for the same-repository `codex/026e1-windows-mcp-acceptance` pull request into `main`. Use its job log for evidence. Do not set runner flags or launch this test on a workstation. The native executable resolves the Windows Known Folder independently of a temporary client home. A fresh hosted Server x64 job, the standard token and an absent profile are mandatory. The separate Windows 11 packaging job has a different scope.

The harness verifies the same run's distribution and portable manifest at the merge commit. It lets the desktop create its store, then uses the real Writer between launches. Relative to the recent UTC minute printed as `t`, the three sessions are unshared [−1200,−1080), pageable [−1080,−60) and sample A [0,60). Each shared session is selected as the latest full report in turn. Only the native controls can grant access. A clipboard change and the exact parsed table are required. The packaged interpreter, command line and service identity are checked externally. The SDK and official Codex CLI are test clients only. There is no model turn.

The desktop engine owns one dynamic IPv4 loopback listener. History MCP uses stdio. Windows asyncio may separately use loopback for its internal wakeups. The check compares recorded rows, one-time report grants and package contents, then checks process, listener, activity and scheduled task state. A live desktop keeps the shared marker open after a client exits.

Run `python -B -S -m unittest discover -s tests -p test_history_app_server.py` for notification ordering without any external clients. The reader matches replies by ID and `thread/closed` by thread. The [pinned client's default idle delay](https://github.com/openai/codex/blob/60f833706f78dd3b923817d27484e6c6b1d79684/codex-rs/core/src/config/mod.rs#L4493) is 60 seconds. The hosted check keeps stdin open through closure and records the Windows child exit separately. A warning for exit 1 near unload indicates non-graceful reclamation. Direct EOF and SDK shutdown are separate controls. An exit code alone cannot identify the termination caller. Keep the zero-delay experiment out of user configuration.

The hosted client environment preserves the disposable runner's `USERPROFILE` only after verifying the Known Folder and absence of a pre-existing store. Redirecting that variable can break Windows folder lookup even with `LOCALAPPDATA` set. `HOME`, `CODEX_HOME`, the working directory and client configuration remain fresh. An additional direct EOF check distinguishes a failure opening the authorized store from an SDK handshake failure. Nested SDK failures report exception types and test locations only.

### Evidence and permission tests

Use a disposable checkout with existing locked dependencies. The following tests create synthetic archives and need no desktop profile.

```text
python -B -S -m demo.offline.direct
python -B -S -m unittest discover -s tests -p test_evidence_query.py
python -B -S -m unittest discover -s tests -p test_offline_agent.py
python -B -S -m demo.offline.evaluate
python -B -S -m demo.offline.hour_truth
python -B -S -m demo.offline.hour_challenge
python -B -S -m unittest discover -s tests -p "test_history*.py"
```

With the existing test environment, run pytest on `test_quality_parity.py`, `test_grant_domains.py` and the existing quality stats, diagnosis, review, boundaries and network share suites. The integration fixture replaces profile discovery and the Windows activity guard before invoking the history entry. The manifest test copies only listed modules into a disposable directory. It does not produce an executable.

From `web/` run `npm run typecheck`, `npm test` and `node node_modules/vite/bin/vite.js build --config vite.desktop.mjs`. The SDK 2.3.0 tests below inject delays or an expired budget. The SDK remains optional for normal operation.

## CI and browser reproduction

[The test workflow](../.github/workflows/test.yml) runs the following checks on pull requests and pushes to main. Use Python 3.12 for parity. Run each command as a separate check and stop on a nonzero exit.

| Job | Coverage |
| --- | --- |
| optional-mcp on Ubuntu and Windows | Keep the existing network share protocol tests. From the root with `requirements-mcp.txt` installed in a dedicated environment, run `python -I -B tests/history_protocol.py`. The SDK talks to a synthetic child over stdio. It checks six read-only tools, paging, revoked and replaced grants, locking, rate limits, deadlines, cancellation and recovery. |
| dashboard on Ubuntu | Use the existing locked dev dependencies and Playwright Chromium. The three browser checks below use offline pages with calculated fixtures or simulated responses and a simulated native bridge. Each runs in Chinese, Japanese and English. No MCP SDK is installed in this job. |
| regression on Ubuntu | The ordinary pytest run covers the read and grant contracts. The separate `python -B -S -m demo.offline.evaluate` check audits the synthetic strategies and controls with site packages disabled. It includes the A1 and A2 gates and returns a failing status on unsafe results. Keep the detailed JSON in runner temporary storage. |

For a local Bash shell with Node 24, start in `web/` after `npm ci` and `npx --no-install playwright install chromium`. Use the following commands with an existing browser installation. The browser executable and the two fresh directories are separate arguments even when their paths contain spaces.

```bash
set -e
browser=$(node -p "require('playwright').chromium.executablePath()")
review=$(mktemp -d)
trends=$(mktemp -d)
node history-offline.mjs "$browser" "$review"
node history-offline.mjs "$browser" "$trends" --trends
node live-recovery-offline.mjs "$browser"
```

Review checks 7 and 30 days, partial coverage, the selected session and clipped interval, and explicit preview, enable and revoke actions. Trends checks 0%, 50%, 50.06%, 90%, 100%, no valid observations and insufficient coverage, with a separate eligibility threshold for RTT. A refused comparison clears previous results. On the home page a 409 clears only the rolling report and chart. A 503 clears stale readings, shows unknown and allows a previously running session to send one Stop request. The test checks recovery and the empty view.

Screenshots stay in the two temporary directories. No desktop installation, monitoring session, external client or live provider is needed. Hourly sensitivity studies and long-duration comparisons remain separate experiments.

## Earlier measurements

The local comparison used 5 rotated sets of three versions and identical temporary archives. For 30 short selections the median of 20 repeated reads fell from 327 ms in 026D to 200 ms in 026D.1. The public beta source took 164 ms for its different history output. One complete paired daily analysis fell from 833 ms to 450 ms. These timings cover Python source execution. Package startup, whole-tree resource use and field accuracy still require separate acceptance.

## Local Windows candidate

From a clean checkout with the locked web dependencies and fresh desktop assets, run
`python -I -B demo/offline/portable.py VERIFIED_PORTABLE_ZIP NEW_DIRECTORY` using the previously verified Windows 3.14.11 embedded runtime. The offline helper accepts only the pinned 0.4.2 donor and reviewed lock files. It reuses the embedded runtime, WebView2 SDK DLLs and related notices. The regular assembler stages current sources and UI, compiles the window, checks the inventory and creates the ZIP. No installer or release is produced.

The normal ZIP still uses the signed-in user's Windows known folder. Extraction or changing LOCALAPPDATA alone does not isolate history. Never start this build on a daily profile for acceptance. Use a disposable test account or a separate instrumented copy that isolates both the native window and Python root, WebView data, first-run maintenance, credentials and grants. Keep the fixture and any automation out of the candidate archive.
