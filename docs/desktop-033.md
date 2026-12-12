# Desktop 0.3.3 runtime and experience qualification

Public Beta promotion is paused. The operator verified the 0.3.2 installer digest, upgraded a real Windows 11 installation from 0.3.1 and retained its history. The internet and website checks on that same machine did not obtain the required measurements. Task 022B requires a successful field trial and installed-product design acceptance.

## Field incident and investigation

| Observation | Interpretation |
| --- | --- |
| 0.3.1, two default checks. Three gateway replies, median 1 ms, zero loss. Two four-second resolver boundaries, about 25.4 seconds overall. | The gateway answered. The deadline included interpreter startup. The subsequent layers were never measured. |
| 0.3.2, 16:11 JST, December 11. CPU 80%, 935,284,736 bytes available, invalid disk sampling interval. Route and VPN scripts timed out. Neither resolver emitted the startup marker within 12,035.4 / 12,034.6 ms. Total 51.42 seconds. | The marker is flushed before getaddrinfo. Missing stdout at the outer deadline cannot establish a DNS response or a cause such as antivirus, resource pressure or a broken resolver. |
| 16:23 JST, website test from this PC. About 12 seconds, no valid DNS or higher-layer evidence. Subsequent command-line DNS and HTTPS HEAD succeeded, with HTTP 200. | The command executions occurred later. Their success does not identify the condition during the app runs. |

The 0.3.2 shell launches the absolute app-local runtime/python.exe with an isolated import path, install directory as cwd, redirected engine pipes and System32 PATH. The engine starts only after the shell assigns it to its kill-on-close job and supplies the private launch handshake. Each lookup then used sys.executable with -I -S and an absolute script, a reduced environment, inherited cwd and captured stdout/stderr. The child emitted lookup-started, ran getaddrinfo and wrote JSON. An eight-second inner timer and twelve-second parent budget constrained it. The implementation discarded stderr and did not retain child exit codes on failure. The field report cannot reconstruct either value. The default test also started independent PowerShell sessions for counters, route, VPN, echo and destination selection. The website path shared the resolver and pinned curl transport. The offline demo used literal loopback and did not expose the resolver startup problem.

## Engineering choice

A warm Python subprocess would still require an extra interpreter, framing, readiness and replacement after cancellation. Unbounded DNS threads cannot safely release an OS lookup. On Windows the engine now submits an IPv4 stream lookup directly through GetAddrInfoExW, waits on a private completion event and cancels on deadline. Inputs, the result pointer and event outlive asynchronous cancellation. Two slots bound outstanding calls, including late completions. The engine records the backend, outcome, measured duration and available numeric error. Linux observers retain their isolated resolver. The public-address check, pinned address and TLS hostname, no-redirect behavior, proxy peer verification and strict VPN source binding still guard transport.

Ordinary IPv4 default and destination routing now read the IP Helper tables in process. Tied minimum routes remain ambiguous. ICMP uses a bounded native call for each of three approved loopback/private-gateway requests. The tunnel-specific route, source ownership and weak-host checks retain their guarded collector. The resource and VPN context collectors can still report partial or missing evidence. Their errors cannot establish a website failure.

## Operator field checkpoint

Use the **StatusMonitor-0.3.3-Field-x64.zip** from the named Windows workflow. The FIELD_BUILD line identifies the exact checkout and SHA-256. Extract it to a new local folder. Close 0.3.2 normally before opening the portable EXE. Both editions use the same account's desktop history and its usual 20-report retention. A backup from Settings is available before testing.

1. Record the time and build hash. In PowerShell, `Get-FileHash .\StatusMonitor-0.3.3-Field-x64.zip -Algorithm SHA256` reads the archive.
2. Run the offline demo. Authorize the default internet check, wait for its cooldown, and repeat it in the same window. Record DNS outcome/backend, TCP/TLS/first-byte times and HTTP status separately for each target.
3. Run the local-only website check on the same site as the failed field trial. Record the start/end time, reached stages and result. Keep reports locally.
4. If comparing with the command line, record `Get-Date -Format o` before and after each separate check. With your approval of the same destination, use `Resolve-DnsName <host> -Type A` and `curl.exe --noproxy "*" -I --max-time 10 https://<host>/`. Share only rounded durations, status, stage categories, Windows version and whether the runs overlapped. Omit addresses, headers, keys, paths and raw JSON. A different DNS answer or a later success can be valid counterevidence.
5. If a check fails, note whether it failed before a measurement, during DNS, on TCP/TLS, or after receiving HTTP. A completed task may have missing evidence or an observed fault. Report unknown stages as unknown. No Defender, firewall, proxy, DNS configuration or system policy change is required.

