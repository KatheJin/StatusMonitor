# Status Monitor for Windows · v0.3.6-beta.1

**Release notes draft · Windows 11 x64 · unsigned pre-release candidate**

Investigate an intermittent connection from one PC. Start with a short offline check or observe an authorized site over time. Read the local assessment first. No account, developer tools, external database or paid model is required.

## Choose a package

| File | Use |
| --- | --- |
| StatusMonitor-Setup-x64.exe | Install for the current Windows account or upgrade an earlier desktop in its existing folder. |
| StatusMonitor-Portable-x64.zip | Extract the entire ZIP into a new folder and open StatusMonitor.exe. |
| SHA256SUMS.txt | Compare the SHA-256 of the file you downloaded with its entry from the same build. |
| build-source.json | Identify the exact Git revision, package version, tool inputs and unsigned status. |
| Third-Party-Notices.zip | Read the runtime, browser SDK, Python, frontend and native dependency notices. |

Both editions require WebView2 Evergreen, Windows PowerShell and .NET Framework. Keep Windows protections enabled. Stop if a checksum differs or policy blocks the program. A checksum alone cannot authenticate a publisher.

[中文使用指南](https://github.com/KatheJin/StatusMonitor/blob/main/docs/windows-desktop.md#中文使用指南) · [日本語ガイド](https://github.com/KatheJin/StatusMonitor/blob/main/docs/windows-desktop.md#日本語ガイド) · [English and recovery](https://github.com/KatheJin/StatusMonitor/blob/main/docs/windows-desktop.md#english-guide)

## What to try

- Run a one-time test or a 60-second stability check. Monitoring starts only on request. Select local counters, offline loopback, a private gateway or an approved public website. No service or startup task is installed.
- Select the incident time and compare first responses, DNS, TCP, TLS, HTTPS, echo timing and local resource pressure. The desktop uses historical ranges and explicit anomaly rules. Missing intervals remain visible.
- Expand local guidance and evidence in Chinese, Japanese or English. Optionally review and approve one paid OpenAI request. A rejected report falls back to local results. Separately, authorize read-only MCP access to selected reports, then revoke access when finished.
- Compared with 0.3.5, website checks now lead with the observed HTTPS counts. The interface and checked reports distinguish zero ICMP replies from a partial response. Even complete echo silence can coexist with successful HTTPS. Unknown echo measurements are excluded.

## Upgrading and protecting history

The fixed build uses version **0.3.6** because Setup cannot upgrade the installed 0.3.5 RC to another 0.3.5 payload. Back up one-time history in Settings, then close the app, sender and MCP clients. Run Setup in place. Both editions share the Windows user's data. To change folders, uninstall with **Keep data** selected and reinstall at the new location. Allow Windows Installer to finish rollback after a failed upgrade. If necessary, reinstall a compatible version while retaining data. Direct downgrades are blocked.

**The logical backup excludes continuous monitoring, credentials, node settings and grants.** Restore merges one-time history, clears sharing and keeps restored decisions inert. Never overwrite an unresolved request journal or retry a request of unknown status. Store exports and backups privately.

## Known limits

- A website check uses HEAD and does not follow redirects. It cannot prove that login, streaming or a browser session succeeds. Direct monitoring can stop on proxy configuration, virtual routes, network changes or sleep. VPN and local proxy tests are separate one-time modes.
- Monitoring ends on exit. Retention can be shorter than seven days due to the 75,000-point, 512-session and 96 MiB limits. A short sample cannot establish continuous availability. Co-occurrence cannot identify the root cause.
- The 0.3.5 operator trial covered one public hour with 120 successful HTTPS checks and no gaps. It provides no multi-day reliability guarantee. One V3 report passed using window statistics. Retrieved guidance stayed local. Joint use of monitoring data and knowledge in a live request remains unverified.
- A chosen MCP client can keep or transmit information it has read. Keys use current-user DPAPI. Treat applications running as that Windows user as part of the trust boundary.
- Per-user installation only. Machine-wide Program Files deployment is unsupported. Physical sleep and route changes, mixed-DPI displays, accessibility, prolonged operation, real disk exhaustion and power loss need additional field coverage.

When reporting an issue, include the build, Windows version, language, test scope, approximate duration and redacted stage outcomes. Omit keys, addresses, raw reports, receipts, backups and user paths. See the [qualification record](https://github.com/KatheJin/StatusMonitor/blob/main/docs/beta-checklist.md) for evidence and open checks.
