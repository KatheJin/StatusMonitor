# Status Monitor contributor guide

Read [the handover](docs/handover.md) for the current installation, evidence and component map, then [the roadmap](docs/development-plan.md) for the active task and its acceptance criteria. Stage-specific instructions in old plans describe the experiment or deployment named there. A completed pilot, example command or prior approval grants no new permission.

## Working safely

- Check the current branch, working tree, actual remote main and latest checks before changing files. Preserve existing edits, stashes and research archives. Distinguish the source version from each deployed component.
- Start with local, credential-free work. Use loopback fixtures, disposable databases and unique test projects. Inspect the installed runtime with `scripts/local-runtime.ps1 Status` when needed. A CI run or merge does not authorize a deployment, a service restart, a migration or a change to enrolled targets.
- Require specific operator approval for real public probes, VPN/proxy/DNS changes, AWS operations, paid calls or real data transfers, credential access, and changes to installed services, permissions or private storage. Keep keys, raw histories, receipts, backups and private paths out of Git, logs and screenshots. Preserve uncertain dispatch records.
- Report which results came from unit tests, simulations, isolated real traffic, real operator trials or read-only checks. Keep observer, target, network path and shared host evidence distinct. Preserve time, method, missing values, counterevidence and unknown root cause across translations. Keep frozen research material reproducible.
- Document operator-facing changes in the relevant existing runbook. Keep the repository documentation in English and the product's zh-CN, ja-JP and en-US interfaces aligned. Reference [the separate OONI data notice](demo/public_network/data/NOTICE.md) when reusing adapted measurements.

## Delivering a change

Use a topic branch and a PR into `main`. Review the staged paths, tests and diff for secrets or private data, then review the PR diff at its exact head. Follow **Protect main** as enforced by GitHub. Keep the branch current with the base when required, wait for required checks, and investigate any other failing run. Use a merge commit after approval to merge. Never bypass protection, force-push main or treat a rerun as a root-cause fix. Verify the merged SHA, main CI and a clean, fast-forwarded local main. Report any outstanding gate.