## Experience specification

Use the existing indigo S, cool-gray navigation, white surfaces and shared tokens. At 800 × 500 logical pixels the wizard has a persistent brand/step rail, one current page and a fixed footer. Its four states are welcome, destination/shortcuts, actual installation and completion. Installation uses a marquee while Windows Installer owns the transaction. Completion offers launch and exit. The installed version is a launch/exit state. A failed transaction shows the specific actionable reason. Maintenance retains backup, restore and confirmed removal.

The desktop title area shares the navigation and content surfaces with the client. Resize edges, system menu, caption buttons, maximize hover, double-click, keyboard and high-contrast behavior belong to Windows. Keep a stable navigation rail, a single actionable test form, visible consent scope, stage progress and separate task and measurement states. Troubleshooting presents evidence and a next step before optional paid advice. Settings groups General, Remote nodes, AI, Data and Advanced sharing. Compact and high-DPI captures must exercise populated, installed views.

## Checkpoints

1. P0 investigation, native engine paths, isolated packaged regression and a traceable portable field build.
2. Installation state machine, guarded upgrade paths and rollback, installed wizard captures.
3. Integrated desktop chrome, diagnostic modes, report navigation, guidance and settings.
4. Protected merge qualification, final distribution and screenshots. Record the operator's field outcome separately. Public release and Task 022B remain held.

### Field build issued

