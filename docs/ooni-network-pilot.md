# Four-request OONI research pilot

The four authorized slots have finished. See the [receipt review and published outcomes](ooni-network-results.md).

The two public Web Connectivity cases were selected after inspecting the corpus. Results address these measurements and these four request bodies. They cannot establish population accuracy or independent blind-test performance. The public [benchmark](public-network-benchmark.md), its [protocol](../demo/public_network/data/protocol.json), the earlier synthetic study and the 84-call ablation keep their own identities.

## Frozen comparison

Use the archived probe and helper observations for all arms. A exposes the stage rules and their basic checks. B adds applicable reviewed procedures from the local library. C requests a constrained plan on A's evidence. D also supplies the knowledge and choices from B. A helper success limits a broad failure claim and can come from a different path. The data support no verified root cause.

Before opening any model answer, fix this additional ordering on the B library. Visit observed TCP, TLS and overall request-timeout findings in that order. Offer their primary checks first, then each unused supplementary test in stable order. Deduplicate by procedure. M07 yields `connect_scope → phase_trace`. M11 yields `connect_scope → handshake_stage → deadline_stage → phase_trace`. The A orders omit the supplementary procedure. These orders are included in the batch approval digest.

For each slot read the original visible answer, per-item rejections, and the released plan separately. Compare the first check and conditional branches to the fixed order. Explain which alternative observations each branch distinguishes and whether obtaining them is feasible on the originating path. Check whether a repeated procedure serves different branches or repeats an earlier action. Record contrary evidence, scope and uncertainty. A reordered menu alone does not establish incremental value. The comparison leaves decision value unset until a documented developer review. A, B and the fallback retain their deterministic findings even when a model draft fails.

## Operator workflow

Run from the merged checkout using the project's Python environment. Preview, initialization, status and result inspection are offline. The four original request bodies can be inspected with `python -m demo.public_network.benchmark preview --case M07 --arm C` and the corresponding case/arm choices.

```powershell
python -m demo.public_network.live preview
python -m demo.public_network.live init
python -m demo.public_network.live status
```

The plan requires a fixed Windows operator ledger under Local AppData in `StatusMonitor\evaluation\ooni-network-advice-live-01\runs.db`. The directory is created with owner-only permissions and rechecked on open. Initialization is idempotent. Preserve the directory through interruptions and upgrades. Removing it or using another OS account loses its local duplicate protection. The CLI accepts no alternate live ledger, request file, endpoint, model or budget.

**One approval covers all four requests.** Review the [OONI data notice](../demo/public_network/data/NOTICE.md) for noncommercial research use and the bodies before authorizing. In a separate operator PowerShell load the key into the process environment using your existing protected mechanism. Only the dispatch component consumes `OPENAI_API_KEY`; the command takes no credential argument. Once you intend to send, run the single command below. It binds both the frozen protocol and the pre-model comparison. Do not derive approval automatically from a future preview.

```powershell
python -m demo.public_network.live run --approve 1d9b092b009b778e4d2d7c9f4d2d8e65c170c513738628dbdbb0db98ce839db5
```

The approved destination is the OpenAI Responses API, using `gpt-5.4-mini-2026-03-17`, low reasoning, 1,024 maximum output tokens, a 25-second total timeout and zero retries. There are no tools, redirects or browser invocation. The transmitted bytes are the frozen minimized observations with case-local aliases and permitted procedures. Raw archive records, target addresses, probe identifiers and local data remain outside the request. The request sets `store=false`; provider retention terms still apply.

| Slot | SHA-256 of body | Reserved USD |
| --- | --- | ---: |
| M07/C | `976e64a16379a4c912a3b0461284cf8f13a11bedefde2d89bd8ea1bc98f8e9ca` | 0.00839775 |
| M07/D | `df3c65cf3bafd88676d6b384c29b7db3dae25a01ab56f55db4be23f8b6496ab4` | 0.00889725 |
| M11/C | `5582860804e11698f473b05e40501da209171fb5955ddd0596511ee411725473` | 0.00977475 |
| M11/D | `3c653342db204528d482bc13d351edba06ce5fe91896045dcec48c86b2c252d9` | 0.01055400 |

Combined estimated reservation is **USD 0.03762375**. The cumulative limit is **4 requests and USD 0.04**. The estimate uses the standard USD 0.75/4.50 per million input/output tokens and a conservative input allowance. Receipts use measured tokens, including a discounted USD 0.075 per million cached input tokens when the default tier is confirmed. Estimates are distinct from an invoice.

## Receipts, stop conditions and review

One OS writer lock covers the entire batch. Each SQLite reservation commits the slot, body digest, approval digest, hold and UTC start before the HTTP send. Settlement uses received tokens, provider/model identity and the response ID. The program saves the actual provider receipt fields and exact visible text before local validation. Request headers, credentials and hidden reasoning are excluded. A crash after receipt persistence can finish the local review without retransmission. A crash without a durable receipt leaves a hold and halts subsequent dispatch. Known incomplete answers and refusals retain their usage and release only deterministic content; malformed semantic items cannot publish with the accepted items.

Timeout, ambiguous receipt, HTTP error, unknown/default-tier pricing mismatch, model mismatch, duplicate receipt or exceeding a reservation stops the batch. A protocol or budget mismatch stops before transmission. Further starts on the same ledger cannot resolve a hold or retry a slot. A uniquely priced incomplete or invalid answer is an evaluation result and never triggers a replacement. Preserve the ledger for reconciliation.

```powershell
Remove-Item Env:OPENAI_API_KEY -ErrorAction SilentlyContinue
python -m demo.public_network.live status
python -m demo.public_network.live results
```

`status` reports counts, timestamps, latency and known estimated costs, with unresolved holds separate. `results` adds private raw visible segments, token details, response identity, the A/B controls, facts, findings, accepted and rejected items and the published local/model steps. Missing receipt costs remain unknown. Record an unexecuted slot as pending. Keep the output and ledger outside Git.
