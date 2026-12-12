# Status Monitor 0.3.3 RC for Windows

**Task 022A-3 · December 12, 2026**

Unsigned per-user x64 build for operator qualification. Public Beta and Task 022B remain on hold. The installed monitoring services are separate from this build.

## Build identity

[PR #58](https://github.com/KatheJin/StatusMonitor/pull/58) merged [the reviewed head](https://github.com/KatheJin/StatusMonitor/commit/151fcc2e9f1bf4def3a118f05276bee35600032d) into [the 0.3.2 baseline](https://github.com/KatheJin/StatusMonitor/commit/b801adb5da23ba660e67e3a475e934db0a518039). The merge commit is [363e1e5dcb3906f7de3f59a674e26634abb72991](https://github.com/KatheJin/StatusMonitor/commit/363e1e5dcb3906f7de3f59a674e26634abb72991). Its tree matches the [PR test merge](https://github.com/KatheJin/StatusMonitor/actions/runs/48908691609) at `b51d102a8b6e8f6a4dbd2fdf16dabf57937966f4`. Download the main build below. Identical source trees can produce different archive hashes because the build records its source commit.

## Downloads and integrity

These links open GitHub Actions artifacts. GitHub may require sign-in. GitHub lists January 11, 2027 as their expiration date. Verify the extracted files against [SHA256SUMS.txt](SHA256SUMS.txt). Keep the portable folder intact.

| Main artifact | Bytes | SHA-256 |
| --- | ---: | --- |
| [StatusMonitor-Setup-x64.exe](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590201631) | 22714880 | `dded347d898afd0886580051d79041e79d4b4affbd389f1c54b191899dbaf6b1` |
| [StatusMonitor-Portable-x64.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590431842) | 22953714 | `093dba675b26d95864caf74918ccf64f6cb180726b95fe76af6040a9286b2901` |
| [build-source.json](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590606250) | 1085 | `6892ed0f2989e6253141f813efde5d32a277d53fd76b498b89ea3bce2ab9c974` |
| [Third-Party-Notices.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590362145) | 295210 | `c872a027ef77a047b88c7db179e9b3bba5b6341408ebe8754e05f0c43f80235c` |

Download the [complete distribution](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590071778) or the [original build manifest](build-source.json). The Windows workflow verified all four distribution assets, 1,385 portable file hashes, the bundled trust store and the notices. The [evidence workflow](https://github.com/KatheJin/StatusMonitor/actions/runs/48913601220) independently checked the four hashes against the distribution. The single-file artifact digests match those hashes.

## What changed

On 0.3.2 the app timed out before receiving the child resolver’s first marker. That observation cannot identify a DNS outage, antivirus intervention or resource starvation. Windows now uses GetAddrInfoExW in the running engine. A timeout requests cancellation and keeps the buffers and event alive until native completion. Two outstanding slots also bound late completions. IP Helper supplies ordinary IPv4 route, destination and ICMP observations. The default internet path records DNS and pinned transfers before optional resource and VPN context. VPN and proxy verification remain required on their selected paths.

An external UI Automation client read the WinForms icon character even though the in-process accessible name was correct. The caption now paints each glyph separately from its translated native text. Acceptance retained the original name wait and checks the button owner, class and handle as the name and Windows zoom state change. It also checks caption double-click, drag and resize hit regions, system menu entries, and compact bounds. [Earlier failure](https://github.com/KatheJin/StatusMonitor/actions/runs/48817309841) · [First corrected build](https://github.com/KatheJin/StatusMonitor/actions/runs/48907938372).

Setup upgrades the registered location in one MSI transaction. It schedules removal of the previous product after InstallExecute and before final commit. The injected rollback is followed by a real uninstall, addressing the earlier [MSI 1612 failure](https://github.com/KatheJin/StatusMonitor/actions/runs/48815404296). For a new folder, back up, choose keep-data uninstall, reopen Setup and select the new folder. This guided process has a gap between removal and reinstallation. It offers no atomic relocation guarantee.

## Verification

[PR regression](https://github.com/KatheJin/StatusMonitor/actions/runs/48908691589) · [PR Windows](https://github.com/KatheJin/StatusMonitor/actions/runs/48908691609) · [Main regression](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114469) · [Main Windows](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471). Each revision passed seven regression jobs and two desktop jobs.

| Test area | Observed result |
| --- | --- |
| Python and PostgreSQL | 931 passed, 5 Windows-only skips on Linux, 1 test-client deprecation warning. Separate PostgreSQL and recovery checks passed. |
| Dashboard | 5 frontend tests and 10 browser tests passed. |
| Windows runtime | 6 tests passed. |
| Optional MCP | 8 passed on each of Ubuntu and Windows. |
| Observer deployment and fault study | Both isolated jobs passed. |
| Packaged runtime | Cold launch, five resolver calls, cancellation and loopback HEAD took 826 ms together. This is an aggregate fixture duration. Cancellation uses a controlled completion. |
| Installer | All 24 checks below passed under a filtered non-admin token on Windows 11 Arm running the x64 payload. |

### Portable window measurements

| Hosted environment | DPI | Initial pixels | Ready (ms) | Reopen (ms) |
| --- | ---: | ---: | ---: | ---: |
| Windows Server x64 | 96 | 1024x720 | 7086 | 2876 |
| Windows 11 Arm, x64 emulation | 96 | 1024x720 | 16224 | 5416 |

Single hosted observations. The test uses local fixtures and separate data. It does not establish field performance. The browser exercised zh-CN, ja-JP and en-US at three widths and keyboard navigation. The native wizard verification checked all three language choices.

### Installation and recovery

1. Setup rejects writable-by-others program folders before registration.
2. Setup language selector changed the next action in Chinese, Japanese and English.
3. Native setup review and back navigation before installation.
4. Verified original 0.3.2 setup from PR #57.
5. Per-user first install, start/desktop shortcuts and portable history continuity.
6. Installed window completed a loopback run and blocked a simultaneous upgrade.
7. Insufficient space, incompatible schema and in-use file rejected before upgrade.
8. Connected read-only MCP session blocks changes and releases guard on disconnect.
9. Selecting another folder preserves the existing installation before showing move instructions.
10. Deferred MSI failure rolled back the old product, files and registration.
11. Keep-data move from genuine predecessor to a clean destination with new registration.
12. New installation has the candidate maintenance executable.
13. Downgrade rejection and internal same-version file repair.
14. Logical backup and atomic restore, revoked grants, inert accounting, retained uncertain dispatch.
15. Windows Installed apps command removed the custom-location program, registration and shortcuts.
16. In-place major upgrade retained its directory, shortcut choice and exact new payload.
17. Keep-data uninstall, reinstall, explicit private-data removal and 8770 isolation.
18. Default Finish exited without launching, followed by keep-data removal.
19. Finish launched the selected installation without starting a measurement.
20. Same-version Exit closed Setup without launching a desktop process.
21. User-selected new folder on a fixed drive outside the profile.
22. Caption names, double-click, maximize and restore buttons, system menu and resize hit tests.
23. Native Save dialog exported the selected offline report.
24. Fresh RC setup, empty first launch, completed offline run and clean removal.

## Operator evidence and remaining checks

The original Windows 11 PC ran the [earlier P0 portable](https://github.com/KatheJin/StatusMonitor/actions/runs/48739088264/artifacts/16498626023) on December 11, 2026. Times below are JST.

| Time | Observation |
| --- | --- |
| 18:26 | Three loopback echoes returned and two local HTTP requests returned 200. |
| 18:30 | Both default destinations returned success or a redirect. The cooldown counted down. |
| 18:31:32 | The website check from this PC measured DNS 9.2 ms, TCP 23.9 ms, TLS 52.0 ms and HTTP 200 in 10.3 ms for the HTTP stage. |
| 18:42:15–18:42:18 | Later PowerShell IPv4 lookups and direct HTTPS HEAD checks succeeded on all three hosts. These measurements were separate. |

On the original PC, verify the main installer digest and back up the existing desktop history. Close the app and upgrade in place as a standard user. Check launch and retained history. Run the offline demo, then authorize two default internet checks in the same window with the cooldown between them. Retest the same website from this PC. Keep private reports local.

The hosted installed display recorded `INSTALLED_DISPLAY 96 96 scale_control_unavailable`. Physical drag, edge resizing, keyboard and Snap flyout behavior, high DPI and mixed displays require field observation. An isolated caption-only 120 DPI fixture does not qualify the full product. Machine-wide installation under Program Files is unsupported. A real power interruption, a physically full disk, a clean native x64 standard-user installation and non-developer accessibility checks remain release considerations. [Operator guide](https://github.com/KatheJin/StatusMonitor/blob/363e1e5dcb3906f7de3f59a674e26634abb72991/docs/windows-desktop.md) · [Incident and limitations](https://github.com/KatheJin/StatusMonitor/blob/363e1e5dcb3906f7de3f59a674e26634abb72991/docs/desktop-033.md).

The English Remote tests hint calls the Diagnostics page “Network tests.” Use **Diagnostics** for a website check on this PC.

## Screenshots

The [original screenshot and measurement archive](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16589686944) contains the hosted Windows captures for this merge. Download it before the retention period ends. Use [capture-provenance.json](capture-provenance.json) to check each PNG by filename, dimensions, size and SHA-256. The names below refer to files in the original artifact. The three individual download links use that same run.

The installed app ran the offline demonstration. Simulation screens use test receipts and no external model calls. Folder names belong to the disposable fixture. Welcome and Location came from the navigation rehearsal. Progress and Completion came from the later fresh installation. The launch box was selected after the completion capture. Two portable settings files are byte-identical, leaving 20 distinct views across 21 files.

## Installation wizard

| Screen | File in the archive |
| --- | --- |
| Welcome | [desktop-installer.png](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16589866930) |
| Location and shortcuts | `desktop-installer-location.png` |
| Installation in progress | `desktop-installer-progress.png` |
| Completion and launch choice | `desktop-installer-complete.png` |

## Installed application

| Screen | File in the archive |
| --- | --- |
| First launch | [desktop-installed.png](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16589567099) |
| Test result | `desktop-installed-result.png` |
| Overview after the test | `desktop-installed-overview.png` |
| History | `desktop-installed-history.png` |
| Local guidance | `desktop-installed-guidance.png` |
| Remote tests | `desktop-installed-remote.png` |
| Settings | `desktop-installed-settings.png` |
| Compact window | `desktop-installed-compact.png` |

## Extracted portable application

| Screen | File in the archive |
| --- | --- |
| First launch | [desktop-first-run.png](https://github.com/KatheJin/StatusMonitor/actions/runs/48911114471/artifacts/16590451809) |
| Assessment | `desktop-assessment.png` |
| History | `desktop-history.png` |
| Overview | `desktop-overview.png` |
| Remote tests | `desktop-reference.png` |
| Settings | `desktop-settings.png` |
| Compact window | `desktop-compact.png` |
| Simulated advice | `desktop-ai-analysis.png` |
| Second settings capture, identical to desktop-settings.png | `desktop-ai-settings.png` |
