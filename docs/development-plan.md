# Product roadmap

## Task 026H · Evaluate saved-history tool selection

Replay [synthetic decision paths and injected SDK faults](model-evaluation.md). Check independently reconstructed evidence, matched gateway gaps, authorization, cancellation and cost reservations. Keep the desktop rules unchanged. Any live evaluation requires separate approval.

## Task 026G · Ask about a saved interval

Use [local rule analysis](windows-desktop.md#analyze-one-saved-selection) to review a closed session. Test changed and missing gateway readings, UTC boundaries, evidence references, cancellation and the original Windows package on synthetic recordings. The optional in-memory Responses test covers protocol handling. Live model selection and deployment remain outside this review.

## Task 026E.1 · Windows history client acceptance

The [hosted Windows check](task-026bcd.md#hosted-windows-history-check) follows a synthetic selection through the native clipboard, scoped reads, live revocation, regrant and shutdown. A successful client read does not establish autonomous tool use or qualify an installation.

## Task 026E · Local history client review

Review [history sharing in the desktop guide](windows-desktop.md#connect-a-local-history-client) and [the offline client checks](task-026bcd.md#local-history-client-checks). Keep synthetic stdio verification separate from unmodified package acceptance and model-driven tool selection.

## Tasks 026B–D.4 · History reliability and integration checks

Review [saved evidence, scoped stdio access and calendar comparisons](task-026bcd.md) alongside the [desktop controls](windows-desktop.md). This branch uses synthetic archives for local verification. Native distribution, external client acceptance and live model work remain separate.

## Task 026A · Offline evidence and decision tests

The [offline verification guide](task-026a.md) covers the [shared read contract](evidence-query.md), synthetic fixtures and a removable decision harness. Real history access, local protocol integration and model providers remain separate work.

## Task 025 · Monitoring, review and symptom-based checks

Review candidate 0.4.2 using [the acceptance criteria](task-025.md) and [Windows guide](windows-desktop.md). The starting point is PR #65 with #64 included. Scope covers 025A–E. Download entry points, About and README changes (025F) remain separate. Keep the public beta unchanged.

## Task 024 · Desktop usability, network diagnosis and performance

Review candidate 0.4.1 against [the interpretation rules and test matrix](task-024.md). Check native caption behavior and the monitoring workflow, deterministic offline reports, paired whole-tree measurements and the product comparison. Keep public 0.3.6 intact. Physical Windows checks and operator approval are separate from CI.

## Task 023 · Long-term network quality monitoring

The desktop candidate is 0.4.0 on top of PR #63. The [operator guide](windows-desktop.md) describes what is available in this branch. The public download remains 0.3.6 Public Beta 1. Merge and publication are separate operator decisions.

- A. Default to running until stopped. Expire observations by age, retain committed data across exit and keep fresh grants independent of recovered sessions.
- B. Capture brief faults on a shared clock using independently bounded lanes. Distinguish observer, LAN, shared path, destination and absent evidence.
- C. Preserve recent raw readings and event context alongside minute trends. Compare compatible sessions and export defensible local evidence without a model.
- D. Surface monitoring on Overview. Exercise the native desktop process tree, upgrade from 0.3.6 and validate recovery in disposable CI. Record controlled versus field evidence separately.

The field gates remain a controlled operator trial on a real network, multi-day usability and resource observations, and review of a redacted handoff to a network administrator. Do not infer a conferencing problem, service quality or carrier fault from generic echo statistics.

## Desktop distribution milestone

Task 022B freezes the desktop feature set after #61. The [candidate checklist](beta-checklist.md) covers ICMP wording, HTTPS evidence, source and distribution integrity, upgrade from the original 0.3.5 and remaining operator gates. The operator subsequently published [0.3.6 Public Beta 1](https://github.com/KatheJin/StatusMonitor/releases/tag/v0.3.6-beta.1).

### Earlier checkpoints

Task 022A-5 builds 0.3.5 from PR #60 (66dc273). Checkpoints in [the desktop monitoring notes](desktop-035.md) cover A, bounded collection, B, timelines and checkups, C, grounded reports, and D, isolated Windows qualification. No live deployment or release is implied.

Task 022A-4 prepares the Windows 0.3.4 RC from PR #58. The [desktop runbook](windows-desktop.md) and [report contract](network-product-ai.md) cover one-request grounded text, visible local sources and read-only MCP compatibility. Keep the paid operator test and the actual Codex client check separate from mock and SDK evidence. The next milestone is Task 022B, subject to explicit release approval.

Task 022A-3 qualified the [Windows 0.3.3 RC](desktop-033.md) from the 0.3.2 baseline in PR #57. Public distribution and Task 022B await the final operator trial and explicit approval. The owner selected MIT for project-owned work and unsigned distribution as a pre-release. The [release audit and publication checklist](release-candidate.md) identifies the artifacts, evidence classes, outstanding user trials and publication decision.

**021B** covers the desktop workspace, OpenAI BYOK, VPN/proxy scopes, native saved-reference selection and report-granted stdio sharing. **021C** covers the installer, upgrade, uninstall, backup and recovery. See the [desktop runbook and acceptance boundaries](windows-desktop.md).

The Task 019 local reference review shipped in PR #50. Task 020 adds the [optional read-only MCP interface](active-network-diagnostics.md#optional-read-only-mcp-client) for explicitly selected saved runs. The remaining real Windows/EC2 paired trial requires operator approval. Task 021 is the next packaging milestone. Read the [component and evidence map](handover.md) before choosing a change.

| Milestone | Smallest useful delivery | Evidence required to finish |
| --- | --- | --- |
| **019 · Optional remote reference** | Start with the 8770 local result. Review its existing reference cards, importer, ticket, preflight, clock policy and isolated study. Select the smallest missing user step for reviewing an independent reference. Keep local-only diagnosis the default. Put developer SSM dispatch outside the user application. | With the same local inputs compare local-only and local-plus-reference in the isolated lab. Exercise both healthy, target 503, local-only path failure, absent/unavailable/stale result, expired/replayed ticket and unverified clocks. Show what narrowed and what stayed unknown. Open history or switch language without dispatching. Demonstrate a complete local workflow without AWS credentials or connectivity. Report real two-ended WAN acceptance separately. |
| **020 · Optional read-only MCP** | Specify a bounded query interface for minimized local results and evidence references. Implement only the tools needed for a read-only client and make the integration opt-in. | Demonstrate offline core operation with MCP absent. Test scope, limits, timeouts, redaction, arbitrary path rejection and untrusted result text. No shell, write, probe, model call or recovery authority through the interface. |
| **021 · Standalone Windows desktop** | Package the local engine, UI and required runtime/assets for a standard Windows user. Define the app-owned SQLite schema, storage locations, retention, opt-in exports and per-version upgrade/rollback. Design the desktop key store and explicit deletion/backup choices. | Install and diagnose in lab mode on a clean supported Windows VM with no Python, Docker, PostgreSQL, Node.js, cloud account or model key installed. Verify single instance, bounded storage, locked/corrupt DB handling, interrupted upgrade, rollback and uninstall with explicit keep/remove choices. Test co-existence with the operator installation without reading its private storage or claiming its ports. |
| **Release candidate** | Freeze versions, supported OS, distributable assets, dependency/license inventory and update channel. Specify package integrity, signing policy, recovery and operator support material. | Repeat clean install, in-place upgrade, repair, rollback and uninstall on supported Windows. Review loopback and process boundaries, consent, secret access/deletion, duplicate/uncertain calls, offline behavior, missing evidence and resource usage. Complete three-language first-run and accessibility/keyboard checks with a non-developer. Record unverified scenarios explicitly. |
| **Portfolio and final documentation** | Publish the install guide, architecture diagram, evidence-linked casebook, sanitized screenshots/demo and an interview walkthrough. | Show one reproducible local diagnosis, one case where a second vantage narrowed the possibilities, and one where it did not. Separate demo, controlled and live evidence. Cite actual denominators, costs and negative research results. Confirm code/data redistribution permissions before publishing an installer or data bundle. |

### Decisions before a live Task 019 trial

The local-result review step is implemented. The [8770 reference workflow](active-network-diagnostics.md#optional-independent-reference) shows the same ticket-local evidence before and after including the reference. Dashboard CI exercises this view with transfers from two internal Docker networks and a separate synthetic Windows history. Ticket expiry, replay and unverified clocks have separate fixture coverage. The real Windows/EC2 paired trial remains open.

1. Agree on the target, method, path, DNS behavior, request count, timeout, data visible at each endpoint and maximum cost. Identify who can stop the trial. Ordinary desktop users should never need an AWS account.
2. Obtain independently justified UTC error bounds on both observers, tied to the actual sampling intervals. If either bound is unavailable, show the measurements independently. Review any change to the installed guard before authorizing a paired comparison.
3. Keep the pinned EC2 setup, signed-in operator context, one-shot dispatch and product UI separate. Define how a future optional reference would authenticate results, handle abuse, protect users' egress metadata and limit costs before proposing a service.

### Task 021A portable Alpha

The [desktop runbook](windows-desktop.md) covers the Windows x64 portable archive, private SQLite history and explicitly authorized modes. Windows CI launches the extracted EXE and records the rendered application and measurements. Task 021C covers the installer, upgrade, recovery tooling and uninstall. Clean-PC and operator coexistence checks remain separate from hosted CI.

## Historical backend plan

The remainder preserves the original FastAPI milestones and their **then-current** validation status. References to missing CI, pending Docker acceptance or future observability below describe those stages only. Current operation and remaining acceptance gaps are in the [handover](handover.md).

## Repository assessment

The repository already had FastAPI, synchronous SQLAlchemy sessions, PostgreSQL
Compose configuration, Monitor CRUD and Alembic migrations. Uncommitted work added
CheckResult and manual checks; that work was preserved and extended.

The existing synchronous architecture is suitable for a small portfolio service.
There is no need to introduce microservices or rewrite it as async now.

Initial gaps: undeclared httpx dependency, unvalidated URLs/names/null patches,
foreign-key errors on deleting monitors with history, no history query, check
logic embedded in the route, stale README, and no regression tests.

## 1. Manual check and history contract — implemented

- Declare dependencies and add pytest coverage.
- Validate HTTP(S) URLs, bounded nonblank names and partial updates.
- Share checking code and document status/timeout/redirect semantics.
- Add explicit CheckResult responses and bounded history/list queries.
- Preserve historical results; return 409 for deletion conflicts.
- Return readiness 503 on database errors.

Validation: 18 tests passed against isolated SQLite and mocked HTTP. PostgreSQL
and Docker were unavailable in the execution environment. Existing migrations
were preserved; no development database was modified.

## 2. Standalone scheduled worker — implemented

Why next: automate the already-tested operation before building deployment and
observability around it.

- Separate `python -m app.worker` process; fixed 60-second cycles.
- Reuse `run_check`, serial execution and one session per check.
- Re-read active state, isolate failed transactions and retry failed discovery.
- Interruptible waits and graceful stop after the current check.
- 14 new worker tests; all 32 API/worker tests pass using mocks/SQLite.
- README includes separate API/worker commands and manual PostgreSQL verification.

The user verified stages 1 and 2 against local Windows Docker PostgreSQL, including
migrations and real checks. No automated PostgreSQL pytest tests were added.

Scope intentionally excludes concurrency, cross-process locks, persisted schedules,
new migrations, observability, CI and deployment configuration. Start one worker
instance only; a restart checks immediately without backfilling missed intervals.
History indexing and disposable PostgreSQL migration tests remain future work.

## 3. Reproducible runtime — implemented, Docker acceptance pending

- Shared non-root Docker image for API, worker and one-shot Alembic migrations.
- PostgreSQL readiness, migration completion gates and API database healthcheck.
- Existing named volume retained; container hostname explicitly set to `db`.
- PowerShell acceptance script uses a unique project/fresh volume, checks real
  worker history, then verifies data survives restart and container recreation.
- Existing 32 mock/SQLite tests pass. Docker is unavailable in Codex; actual image
  build, clean-volume and persistence verification must run on Windows Docker Desktop.
- No API/worker behavior changes, observability, CI or cloud deployment added.

## 4. Observability

- Add Prometheus counters/histograms with bounded metric labels.
- Monitor scheduler freshness and worker failures as well as target availability.
- Provision Prometheus and Grafana datasource/dashboard through Compose.
- Test metrics and verify dashboards against actual checks.

## 5. CI and portfolio delivery

- GitHub Actions: pytest plus PostgreSQL integration/migration checks.
- Verify image build and Compose configuration.
- Expand README with architecture, demo, tradeoffs and measured behavior.
- Write deployment, migrations, backups, restore and troubleshooting instructions.
- Define authentication and outbound-network policy before public deployment.
- Document retention and pagination limitations; consider URL snapshots for
  historical interpretation when a monitor URL changes.

Each increment starts with its rationale and ends with test evidence and remaining
limitations. Do not claim unimplemented roadmap features in portfolio materials.
