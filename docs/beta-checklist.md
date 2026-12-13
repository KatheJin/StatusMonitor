# Task 022B · Public beta qualification

**Publication is pending.** [PR #62](https://github.com/KatheJin/StatusMonitor/pull/62) starts at [PR #61](https://github.com/KatheJin/StatusMonitor/commit/03a93aa334200731874187e0f9ce05bb860609e5). The proposed GitHub pre-release name is `v0.3.6-beta.1`. The installed product displays 0.3.6. Setup treats matching versions as already installed or repairable and derives the product identity from the version. Reusing 0.3.5 would strand existing RC users on the previous wording.

[Release notes draft](beta-notes.md) · [Three-language user guide](windows-desktop.md) · [Monitoring architecture](desktop-035.md) · [V3 contract](network-product-ai.md)

## Operator evidence

These are operator-reported Windows 11 observations from **0.3.5**, separate from CI and from qualification of the corrected build. Only aggregate results are retained here.

| Trial | Observed result | Scope |
| --- | --- | --- |
| Upgrade and specified website | Upgrade succeeded and a public website check succeeded | One operator environment |
| Host counters | 60/60 samples over 15 minutes and 6/6 over 60 seconds | 100% sample coverage in each window. Individual counters may need two readings. |
| Public monitoring | 120/120 samples over one hour, no gaps, 120 successful HTTPS checks | One authorized endpoint and time window. No inference about other traffic or longer operation. |
| History | Timeline, statistics and baseline displayed normally | No estimate of diagnostic accuracy |
| Real OpenAI V3 | Per-item validation passed with historical counts, 378 input tokens, 300 output tokens and 5,692 ms elapsed | Local knowledge was retrieved and stayed on the PC. Joint live use of window statistics and retrieved guidance remains unverified. |
| Prior 0.3.4 Codex client | Two granted reports were read and compared. Revocation blocked all three views of the revoked report while the other remained readable. | The operator removed a leading argument space. No change to the server, grants or launcher in this task. |

## Screenshots

[Overview](images/desktop/036-overview.png) and [live monitoring](images/desktop/036-monitoring.png) were captured from the **portable 0.3.6 window** by Windows UI Automation on an isolated x64 runner during [the first PR build](https://github.com/KatheJin/StatusMonitor/actions/runs/49109438692/job/151065571994). The tested PR integration revision was `e15085ec4a87a267db0bc5f58c21ebbbe4d43a62`. The endpoints were numeric loopback fixtures. The trend shows the first valid CPU delta. These are original PNGs reviewed for identifying content.

| Image | SHA-256 |
| --- | --- |
| Overview | `68122d3186c8cc92fc044ae40d1612c3680c6c7dbee60d433e845fef0845a11f` |
| Monitoring | `1c88d10e2621b01703b4120da542f725325030b7b4e5c3bd44d0fe0e1738fb5d` |

For the **exact candidate**, select the matching main push in [Windows CI](https://github.com/KatheJin/StatusMonitor/actions/workflows/desktop.yml?query=branch%3Amain). Use desktop-installer.png, desktop-installed.png, desktop-installed-monitoring.png and the desktop-screenshots-and-measurements archive. The archive also contains the setup location, progress and completion pages. CI evidence expires. Preserve relevant screenshots alongside the candidate and keep raw test diagnostics out of public assets.

## Safety review

- The release changes the monitoring summary and constrained V3 wording. Public success counts include HTTP 2xx and 3xx over HTTPS. Error counts include earlier failures such as DNS, so they are check outcomes, not a count of HEAD requests sent. Unknown echoes are excluded. The test matrix covers zero, some and all replies, unavailable ICMP, mixed web outcomes and local scopes.
- Windows uses the existing per-launch loopback capability, per-user private store, explicit traffic budget, current-user DPAPI and one-use sender journal. No automatic probe, credential access, data upload, model call or expanded sharing is needed for this release check. Do not override OS security controls.
- The [previous dependency review](release-candidate.md) and the current build use identical Windows wheel pins and frontend lockfile. The [PyPA advisory changes through December 10](https://github.com/pypa/advisory-database/compare/dbd0d9403155cc99c88e90d201823fbe39a767a6...bed79cecc7930305e85125904a36601940e146e9) affect orjson and praisonaiagents, neither shipped. This comparison covers a bounded snapshot. It cannot exclude future advisories or issues in other ecosystems.
- Build inputs are restricted to selected modules, scripts, curated knowledge, the desktop frontend and pinned runtimes. Verification checks file identities and rejects unexpected files, duplicate names, database signatures, common key formats, user paths, application contact addresses and private or experimental file types. It also examines the embedded standard library and native license archives. Installed files are compared with the portable hashes and the maintenance executable is screened separately. These checks detect specific patterns. They cannot prove that arbitrary binary content is free of sensitive information.
- Project code uses [MIT](../LICENSE). Keep [upstream notices](../THIRD-PARTY-NOTICES.md), the Microsoft Windows binary terms and the standalone notice ZIP together with the programs. The source-lock inventory includes optional components. The [OONI research corpus](../demo/public_network/data/NOTICE.md), production stores, trial fixtures and internal study data are excluded.

## Review of the blocked archive

The first distribution scan [stopped before installation](https://github.com/KatheJin/StatusMonitor/actions/runs/49110498515/job/151071145833). An [independent pass over those exact inputs](https://github.com/KatheJin/StatusMonitor/actions/runs/49111663971/job/151072615561) classified six upstream files. The HTTPX and HTTPX2 URL helpers contain the same documentation example. Pydantic's network types have four example URL prefixes. Cryptography, pydantic-core and rpds contain the same GitHub-hosted runner build prefix. These matches were checked by digest against the example sources and the generic runner prefix. No profile or credential text is reproduced here.

The [verifier](../desktop/installer/verify.py) binds each of those files to its exact path and full SHA-256 in addition to wheel archive pins. Any change requires review. No exception applies to another path, nested file or future version with different contents. Synthetic tests cover all three boundaries. The inspection task is absent from the shipping workflow.

## Candidate verification

Use the workflow results for the actual revision as the evidence record. Never promote an earlier PR build or a later rebuild under the same checksum.

1. Require a reviewed head, current base, Protect main checks and every other automated job green. Record the merge SHA and verify both main workflows, including all seven regression jobs and both Windows jobs.
2. Confirm the original 0.3.5 Setup digest `3e0cd109fdd25256b709c135cd3e399c3fa65f6a84fe306fc8d1fecba9828b3d` and the original-input acceptance entry. A generated fixture alone cannot establish the archived upgrade. Check deferred rollback, subsequent removal, keep-data relocation, repair, upgrade, unchanged series, logical restore and isolated purge.
3. Use StatusMonitor-Windows-distribution from that main run. At the matching checkout run `python desktop/installer/verify.py DISTRIBUTION MERGE_SHA`. Compare build-source.json, portable version.json, recorded asset hashes, the raw download digests and SHA256SUMS.txt. Check that the verifier and installed inventory passed. CI archives may require login and expire after 30 days.
4. Keep exactly the five files listed in the [draft](beta-notes.md) for publication. Exclude intermediate archives, fixtures, logs and diagnostic data. If any byte changes, repeat acceptance for a new identified build.

## Final operator checklist

- [ ] On a disposable standard-user Windows 11 x64 profile with WebView2 and no developer tools, verify the hashes and observe reputation prompts. Check keyboard navigation and the three languages. Run the extracted portable copy and Setup separately.
- [ ] Verify an offline check, a stopped monitoring session, the retained session after reopening, history export, logical backup, keep-data reinstall and restore. Reserve destructive removal for disposable data. On a real 0.3.5 upgrade confirm existing history and monitoring remain visible. Use a retained public session to inspect the HTTPS-first wording without making a new request.
- [ ] Review the unsigned program, notices, evidence and limits. Disclose physical suspend and route changes, VPN and proxy paths, clean offline operation, high and mixed DPI, power loss, full disk, prolonged use, and live V3 with retrieved knowledge as unverified where applicable. Machine-wide installation is unsupported. New public probes and paid requests require separate consent.
- [ ] Obtain explicit operator authorization for the exact commit, hashes, tag and GitHub **pre-release**. No release or tag is part of preparation. Only after publication verify anonymous downloads and hashes.