The [P0 portable build](https://github.com/KatheJin/StatusMonitor/actions/runs/48739088264/artifacts/16498626023) was built for PR #58 at topic commit 36ffeb26a666615f5bbe70cadfc00b012de710f2. SHA-256 is 5f0d55a81526a41cb3fcdf33bfacc1e301b63b8cfd3dbf27b1a7aed0711e2a96. Its isolated packaged-runtime step passed. The operator subsequently completed the field observations below. Thirty focused tests passed locally; two existing disposable SQLite tests could not set the private ACL in the Work sandbox.

The installer checkpoint separates welcome, destination, installation and completion. Installation uses the MSI transaction, a marquee and a fixed footer. A same-version interactive launch reads registration and offers launch/exit. An elevated interactive session directs the user to Start. The per-user package intentionally refuses Windows and Program Files paths. Selecting another location during upgrade opens the keep-data instructions. Only an in-place upgrade runs as one MSI transaction. Failure, rollback and registration are checked on disposable Windows.

### Original Windows 11 field results, December 11 JST

| Field check | Operator observation |
| --- | --- |
| Offline loopback demo at 18:26 | Three of three echo replies and two HTTP 200 responses. |
| First default internet test at 18:30 | Both configured endpoints returned success or redirection. |
| Local website at 18:31:32 | DNS 9.2 ms, TCP 23.9 ms, TLS 52.0 ms and HTTP 200 (10.3 ms). Only the local observation was requested. |
| Independent PowerShell comparison at 18:42:15–18:42:18 | All three names resolved to IPv4 and the direct HTTPS checks returned HTTP 200. The commands took place after the desktop website test. |
| Repeat the default test in the same window after cooldown | Pending final regression. The completed runs establish measurements in the listed modes. Their process identity was not recorded. |

The field evidence applies to the portable P0 build above. Original reports, network addresses and device inventories remain with the operator.

## Desktop experience checkpoint

Network tests owns the local website field and per-run connection consent. Remote tests requires a selected node. A local-only measurement stays identified in the saved report. Settings now includes node configuration, AI keys, backup, restore and uninstall. Expand Advanced settings and MCP to choose or revoke shared reports. The troubleshooting view starts with the selected measurement, its limits and next check. The local runbook needs no key. The optional provider preview keeps authorization separate from reading local guidance. Completing a task uses a neutral state. Installed screenshots are captured after a runner-generated offline measurement.

The native frame retains the resizing styles and system menu while extending the client to the top edge. The caption is outside the WebView. Accessible minimize, maximize/restore and close controls share the navigation and page surfaces. The maximize region reports HTMAXBUTTON for Windows 11 Snap Layouts. High contrast uses the system frame. Installed automation tests double-click and the owned maximize/restore button and records the actual DPI. A hosted 96-DPI capture cannot qualify mixed-DPI transitions or the Windows 11 Snap flyout.

Setup, Maintenance and the desktop window require a standard Windows session. Elevated entry points stop before any per-user payload, engine or recovery program starts. The disposable Windows runner launches the same UI and MSI tests under its own filtered, medium-integrity non-admin token. The hosted account, Windows edition and display still differ from an ordinary Windows 11 PC.

Default internet checks also defer optional resource counters and VPN inventory until the DNS and pinned transfers have been measured. The route retains its original timestamp when connection context is attached. The VPN-specific profile still requires its adapter evidence before DNS or transfer. This scheduling change affects the final candidate after the first field package. Compare the final candidate on the same PC if the preliminary result differs.

On the runner, installation checkpoint 6f9452b exercised the genuine PR #57 setup, a successful move with old files removed, a forced MSI rollback with source registration and files restored, backup/restore, both removal choices and 8770 isolation. Its final UI waiter used the desktop title while waiting for the setup completion page. The subsequent harness checks the actual owner and correct title throughout the transition. The same run supplied the inspected 816 × 539 welcome, location and live MSI progress PNGs. This is hosted evidence.

On the hosted Windows Server run 48743157056, all portable and host tests passed under the filtered token. Windows Installer blocked the archived 0.3.2 per-user install with error 1625. No machine policy was changed. The x64 Server job retains packaged-runtime and portable qualification. The Windows 11 Arm client job consumes the exact x64 files, exercises them under emulation, and runs the installation and rollback suite. The architecture and edition are recorded independently of the original Windows 11 field trial.

Windows 11 client run 48806989272 installed the genuine 0.3.2 package, preserved history and recovered the old files and registration after an injected MSI failure. The subsequent successful MSI return did not satisfy the assertion for old and new executable placement. The combined assertion did not identify which path was wrong. A subsequent two-package transaction attempted to validate both placements before commit. The field network evidence above is independent of this installation change.

The [isolated placement check](https://github.com/KatheJin/StatusMonitor/actions/runs/48810725911) found both executables, all 1,385 previous files and registration pointing to the new folder. The [two-package transaction](https://github.com/KatheJin/StatusMonitor/actions/runs/48812238580) preserved 0.3.2 after its postcondition failed. A [separate keep-data removal](https://github.com/KatheJin/StatusMonitor/actions/runs/48811595949) cleared the predecessor registration and files. The candidate uses an in-place transaction for upgrades and offers a guided keep-data uninstall followed by a fresh install for folder changes. A new folder selection leaves the previous program available until the user confirms uninstall. No private data is removed by that selection. The standard-user CI covers the upgrade, injected rollback, move instructions, history continuity, shortcuts and explicit data removal.

An [in-place rollback rehearsal](https://github.com/KatheJin/StatusMonitor/actions/runs/48815404296) exposed a second issue. The old executable and version registration returned after the forced failure, but the next keep-data uninstall returned MSI 1612 (installation source unavailable). The 0.3.2 bootstrapper removes its extracted source after setup. The candidate schedules predecessor removal after the new MSI's execution phase and before final commit. The regression continues from the failed upgrade into a real keep-data uninstall and checks the full installed payload against its portable manifest after an in-place upgrade.

## Installed visual checkpoint

The [original PNGs and capture provenance](https://github.com/KatheJin/StatusMonitor/tree/ce8aec9e8112be35e4fe0b58873205ec8930fe7d/evidence/desktop-033) came from the [installed Windows 11 client run](https://github.com/KatheJin/StatusMonitor/actions/runs/48815297609) using the verified x64 distribution from PR test merge `dbc9d40`. The four wizard pages are 816 × 539 physical pixels. The desktop captures cover its native caption, a completed offline run, history, guidance, remote tests, settings and the 680 × 590 compact view. The runner reported 96 DPI and lacked a usable scale selector. Actual high-DPI scaling, mixed-monitor transitions and the Windows 11 Snap flyout remain field checks. This checkpoint predates the installer sequencing change and the plain-language revision to the scope and outcome of local checks.

## Caption and setup regression

[Run 48817309841](https://github.com/KatheJin/StatusMonitor/actions/runs/48817309841) passed the 0.3.2 rollback, subsequent uninstall, relocation and payload checks before timing out on the accessible Maximize name. An isolated WinForms fixture using the production caption showed the label in-process and an icon character through a separate UI Automation client. The caption now draws the glyph separately and exposes the translated action through both native text and AccessibleName. The external fixture observed the correct names and Windows zoom state in both directions. Its 120 DPI applies only to the fixture.

The hosted installation suite retains the original name check. It checks native caption hit regions, system menu entries, double-click, and the owned WinForms button with the corresponding Windows zoom state and name after each action. Setup acceptance switches all three languages, exercises both Finish choices and checks the launched executable and empty history. Reopening the same version and choosing Exit must leave the app closed. Physical dragging, edge resizing, keyboard and Snap interaction across displays still need operator observation.
