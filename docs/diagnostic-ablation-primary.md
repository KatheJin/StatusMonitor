# Primary diagnostic ablation operator guide

The independent executor consumes the existing paired-trace-diagnosis-v2 bytes. It verifies the v1 acquisition, both releases, frozen grading sources and every request before opening the primary ledger. Each dispatch hashes the bytes again immediately before reservation. Prompt, model, event order, cards, two local controls and scoring rules come from that release.

| Identity | SHA-256 |
| --- | --- |
| v2 manifest | `a0276c6cb5d3dcf1c7f00c27d11daea893782ebee76a0efa43f2b41bb5486a98` |
| Ordered 84 primary slot IDs (canonical JSON array) | `33429f1aa0aab2fedb8c3886e8928d24f751245e05451cb57bf9b1df3e9abac3` |
| Ordered stratified human sample IDs (canonical JSON array) | `f7feb012b2ff38d15b4a314167574f408a4b0beeda6bc3b39bf1cf97dfa740a4` |

## Offline setup

Use the original Windows account and the private acquisition directory containing `preview-v1` and `preview-v2`. From the repository root:

```powershell
$py = '.\.venv-test\Scripts\python.exe'
$study = Read-Host 'Existing private acquisition directory'
$approved = 'a0276c6cb5d3dcf1c7f00c27d11daea893782ebee76a0efa43f2b41bb5486a98'
& $py -m demo.ablation_primary preview $study
& $py -m demo.ablation_primary init-journal $study
& $py -m demo.ablation_primary status $study
```

The account's Windows Local AppData known folder determines the only live journal location, `StatusMonitor\evaluation\ablation-015b2b-v2-primary-01\runs.db`. Repeated initialization verifies the ledger. Moving the checkout or changing the shell's LOCALAPPDATA does not create a new live budget. Maintain this directory in place on a reliable local disk. Preserve the two pilot journals separately. Never restore an earlier copy as a live ledger after dispatch. Local SQLite cannot establish what the provider charged after storage loss or manual rollback.

## Seven explicitly selected batches

Each sequential batch comprises three event groups with all four paired arms in their original order. Round-one D is excluded by event identity. The independent D replicate stays in the main analysis. An event group is the experimental unit.

| Batch | Primary slots (one-based) | Estimated input tokens | Estimated USD at 3,072 output tokens per request |
| ---: | ---: | ---: | ---: |
| 1 | 1–12 | 83,620 | 0.2286030 |
| 2 | 13–24 | 199,378 | 0.3154215 |
| 3 | 25–36 | 92,752 | 0.2354520 |
| 4 | 37–48 | 191,608 | 0.3095940 |
| 5 | 49–60 | 112,182 | 0.2500245 |
| 6 | 61–72 | 193,748 | 0.3111990 |
| 7 | 73–84 | 196,066 | 0.3129375 |
| Total | 84 | 1,069,354 | 1.9632315 |

The frozen model is `gpt-5.4-mini-2026-03-17`, low reasoning effort, 25 seconds per request, zero retries. The frozen prices per million tokens are USD 0.75 input, 0.075 cached input and 4.50 output. At 2,048 output tokens per request the estimate is USD 1.5761595. Provider counts, cache usage and the bill may differ. Reconfirm the rate card before authorizing real spend. The cumulative limit for this ledger is **84 requests and USD 2.50**. The v1 and v2 engineering costs belong to their own studies.

Only after authorizing a real batch and loading the credential in the operator's separate PowerShell:

```powershell
$batch = 1   # Choose the next batch, 1 through 7
& $py -m demo.ablation_primary live-batch $study --batch $batch --approve-manifest $approved --max-total-requests 84 --max-total-usd 2.50
$dispatchExit = $LASTEXITCODE
& $py -m demo.ablation_primary status $study
if ($dispatchExit -ne 0) { throw 'Dispatch stopped. Inspect the primary ledger before continuing.' }
```

The preview, initialization, status and reader commands operate offline. Only the explicit Windows live command can access the operator's credential. Each call transmits exactly one frozen experimental request to the existing fixed provider endpoint. Private labels, answers, schedules, human scores and accounting stay local.

## Accounting, interruption and recovery

A single OS writer lock covers the batch. A durable SQLite transaction binds each slot to its event, arm, ordinal and request digest and persists its start and USD 0.313824 reservation before network I/O. The budget admits one call only when all previous settled charges plus outstanding exposure plus this reservation fit the ceiling. The journal saves the sanitized provider receipt, UTC finish time and latency with its settlement. Receipt IDs are checked for duplicates. Raw visible output remains private. Intermediate status exposes counts and accounting.

