# Windows 0.4.1 review notes

This candidate builds on 0.4.0 at `84a3202`. Follow the [operator guide](windows-desktop.md) for the monitoring workflow, storage and authorization rules. Do not compare private measurements across unrelated networks.

## Window and session checks

The previous host mixed a custom caption, non-client layout overrides and WinForms buttons. Its hit regions could diverge from the frame painted by Windows. The resizable system frame now owns caption geometry, hit testing, snapping and system commands. Keep the power notification handler. Closing still confirms active work. A tray and a detached engine would need distinct consent, lifetime and stop controls, so this candidate keeps one visible taskbar entry.

On disposable Windows 11 profiles check launch, drag, each edge, actual caption clicks, taskbar restore, maximize and restore during a loopback rehearsal. Repeat at 100%, 125% and 150%, across displays and after sleep. Inspect saved gaps and confirm public authorization cannot silently transfer. Automation checks native commands and frame geometry. It cannot certify a physical display switch, input device or suspend cycle.

Stop and inspect the new summary, open history, compare two windows and save a chart report. Verify long labels in all three languages. Keep earlier one-time reports separate. Old summaries without timing metadata cannot be reclassified from minute maxima.

## Interpreting the local report

These are screening heuristics for the selected ICMP observations. They have no calibrated service-level or application-loss interpretation.

- Learn a median per path after ten replies, retaining up to 120 eligible observations. A margin of the largest of 8 ms, half the median and six median absolute deviations protects against measurement noise, high base RTT and ordinary spread. Exclude flagged samples to retain sensitivity to a persistent step. Cold starts and stale history can obscure a change.
- Among flagged replies, a pronounced rise requires both 50 ms of extra delay and at least twice the baseline. This screens out small relative changes on slow paths and small absolute changes on fast paths. Other rises are mild. Separately, three or more adjacent elevated samples spanning at least ten scheduled seconds distinguish persistence from brief spikes. Missing slots and session boundaries break a run. Neither severity nor persistence proves a fault.
- A shared spike needs the same scheduled gateway and both reference slots. Show the strongest common round by its lowest RTT. Concurrent scheduling still allows clock and dispatch skew. Healthy gateway rounds with two elevated references are counterevidence to a purely local explanation.
- Two unanswered attempts in sequence warrant a repeat check. Explicit unreachable responses, missing local routes, denied permissions and unsampled slots have different meanings. Only attempts enter the reply ratio. Fewer than ten valid attempts, coverage under 90% on any path or twenty attempts without a single reply weaken comparisons. These conservative cutoffs protect against tiny or sparse samples and silent targets.
- Count the union of flagged observation slots once. Short intervals of at most three seconds highlight brief variation. Covered seconds do not measure downtime. No reading between two points is inferred.
- CPU at least 90% or available memory below 512 MiB around flagged slots prompts a resource check because headroom may be low. Hardware, caching and counter intervals limit attribution.
- Compare local 19:00–20:00 with other hours only with at least 30 replies per group per reference to limit small-sample noise. Session-relative minutes use their start time. One evening cannot establish periodicity. Use matched labels, routes and weekday filters over multiple days.

Run `python -m pytest -q tests/test_quality_diagnosis.py tests/test_quality_stats.py tests/test_quality_store.py tests/test_quality_lanes.py` with disposable fixtures. Only synthetic examples belong in version control.

## Profiling and reproduction

In a synthetic 1,440-minute aggregation profile, histogram updates and JSON decoding consumed more time than decompression. Merge histogram pairs directly. Reuse one finished report only for matching storage state and filters. Keep active reads fresh. A hidden renderer stops polling and requests the WebView2 [low memory target](https://learn.microsoft.com/en-us/dotnet/api/microsoft.web.webview2.core.corewebview2.memoryusagetargetlevel). Windows may page data back on restore. The Python engine keeps the same lane intervals and rolling limits.

Inspect the Windows workflow's paired comparison on a disposable runner. Compare the pinned earlier portable build and the new one on the same host with fresh state. Check the idle, foreground, collecting, minimized (first several seconds, then a separate 18-second interval), query and export windows alongside the separate synthetic 30-day query. CPU is normalized over logical processors. Process working sets can double-count shared pages. Endpoint snapshots miss short-lived processes and peaks. Process I/O includes cached and device activity. SQLite growth is distinct from physical writes. Echo payload excludes headers, retransmission and unrelated runtime traffic. Loopback cannot establish public traffic cost. Repeat on representative hardware before making performance claims.

## Product comparison

Vendor documentation reviewed 2026-12-16. The closest comparison is PingPlotter for a timeline and PingInfoView for multiple endpoints. Workload difficulty is our assessment. A feature listed across editions may require a license. Comparable CPU, RAM, disk and traffic costs for all five products are unknown. No third-party installation or benchmark was performed.

| Product and source | Repeated measurement and history | Diagnosis, export and setup | Cost, locality and privacy |
| --- | --- | --- | --- |
| [PingPlotter](https://www.pingplotter.com/products/) | Latency, loss and path timelines. Jitter and MOS appear in the edition matrix. | Hop-level views, reports, alerts and assisted troubleshooting depending on edition. Interpreting routes takes practice. | Free lists one target and ten minutes of history. Standard lists two targets and Professional hundreds. Desktop and cloud options differ in where evidence travels. |
| [PingInfoView](https://www.nirsoft.net/utils/multiple_ping_tool.html) | Repeated ICMP or TCP checks to a list, successes, failures, average time and logs. | Quick host table and text, HTML or XML output. Manual correlation. Comparable automatic explanations and jitter history unverified. | Free Windows utility. Local files may reveal addresses. Probes reach configured hosts. |
| [WinMTR](https://sourceforge.net/projects/winmtr/) | Repeated ping plus traceroute toward a destination. | Useful for route investigation. Interpret hop replies manually. Comparable multi-target history, automatic reports, jitter and export formats unverified on the project page. | Free Windows application. Tracing involves intermediate nodes and exposes path data. |
| [PRTG](https://www.paessler.com/monitoring/technology/ping-monitoring) and [manual](https://manuals.paessler.com/prtgmanual.pdf) | Many sensors, historic data, ping time, loss and dedicated jitter monitoring. | Maps, alerts and reports support managed networks. Higher setup burden for a single laptop. | Free tier up to 100 sensors, then licensed capacity. Review probe, server and hosted storage boundaries. |
| [GlassWire](https://www.glasswire.com/pricing/) | Application traffic, usage history and alerts. Equivalent active multi-path RTT, loss and jitter analysis unverified. | Stronger fit for identifying competing traffic. Usage export is listed by plan. | Free and premium options. Check plan limits, application metadata and sharing settings before use. |

Status Monitor overlaps with basic host checks and historical charts. Its value is the local explanation of matched gateway, reference and PC evidence, explicit collection gaps and an offline handoff without an API key. It lacks per-hop attribution, process-level traffic attribution, managed remote fleets and independent application QoS. The next useful evidence would be longer matched time windows, validated uncertainty and a measured restore cost, before adding more probes. No product is assumed to be fully offline during active remote measurement.
