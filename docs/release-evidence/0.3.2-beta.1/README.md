# Status Monitor Desktop 0.3.2 Beta candidate

Source: b801adb5da23ba660e67e3a475e934db0a518039. [PR #57](https://github.com/KatheJin/StatusMonitor/pull/57). [Merged Windows build](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777). [Merged regression workflows](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421750).

The [candidate audit](https://github.com/KatheJin/StatusMonitor/blob/b801adb5da23ba660e67e3a475e934db0a518039/docs/desktop-032.md) records resolved issues and field limits. The protected PR and the main revision each passed eight jobs. The MSI exercised the actual archived 0.3.1 installer. This is an unsigned candidate for Windows 11 x64 tested on a hosted Windows Server runner. The runner has developer tools, a desktop session and connectivity. The app process ran with a restricted PATH.

## Distribution

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| StatusMonitor-Portable-x64.zip | 22943541 | 3ab0b3abfd1f6c85b312b83436f02df9861d9d040c14b01ccdb9c2c57bbc84e9 |
| StatusMonitor-Setup-x64.exe | 22681088 | b611fc42c3e6bd2baae2ec5d9b77bb37c8c70329e34371128a761b1779b55168 |
| Third-Party-Notices.zip | 295198 | 82b7030519a8f64ee7c5d72fefa312af8f3c68430e0e17a4fdf7e9186e904ea7 |
| build-source.json | 1085 | 988edeb117dc59adaa89a7acbb2c65936715d3d1fcbb81687db00663d6628be3 |

The build verified 4 outer asset digests and 1383 portable file digests. The checksum and build-source files in this directory are the original files from that run. Single-file downloads below are authenticated candidate artifacts and expire according to the Actions retention policy.

- [Third-Party-Notices.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777/artifacts/16460555537)
- [StatusMonitor-Portable-x64.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777/artifacts/16460355743)
- [StatusMonitor-Setup-x64.exe](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777/artifacts/16459034668)
- [build-source.json](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777/artifacts/16459019678)
- [SHA256SUMS.txt](https://github.com/KatheJin/StatusMonitor/actions/runs/48653421777/artifacts/16458754704)

## Installed application

| Overview | Setup |
| --- | --- |
| ![Installed overview](desktop-installed.png) | ![Install wizard](desktop-installer.png) |

| Remote tests | Settings |
| --- | --- |
| ![Remote tests](desktop-installed-remote.png) | ![Settings and data management](desktop-installed-settings.png) |

The four unedited captures were checked against the original hosted artifact. The setup field contains a synthetic path. The installed window had empty history and no real node or credential.

## Installation acceptance

- Setup rejects writable-by-others program folders before registration
- Native setup review and back navigation before installation
- Verified original 0.3.1 setup from PR #56
- Per-user first install, start/desktop shortcuts and portable history continuity
- Installed window completed a loopback run and blocked a simultaneous upgrade
- Insufficient space, incompatible schema and in-use file rejected before upgrade
- Connected read-only MCP session blocks changes and releases guard on disconnect
- Deferred MSI failure rolled back the old product, files and registration
- Upgrade committed and the installed maintenance executable changed version
- Major upgrade, downgrade rejection and same-version file repair
- Logical backup and atomic restore, revoked grants, inert accounting, retained uncertain dispatch
- Windows Installed apps command removed the custom-location program, registration and shortcuts
- Keep-data uninstall, reinstall, explicit private-data removal and 8770 isolation
- User-selected new folder on a fixed drive outside the profile
- Native Save dialog exported the selected offline report
- Fresh RC setup, empty first launch, completed offline run and clean removal

## Measurements

At 96 DPI the normal window measured 1024x720 and the compact window 680x590. The portable app reached controls in 7.87 seconds and reopened in 2.82 seconds. Following a test, 9 processes used 448.4 MiB in aggregate. Across the 30-second idle sample their cumulative CPU increased by 0.094 seconds. WebView2 shared pages may be counted more than once. These are short hosted-runner observations.

## Scope and remaining gates

The regression job reported 930 passed, 5 skipped. The third-party inventory enumerated 38 Python distributions, four frontend packages, CPython and Microsoft SDK notices.

The SSH test used fresh agent and host keys and authenticated a loopback-only daemon on one Linux runner. The AWS adapter used mocks. Separate fixtures exercised receipt checking and bounded local traffic. The operator previously verified history and JSON export on Windows. Their original resolver condition has no confirmed root cause. A standard-user Windows 11 trial, mixed-monitor DPI and longer use are still valuable. Real VPN/proxy paths, real model billing and two independently located observers require separate operator authorization.

The owner selected MIT for original code. The distribution includes upstream notices, inventory and source information. OpenSSH and the AWS CLI are optional external clients. No public release or tag was created. The operator can use the release notes at the merge and attach the five individual distribution files after deciding to publish.
