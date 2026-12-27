# Saved monitoring evidence · local candidate

[Operator guide](windows-desktop.md) · [A1 contract](evidence-query.md) · [Offline decisions](task-026a.md)

## Read path

`desktop.history_read.Archive` applies A1 grant validation and range resolution once per selected session. The host selects a closed quality session. The desktop supplies Unix seconds and the reader clips inward to session slots. Client offsets are whole seconds from the authorized start. The visible end is exclusive and cannot exceed the recorded stop. The saved projection `quality-window/2` uses absolute UTC times and keeps scheduled offsets separate from observed milliseconds. A1 fixtures retain their synthetic origin and independent decision tests.

The reader opens the existing local v1 archive with SQLite `mode=ro` and query-only mode. It rejects redirections, sidecars, mismatched schemas, changed snapshots and missing files. A snapshot uses file identity, modification time, size and header. It detects ordinary concurrent writes, with no protection against a hostile process controlling the same user's files. Activity anywhere in the file can invalidate a grant. Retry after writes finish and preview again. Each request has a cooperative three-second budget with short SQLite waits, up to eight blocks per statement, 1 MiB per compressed or expanded block and 64 MiB total expanded data. A budget error discards the result.

Counts use gateway and two reference roles. Valid observations are replies, timeouts and unreachable results. No reply uses valid observations as its denominator. Missing and unavailable counts remain separate. Missing edge samples never cause an adjacent summary to enter a smaller selection. Only exact retained slots can support same-slot events. A longest run's nominal coverage and elapsed span cannot measure an outage. The reader reuses distributions from `quality_stats` and imports no sampler. Never infer packet loss for an application or identify a responsible party from this evidence.

## Access and transport

Only the trusted desktop owner previews, enables or revokes history grants. The one-use preview ticket lasts up to 90 seconds. The 5, 15 or 60 minute term starts at preview. The private preference is separate from report grants. It stores up to 32 windows. Restoring or clearing invalidates history grants. No user history is copied into the preference. Reissuing the same interval changes its generation. A local client has no grant-management, SQL, file, probe or model tool. Returned data can persist at a client after revocation.

The separate `--history` entry takes newline-delimited JSON-RPC via stdio only. Initialize and send the initialized notification before listing or calling tools. Tool results use JSON text. Unknown and unavailable aliases share a closed error. The store rechecks the grant set and archive before returning. Per process, calls are sequential and limited to 60 per trailing minute. Limits are 8 KiB input, 16 KiB result content and 32 KiB encoded frame. Narrow a rejected request. No partial retry runs in the background.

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

Merge reply histograms before computing an hourly median or P95. Never bridge jitter across sessions. An eligible hour has at least three replies and 50% valid coverage **of scheduled slots in the monitored portion**. Days with both hours contribute one target-minus-control median difference each. At least three eligible target dates are needed for the median of daily medians. The 20 ms daily rise and 150 ms incident flags are candidate display rules. No inference of statistical significance is made.

## Reproduce offline

Use a disposable checkout with existing locked dependencies. The following tests create synthetic archives and need no desktop profile.

```text
python -B -S -m demo.offline.direct
python -B -S -m unittest discover -s tests -p test_evidence_query.py
python -B -S -m unittest discover -s tests -p test_offline_agent.py
python -B -S -m demo.offline.evaluate
python -B -S -m unittest discover -s tests -p "test_history*.py"
```

With the existing test environment, run pytest on `test_quality_parity.py`, `test_grant_domains.py` and the existing quality stats, diagnosis, review, boundaries and network share suites. The integration fixture replaces profile discovery and the Windows activity guard before invoking the history entry. The manifest test copies only listed modules into a disposable directory. It does not produce an executable.

In `web` run the local TypeScript compiler, Vitest for Quality and Monitoring, and the desktop Vite build. Run `node history-offline.mjs BROWSER_EXECUTABLE EMPTY_OUTPUT_DIRECTORY` with an existing Chromium browser. It drives three locales using real components and calculated fixture responses with simulated transport and native messages.

A Windows source replay of 30 short synthetic sessions took about twice as long through the new independent selection and summary calls as through the previous history entry. The paths differ in checks and output. This warrants separate packaged measurements of the complete process tree, startup, contention and live timing in an approved isolated environment. Native window behavior, real client compatibility, actual traffic and sampling delays remain unverified.
