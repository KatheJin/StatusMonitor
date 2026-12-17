# Task 025 · Monitoring and evidence review

Scope covers 025A through 025E on top of PR #65. See the [operator walkthrough](windows-desktop.md). The native caption, WebView2 host, grants, sample rates, rolling budget, storage limits and detection thresholds retain their existing behavior.

## What to check

- Home exposes one primary action and the current or last session. Opening the app, restoring it, selecting a symptom and opening a form do not dispatch measurements. Existing one-time results retain their own target and time.
- A valid echo is a reply, timeout or unreachable result. Only replies supply RTT. A skipped or unavailable attempt and an unrecorded due slot reduce coverage. They cannot count as misses. Time outside sessions has no planned denominator.
- Delay bars show the highest successful RTT per target in a shared bin. A red mark can coexist with a successful reply in an aggregate bin. Only the same scheduled slot in the same session can establish simultaneous observations. The event list separates isolated misses from two or more consecutive failed slots. A reply, missing or unavailable slot, filter gap or session change breaks the run. Gateway replies may themselves be slow.
- A run of N missed slots at interval T has a scheduled span of (N − 1) × T and nominal coverage N × T. Neither measures confirmed outage duration. The most recent 100 runs per category are listed. Longest runs and totals cover the selected evidence. ICMP cannot establish call loss, game server failure or ISP responsibility.
- Full sessions use up to 30 retained days. Windows of at most ten minutes show seconds only where raw rows survive. New minute summaries preserve matched failure slots. Older minutes use retained raw rows when possible. Unrecoverable pairing stays unknown and partial minutes without sufficient evidence are excluded. Summary CSV and the chart report carry the applied range. Raw CSV includes only retained observations.
- The evening comparison uses matching connection cohorts and local 19:00–20:00 versus other hours over the seven days ending at the selected session. Sparse records need further observation. Look for counterexamples and compare PC load over the same period before interpreting a pattern.

## Fast gateway timeout remains unresolved

The current Windows echo call passes an 800 ms timeout. Code 11010 maps to timeout from either a reply status or the last error after zero returned replies. An unexpectedly short interval does not distinguish those branches. A rapid Windows stack or driver response, interface or route transition, ICMP rate limiting, and differences between dispatch, wall-clock and elapsed-time measurements need independent checks. Rate limiting could explain silence alone. It would not establish why a call returned early. Retain the original result and compare scheduled, started and ended timestamps and scheduler lag where available. A separately authorized investigation could pair monotonic call duration, API return count, status source, interface state and an independent trace. No live experiment or reclassification is part of this change.

## Reproducible checks

Run the quality and desktop monitor tests in a disposable Python environment. After the desktop Vite build, run `node web/desktop-review.mjs <new-output-directory>` with the repository Python dependencies and Playwright Chromium or the `SM_REVIEW_BROWSER` channel set to `msedge`. The harness intercepts requests and uses temporary generated SQLite sessions. It exercises the compiled renderer with simulated native messages. It covers non-coincident high peaks, low-RTT matched misses, session switching, keyboard and pointer review, filters, exports, six symptoms and three languages. Compact browser viewports are layout simulations. Native caption, loopback, installation and upgrade checks run separately on disposable Windows CI machines. Physical displays and subjective usability remain operator checks.
