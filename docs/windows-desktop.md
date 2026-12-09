# Windows desktop Alpha

Extract the whole StatusMonitor-win-x64.zip folder, then open StatusMonitor.exe under a standard Windows 11 x64 account. Keep the folders beside the executable. Windows supplies .NET Framework, Windows PowerShell 5.1 and the Evergreen WebView2 Runtime. An enterprise image missing WebView2 must have it provisioned by its administrator. The Alpha does not install software, elevate, start a service or register for startup.

Select a language, leave **Loopback lab** selected and choose **Start test**. Host and route reads and local ICMP/HTTP fixtures work offline. Open the progress, evidence, test history and local checks in the same window. Select gateway or single internet test to see its targets, method and scope, then grant one run. Internet mode is capped at one accepted run per launch. History, language changes and opening reports are passive. Missing counters and blocked collectors remain missing. The existing collector checks Windows PowerShell policy and signatures. A downloaded unsigned collector can be denied by policy. Preserve that outcome.

### Storage and export

The app creates its own protected folder under the current user's Local AppData, named **StatusMonitor Desktop Alpha**. History/network.db is a rollback-journal SQLite archive with application ID 0x534D4E44 and schema version 1. The app retains the newest 20 runs, spaces starts by 60 seconds and caps SQLite at 32 MiB. New tests require 32 MiB free. A writer lock and a session mutex prevent concurrent writers. Startup verifies the archive and marks an unfinished run interrupted. A lock, incompatible version or damaged archive may prevent startup. Preserve the original for recovery. No production or development archive is discovered or migrated.

Export a selected report to JSON with **Export report** and the Windows Save dialog. Export includes measured addresses and interface details. Choose a private destination. For a full backup, close the app normally, confirm its engine has exited and copy History/network.db to private storage. If a journal is present after a crash, preserve the entire History directory together before recovery. For a version-1 restore, close the app, retain a copy of the current archive, and copy a known-good closed version-1 desktop database into the app's own empty History directory, inheriting its private permissions. Never overlay a journal from another snapshot. Exported JSON is for reading. Installation, automated migration, repair, uninstall and restore tooling belong to 021B.

### Optional features

Local runbook search and deterministic suggestions, simulated AI and a minimized product request preview run locally. The Alpha does not enroll a BYOK key or send a paid request. The 8770 sender grants depend on its fixed port, exact history path, separate journal and current-user DPAPI store. The desktop does not reuse these grants, files or sender. A future packaged sender needs its own key enrollment, preview, one-time journal and independent child entry point.

To read independently saved references, launch the executable with `--reference-pilot DIRECTORY` or `--reference-pair TRIAL_DIRECTORY POLICY_FILE`, with the window closed. Supply only explicitly selected files of the documented formats. Import validation and clock/ticket rules match 8770. Unavailable or historical references remain marked. The desktop never arms or contacts AWS.

The optional MCP server from PR #51 stays off. The Alpha does not include its SDK. The planned optional desktop distribution will carry its own pinned SDK and a stdio launcher taking explicit run IDs in the desktop archive. It will not open a port or share runs on desktop startup.

### Build and distribution

| Capability | Development 8770 | Portable Alpha |
| --- | --- | --- |
| Local diagnostics and saved history | Startup profile and private development archive | Window mode selector, app-owned history, JSON export |
| Three languages, evidence quality, local runbooks | Available | Same React report and deterministic rule engine |
| Gateway and ordinary internet tests | Startup option and explicit action | One-click selection followed by an explicit grant and Start; internet capped at one run per launch |
| VPN/source binding and proxy comparison | Specialized startup profiles | Deferred |
| Model unavailable | Local checks and optional mock/sender | Local checks, mock fallback and product preview; credential enrollment and paid sending deferred |
| Historical AWS reference | Explicit pilot, pair or isolated study at startup | Explicit pilot or selected pair, read-only |
| Read-only MCP | Separately installed SDK and grants | Optional launcher design; SDK packaging deferred |
| Distribution | Developer checkout and toolchains | Portable x64 ZIP, bundled interpreter and UI |

The hosted Windows rehearsal runs the real development Dashboard on 8770 using a disposable history. It exercises the standalone window in parallel, verifies the 8770 history stays empty, checks a reserved 8766 socket, and measures the app process tree. Ready time is measured from process spawn until the report controls load. Working set is the sum across sampled processes and can double-count shared pages. CPU seconds are cumulative since launch. The hosted system includes development tools and has an uplink. Acceptance restricts the app's PATH, drives loopback fixtures, and checks browser destinations. A physically disconnected Windows PC and coexistence with the operator's actual monitoring stack remain field checks.

The Windows job builds the existing React components with the repository npm lock, then compiles a small x64 WinForms host using the Windows Framework C# compiler. It vendors the official CPython embeddable distribution and pinned wheels. The application uses an actual app-local python.exe, so the existing isolated DNS helper can start with the same interpreter. Python's _pth file restricts module search. The native window supplies the engine with only system paths and inherited collector policy. Its single prebound loopback socket, random window secret and navigation boundary restrict the HTTP interface. The window waits for Uvicorn readiness. A Windows Job Object closes the engine and its descendants on window exit or host failure.

PyInstaller supports standalone bundles under its bootloader exception. Frozen executables need explicit dispatch for interpreter-style child commands. pywebview supports Windows freezing and also uses a native browser engine. The app-local CPython distribution plus a direct WebView2 host lets us preserve those child commands and own the window's lifetime, permitted origin and private pipe without another Python GUI stack. WebView2 Evergreen is supplied by Windows and serviced independently. The Alpha is a portable developer evaluation artifact; the project owner has not chosen a repository-wide software license. No redistribution rights to third parties are granted for the project code here. The package includes CPython's license, wheel license files and WebView2/React/lucide notices. No OONI corpus, experimental receipt, monitoring database, external model or key is distributed.

Build on Windows x64. Install the workflow's pinned Python and Node toolchain, run `npm ci`, `npm run typecheck` and `npx --no-install vite build --config vite.desktop.mjs` in web, then run `python desktop/build.py NEW_OUTPUT_DIRECTORY` at the repository root. The output contains the portable zip, its SHA-256, build metadata and a per-file checksum manifest inside the program folder. The acceptance job uses the extracted archive and a disposable runner profile. A clean standard-user PC without developer tools and a disconnected physical adapter still require operator acceptance.

Official references: [CPython embedding](https://docs.python.org/3/using/windows.html#the-embeddable-package), [PyInstaller licensing](https://pyinstaller.org/en/stable/license.html), [pywebview freezing](https://pywebview.flowrl.com/guide/freezing), [WebView2 distribution](https://learn.microsoft.com/en-us/microsoft-edge/webview2/concepts/distribution), [SDK license](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3537.50/License).