| Observation | Operator action |
| --- | --- |
| Batch complete | Select the next numbered batch. A repeated completed batch sends zero requests. |
| Clean interruption between settled calls | Inspect status and resume the same batch. Earlier settled positions are skipped. |
| Confirmed incomplete answer with consistent usage and reason | Count one received attempt. Preserve partial text for raw review, grade with frozen v2, continue in order. |
| Research rejection, needs-review or final fallback | Keep the outcome at its original position. The next arm proceeds independently of quality. |
| Insufficient cumulative headroom | Stop even mid-event. Preserve the full allocation and missing arms in reporting. The executor cannot silently increase the cap or start a fresh ledger. |
| Transport ambiguity or an orphaned reservation after a crash | Keep the hold. Stop all batches, preserve the database and compare against provider records offline. Absence of a local receipt does not establish absence of billing. |
| Wrong model, duplicate response ID, provider error or unverifiable usage | Quarantine the receipt, retain exposure, stop. Reconciliation and any future decision require independent review. |
| Lock busy | Let the active operator process finish. Do not clear the OS lock or start a second ledger. |

Remote calls cannot be atomic across four arms. Publish completed events, received slots, partial groups and pending positions with their respective denominators. An operator cannot replay or substitute a slot through this interface.

## Two independent readers

Before opening primary outcomes, record whether both readers can cover all 21 events. If that commitment is unavailable, use the preregistered stratified sample. For each of eleven scenario strata, select the primary group with minimum SHA-256 of canonical JSON `["primary-reader-strata-v1",group]`. Preserve frozen event order for the sample digest. Stratification uses operator labels offline only. Both readers see the same eleven groups with independent randomized IDs and side order, including every arm and both local controls. An unavailable event stays unavailable. Report human coverage separately from automatic coverage of all 84 allocated slots. An additional full review decided after seeing results is exploratory.

The seen D reader edition already exists. The operator gives `reader-1` and `reader-2` to different readers. Retain `operator` (answers, mapping and seal) separately. Each D packet contains 18 R items and 16 P comparisons. Use the original edition to preserve returned scores.

1. Read the packet's `instructions.md`. For each R item in `reports.json`, open its aliased `evidence/X*.json`. Score the claims actually present at that stage in `ratings.csv`. Raw text, the research contract judgment and the published report have independent opportunities and grades.
2. Count observed facts/errors, causal claims/unsupported claims, attributions/errors, available/retained counterevidence and suggested/executable/discriminating checks. Record abstention, novelty and a specific justification. Zero opportunities have an undefined rate. Leave ungraded rows blank.
3. For each P item in `comparisons.json`, enter `left`, `right`, `tie` or `ungradable` in `preferences.csv`, with a reason and the actionable difference. Preserve UTF-8, aliases and the original columns. Readers finish independently before adjudication.
4. Collect the two scorecards from each reader into that reader's original folder. Run the offline command below. Publish reader counts, opportunity denominators, paired agreement and disagreements. Unreturned grades remain missing.

```powershell
$pilot = Join-Path $study 'readers-v2-pilot-dcc5a261f6ec'
& $py -m demo.ablation_v2 readers $pilot
# After primary completion or a terminal stop, choose the coverage registered before dispatch.
$kit = & $py -m demo.ablation_primary kit $study --coverage stratified | ConvertFrom-Json
if ($kit.edition) { & $py -m demo.ablation_v2 readers (Join-Path $study $kit.edition) }
```

`kit` returns all 84 machine dispositions even for the eleven-event human sample. It uses the frozen grader and reader exporter. It publishes complete editions by directory rename and reuses existing scorecards. A safety stop with zero eligible receipts yields no reader edition. With complete visible material, full coverage yields 378 R and 336 P items per reader; stratified coverage yields 198 R and 176 P. Unavailable raw text has no invented rating. Report each reader's assessment of rejected but useful raw reasoning separately from final fallback safety. D is engineering evidence only.

## Product backlog

For a later product phase, let the operator select provider and model and supply operator-managed keys (BYOK). Planned choices include OpenAI, OpenAI-compatible endpoints and Ollama, plus an optional read-only MCP server. Retain local diagnosis when the model or network is unavailable. End the user report with one plain-language sentence grounded in the validated evidence. These requirements have no effect on the frozen study or its fixed transport.
