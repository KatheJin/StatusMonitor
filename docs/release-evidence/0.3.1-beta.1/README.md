# Status Monitor Desktop 0.3.1 Beta candidate

[PR #56](https://github.com/KatheJin/StatusMonitor/pull/56) merged at [655f819c0ec37e0d7a0ce48148805a7af4d083de](https://github.com/KatheJin/StatusMonitor/commit/655f819c0ec37e0d7a0ce48148805a7af4d083de). Both the [PR Windows job](https://github.com/KatheJin/StatusMonitor/actions/runs/48620598932) and its [seven regression jobs](https://github.com/KatheJin/StatusMonitor/actions/runs/48620599010) passed. The exact merge was rebuilt, installed and tested in the [main Windows job](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572). Its [seven companion jobs](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463576) also passed. No public tag or Release was created for this qualification.

## Tested files

The offline verifier checked all four release assets and 1,380 portable file hashes. The portable folder has 1,381 files including its manifest, and expands to 55,271,387 bytes. [SHA256SUMS.txt](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16444771691) accompanies the four files. GitHub Actions access and retention apply until an operator approves a public pre-release.

| File | Bytes | SHA-256 |
| --- | ---: | --- |
| [build-source.json](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16443807688) | 1,085 | `f9bd894b4f73b878e7010f9fd841fe4776630a1e8e5560abd2734342b0ba7e82` |
| [StatusMonitor-Portable-x64.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16445152356) | 22,927,106 | `2fe043ba213cd944f9dfebae42e2252e6bfa3dc8edba72b04d70cbd700495aca` |
| [StatusMonitor-Setup-x64.exe](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16445256514) | 22,459,392 | `6638322fe01d640d89292f5de1f2c4cf6a694ac6b1109e66b00ef5580422c08a` |
| [Third-Party-Notices.zip](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16444236766) | 295,225 | `d2069fcc67d1564bae4228e556e499fb833132c312109abcf3fe2bac8a0f20a9` |

## Windows acceptance

The actual PR #55 installer was verified by SHA-256. The RC ran on a disposable Windows Server 2025 runner with a restricted child PATH, offline loopback fixtures and synthetic private data. All 14 installation and recovery assertions completed.

- Setup rejects writable-by-others program folders before registration
- Verified original 0.3.0 setup from PR #55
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
- Native Save dialog exported the selected offline report
- Fresh RC setup, empty first launch, completed offline run and clean removal

The native app tests also exercised first launch, history after reopen, localized controls, reduced window size, current-user DPAPI with dummy material, mock AI, MCP and cleanup after normal and forced exits. The recorded windows were 1024x720 and 680x590 at 96 DPI. [Screenshot and measurement archive](https://github.com/KatheJin/StatusMonitor/actions/runs/48622463572/artifacts/16443822583)

![First launch of the extracted portable application](desktop-first-run.png)

![Native setup with a generic selected destination](desktop-installer.png)

The reviewed PNG files have SHA-256 `36af611418daa5bb412889b99dd9330beb4fb66936b88436b987ec9c9b60078d` (application) and `c9d5769274c2b484c2d05f52fd09a25208369cab04e48f4ac2e76ed40b4ddd66` (setup). The screenshot shows an example folder selected for capture.

| Hosted measurement | Result |
| --- | ---: |
| First controls / reopen | 7.502 s / 2.863 s |
| Combined working set at first controls / after a test / after 30 s idle | 406.7 / 444.6 / 440.1 MiB |
| Processes after test / after idle | 9 / 9 |
| Cumulative process-tree CPU after test / after idle | 8.5 / 8.5 s |

These measurements cover one hosted run. Shared pages can count more than once in the aggregate working set. The [audit](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/docs/release-candidate.md) contains the independent 300-run SQLite and worker retention observations and the remaining field limitations.

## Regression, licensing and promotion

The main Python suite reported 919 passed, 5 skipped, and 1 warning. Five frontend unit tests and ten browser tests passed. The pipeline also qualified PostgreSQL migrations, fault experiments, observer deployment, Windows runtime and optional MCP on both operating systems. Local validation included 69 focused Python tests, five frontend tests, TypeScript and a Vite production build. The synthetic verification fixture accepted the correct file count and rejected a changed count using the actual updated CA bundle.

The [audit](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/docs/release-candidate.md) records the trust-store update, export integrity, installer permissions, DPAPI staging cleanup, distribution and UI findings. [MIT](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/LICENSE) applies to the project's own work. The [third-party terms and inventories](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/THIRD-PARTY-NOTICES.md) accompany the five-asset release plan. There is no identified material license conflict in the audited payload.

Before public promotion, an operator must exercise an unsigned build on a clean Windows 11 x64 standard-user account and approve publication. Actual paid BYOK, real VPN and proxy paths and paired Windows–EC2 measurements remain separate field trials. The [release procedure](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/docs/release-candidate.md#build-and-promote) selects the exact tested bytes, proposes **v0.3.1-beta.1** as a pre-release and verifies signed-out direct downloads after publication. [Draft user release notes](https://github.com/KatheJin/StatusMonitor/blob/655f819c0ec37e0d7a0ce48148805a7af4d083de/docs/beta-release-notes.md)
