# Desktop 0.3.2 qualification

Baseline: 0.3.1, PR #56, 655f819c0ec37e0d7a0ce48148805a7af4d083de. The operator confirmed a clean local main, history persistence and JSON export. The private 04:46 report remains with its owner. Their observations were three gateway replies, median 1 ms, zero loss, two resolver deadlines roughly four seconds apart and no completed TCP, TLS or HTTP attempt. Total duration was about 25.4 s. The underlying resolver failure is unknown.

## Design specification

Use a flat, original continuous S with two endpoint nodes, white on an indigo tile. Generate native multi-resolution ICO and PNG from one geometry. Use the same artwork in the shell, setup, maintenance, shortcuts and README. Keep the 16 px silhouette legible without text, gradients or shadows.

| Role | Value or behavior |
| --- | --- |
| Canvas / navigation / surface | #F7F8FB / #EDEFF5 / #FFFFFF |
| Brand / ink / secondary ink | #4656C5 / #202432 / #51576A |
| Divider / selected surface | #D5D9E5 / #E1E4FA |
| Success / warning / failure | #166544 / #8D5100 / #AB3141 on pale status surfaces; accompany color with text or an icon |
| Type | Segoe UI Variable or Segoe UI, with OS CJK fallbacks; sentence case, tabular numbers for measurements |
| Structure | Light navigation rail, clear page heading and single primary action. A compact result strip shows measured latency, loss and response time with units. Unmeasured values use a dash and explicit label. Keep detailed stages and imported evidence expandable. |
| Interaction | Visible 2 px indigo keyboard focus, readable disabled text, system high-contrast overrides. Controls wrap at compact widths. Keep native pickers and confirmations; apply shared palette and icon to app-owned dialogs and setup. |

## Checkpoints

1. Resolver deadline versus execution failure, scoped repeat authorization and visible cooldown.
2. Owner-managed node transport, endpoint restrictions, paired receipt verification and durable history. Exercise local fixtures and mocked cloud dispatch only.
3. Desktop comparison, language, scoped targets and settings maintenance entry points.
4. Apply the visual system to the native and web surfaces, installer and icons. Verify using the installed package.
5. Build 0.3.2, test upgrade, rollback, repair and removal, verify checksums, save actual screenshots and review the exact merge. Publication and real cross-network trials require separate authorization.

The resolver previously gave process startup and the OS lookup a single four-second budget. The new helper starts an eight-second lookup deadline after interpreter startup. The independent twelve-second process watchdog reports startup, execution or worker errors separately. These bounds and the sanitized operator observation do not establish the cause on the operator's machine. Desktop users can authorize another check after the shared sixty-second cooldown; the development service retains its existing one-shot policy. Local focused suites recorded 35 passes and two sandbox private-ACL failures; the hosted suite covers these cases.

Checkpoint 2 used a per-key forced SSH command with a pinned Ed25519 host key and an owner-reviewed website catalog. The optional SSM adapter selects only the pinned document, one instance and one command invocation. Checks reuse paired tickets, bounded HEAD, the node ledger and receipt validation. Eight new tests plus 47 existing observer tests passed with synthetic inputs. Real remote networks remain untested.

Checkpoint 3 connected node management, progress, individually timed results and historical comparisons to the native UI and the existing report store. Settings now hands backup and restore to the guarded maintenance transaction after window shutdown and exposes the installed maintenance and removal entry points. TypeScript compilation passed.

Checkpoint 4 applies the shared desktop/theme.json palette to the React shell, WinForms startup, app-owned dialogs and the two-step per-user setup. The S route and its endpoint nodes are rasterized at seven icon sizes for Windows and the README. Setup previews the destination and shortcut choice before committing. New subfolders can receive a private ACL when their parent permits creation; the writer, ownership, ancestor replacement and redirection checks still apply. The Windows job captures the actual installed 0.3.2 overview, remote page and Settings, and retrieves the hash-identified original 0.3.1 installer when available.

## Beta promotion

Proposed first public tag: `v0.3.2-beta.1`. After the protected merge, use the successful Windows push run for that exact merge. Verify the four listed assets against SHA256SUMS.txt and match build-source.json to that merge. Retain the checksum file with them. The setup and portable downloads are the final single files. Attach them, the checksum list, Third-Party-Notices.zip and build-source.json directly to a draft GitHub pre-release. Use the [release notes](beta-release-notes.md) and the [existing promotion procedure](release-candidate.md). The operator controls public publication and repository visibility.

The owner approved MIT for project-owned material. The new node transports use standard-library modules and call separately installed OpenSSH or AWS CLI. Neither client, private keys, node settings nor operator measurements are bundled. The existing distribution inventory, runtime terms, source obligations and package manifest checks also apply to this candidate.

A physically clean Windows 11 standard-user installation, mixed-DPI display/assistive technology, the original resolver conditions, real VPN/proxy paths, an authenticated paid model request and an independently operated cross-network SSH or Windows–EC2 comparison remain field trials. The locally exported report confirms history/export only. Clock alignment needs independently justified bounds at both locations.

## Qualification findings

- High, corrected: the setup window exited during construction when .NET Framework converted a compressed small ICO frame to a bitmap. The disposable Windows installer job caught it. An isolated constructor test with a synthetic registry lookup reproduced the System.Drawing exception. Small and intermediate frames now use 32-bit Windows DIBs with transparency masks, with a compressed 256 px frame. The same constructor test passed after the change.
- Medium, corrected: an incomplete resolver worker payload could look like a DNS measurement. Timings must be finite and nonnegative, a successful reply needs a valid IPv4 address, and a failed lookup must have an explicit null address. Five resolver-focused tests passed using synthetic inputs.
- The desktop comparison qualification includes a fresh OpenSSH daemon, key-only client and SSH agent on loopback, strict host identity verification, a forced JSON health request and rejection of an unapproved ticket before DNS. This is real SSH on one hosted Linux machine. The AWS adapter tests are mocks. The separate observer suites exercise the paired contract and isolated network fixtures.

## Installed product evidence

[Windows run 48648837392](https://github.com/KatheJin/StatusMonitor/actions/runs/48648837392) exercised the protected PR's test merge 11044cbb14d70019ae1290e8c603a626bd58c172. Its 15 installation checks passed. They covered the original 0.3.1 setup verified by SHA-256, in-use upgrade refusal, rollback after a deferred MSI failure, downgrade refusal, same-version repair, both uninstall modes, logical recovery and a new installation on a fixed drive outside the profile. The installed window completed the offline demo and exported the report. A separate disposable development instance remained on port 8770.

These are unedited PrintWindow captures of that build. The installer location is a synthetic display value. The application views come from the installed EXE with an empty test history. No node or model credential is configured.

| Installed overview | Setup |
| --- | --- |
| ![Installed overview](images/desktop/032-installed.png) | ![Setup wizard](images/desktop/032-installer.png) |

| Remote tests | Settings and data management |
| --- | --- |
| ![Remote tests](images/desktop/032-installed-remote.png) | ![Data management](images/desktop/032-installed-settings.png) |

On that runner the portable window reached its controls in 6.85 s and reopened in 2.41 s. At 96 DPI the normal window was 1024 × 720 and compact mode measured 680 × 590. After a test the process tree contained nine processes with an aggregate 455.5 MiB working set. During the thirty-second idle sample its cumulative CPU increased by 0.078 s. These measurements include automation and WebView2 shared pages. Long-duration physical-PC behavior remains unmeasured. Use the successful main push run for final distribution checksums.
