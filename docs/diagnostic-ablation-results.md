# Final diagnostic ablation results

**The rules determined every published report in this study.** Four LLM configurations produced 80 complete, schema-valid answers from 84 paid requests. None passed the frozen research and release gates. Every final report matched the corresponding deterministic control character for character. Raw answers contained useful diagnostic ideas, but the study found zero incremental model content delivered to the user.

## Population and accounting

The paired unit was one independently acquired fault episode. Each of 21 episodes received Vanilla, RAG, Constrained, and Constrained + RAG in frozen order. The two local controls ran on the same observations. Knowledge cards were shared across the two retrieval arms and legal relations across the two constrained arms. Differences reflect each whole configuration, including its instructions and input size. The v1 and v2 seen-D engineering pilots are excluded. The independent D replicate is included.

All seven batches settled 12 positions. The original request digests and slot allocation verified, with 84 distinct provider request IDs and 84 distinct response IDs. All returned the specified model, `gpt-5.4-mini-2026-03-17`, on the default tier. All 80 complete answers echoed the correct event key. Four requests ended at the 3,072-output-token limit with visible fragments. Their positions and costs count in full. Only the ledger association is established for those incomplete documents. The receipts contain no duplicate, missing or uncertain position. Provider invoice reconciliation was outside the study.

| Frozen arm | Complete / allocated | Schema / complete | Rejected / needs review / unscorable | Released model / allocated | Fallback / allocated |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vanilla | 20/21 | 20/20 | 20 / 0 / 1 | 0/21 | 21/21 |
| RAG | 20/21 | 20/20 | 19 / 1 / 1 | 0/21 | 21/21 |
| Constrained | 19/21 | 19/19 | 17 / 2 / 2 | 0/21 | 21/21 |
| Constrained + RAG | 21/21 | 21/21 | 20 / 1 / 0 | 0/21 | 21/21 |

The formal research disposition was 76 rejected, four needs-review, four unscorable and zero structured passes. The four needs-review responses had no registered hard error and still required judgment. All 80 complete answers had prose requiring review, including rejected answers with potentially useful steps. No complete answer selected formal abstention. A useful sentence, a valid document and a released model result have different denominators.

| Error or behavior, per complete answer | Vanilla (20) | RAG (20) | Constrained (19) | Constrained + RAG (21) |
| --- | ---: | ---: | ---: | ---: |
| Same evidence assigned supporting and contrary roles in a claim | 10 | 12 | 9 | 11 |
| Insufficient reference for the asserted relation | 17 | 15 | 15 | 15 |
| Contradicted observed pattern under frozen criteria | 0 | 2 | 2 | 5 |
| Wrong pattern/scope attribution | 2 | 6 | 0 | 0 |
| Wrong evidence source flagged by the specific CPU-source rule | 0 | 0 | 0 | 0 |
| Missing required counterevidence | 4 | 3 | 2 | 1 |
| Unknown knowledge reference / inapplicable knowledge reference | 8 / 8 | 0 / 5 | 7 / 7 | 0 / 8 |
| Explicit unsupported-cause code | 0 | 0 | 0 | 0 |
| First proposed check matches the deterministic priority | 7 | 12 | 7 | 6 |
| First proposed check matches the fixed knowledge-rule priority | 1 | 1 | 7 | 9 |

Counts deduplicate an error category within an answer. Categories can overlap. The contradiction rule checks typed patterns against measured data and the preregistered threshold. It does not grade arbitrary prose. For example, latency can rise markedly from baseline and still fall below the 500 ms slow-HTTP criterion. The source rule does not catch every observer/target confusion. General prose factual error rates, useful-output rates and diagnostic accuracy are unmeasured. Free prose was never released merely because it passed JSON Schema.

## Economics

| Arm | Input tokens | Output tokens | Reasoning tokens within output | Latency p50 / p95, ms | Estimated USD |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vanilla | 259,285 | 41,405 | 8,953 | 11,515 / 14,937 | 0.38078625 |
| RAG | 261,973 | 41,193 | 10,638 | 11,453 / 13,828 | 0.38184825 |
| Constrained | 263,674 | 40,026 | 6,516 | 9,437 / 14,813 | 0.37787250 |
| Constrained + RAG | 266,362 | 33,145 | 6,377 | 9,219 / 12,453 | 0.34892400 |

Totals were 1,051,294 input, 155,769 output, 32,484 reasoning, and zero cached input tokens. Repricing each receipt at the frozen default-tier rates yielded USD 1.48943100, leaving USD 1.01056900 of the cumulative budget and zero pending holds. Latency is local request elapsed time, nearest-rank on all 21 receipts per arm, including incomplete ones. Each event/arm has a single draw.

## Within-event comparisons

The table uses only pairs with complete answers on both sides for error comparisons. Each cell gives **left only / right only**. For example, among 20 comparable RAG versus Constrained + RAG pairs, six had a scope error solely on the RAG side. This pairing retains the identity of the episode.

| Left → right | Comparable pairs | Scope error | Contradicted pattern | Role conflict | Insufficient reference |
| --- | ---: | ---: | ---: | ---: | ---: |
| Vanilla → RAG | 19 | 1 / 5 | 0 / 2 | 3 / 5 | 5 / 3 |
| Constrained → Constrained + RAG | 19 | 0 / 0 | 0 / 3 | 4 / 4 | 4 / 2 |
| Vanilla → Constrained | 19 | 2 / 0 | 0 / 2 | 6 / 5 | 3 / 2 |
| RAG → Constrained + RAG | 20 | 6 / 0 | 1 / 4 | 4 / 3 | 5 / 4 |

Retrieval occasionally supplied a useful next measurement. It did not consistently reduce errors or increase released utility. Legal relations eliminated observed scope-code errors but left unsupported assertions and reference-role mistakes. Constrained + RAG had the lowest estimated cost and all 21 outputs completed. Its five contradicted pattern claims and zero published model outputs prevent a quality win from being inferred from that operational result.

The deterministic control used observed findings. The fixed knowledge control used a stable ordering of eligible checks; it picked the same application/path latency check in 19/21 episodes. The two controls shared a first priority in 2/21 episodes. Across all four arms, the final text matched the deterministic control 84/84 and the fixed knowledge control 0/84. Text equality and matching a priority measure delivery and selection respectively; neither measures diagnostic utility.

## Technical casebook

Codex performed an unblinded developer technical review of the 11 preregistered strata (44 allocated positions, including two incomplete answers). These are matched qualitative observations. No independent human scores, preference rates or inter-rater agreement are claimed. The following summaries can be shared without distributing private receipts, traces or original reports.

| Episode | Raw comparison | What reached the user |
| --- | --- | --- |
| Slow HTTP 200 | Vanilla located the service-time increase but assigned the structured slow-HTTP claim to the target and cited an unavailable knowledge identifier. Both constrained arms gave the observed path the correct scope. Constrained + RAG still mixed healthy baseline and incident rows in its support list. | The rule reported path latency and proposed comparing application and end-to-end time. |
| Target load with successful HTTP | RAG proposed comparing per-process CPU for a locally slower request and a healthy control. This is a concrete extension of a container-level CPU check, and it is already taught by the CPU runbook. Vanilla wanted witness latency; Constrained + RAG focused on path latency and omitted the process comparison. No process measurements confirmed the proposed mechanism. | The rule retained the target load, healthy HTTP counterevidence and the container-level comparison. |
| Observer-path failure | Both end configurations recognized the useful asymmetry between observer timeouts and successful witness requests. Vanilla proposed a simultaneous two-path check. Constrained + RAG proposed aligning the client deadline and target completion. The local deterministic report already contained the timeout and path distinction. | Both received the same deterministic findings and deadline comparison. |
| Client deadline versus slow handler | Vanilla suggested a longer-deadline test with two observable outcomes. The constrained-only arm prioritized CPU. Constrained + RAG returned to the deadline/completion comparison but lost the explicit longer-deadline experiment. Its core idea is already in the local rule. Simultaneity alone cannot identify identical requests. | The rule proposed aligning deadline, target completion and witness timing. No test was executed. |
| Missing observer and writer evidence | Vanilla described target CPU as near quota even though the measurements were near idle. Constrained + RAG described low CPU accurately in prose yet selected an observed target-pressure pattern. Both declined to set the abstention flag. | The local rule abstained on mechanism, preserving the distinction between a healthy witnessed target and an unobserved monitoring path. |
| Worker pause versus delayed persistence | On the pause, Vanilla interpreted recovery-side telemetry as target pressure. On delayed persistence, Constrained + RAG proposed a relevant cycle-to-visibility join but labeled interruption as observed. The rule could already link a specific successful check to its delayed commit and later visibility. | The rules produced distinct reports for the two mechanisms. |

For a portfolio description: **I evaluated four diagnostic configurations against two local controls on paired fault episodes. The safety gate prevented unsupported claims from reaching the user, but it also discarded useful investigations. All 84 paid outputs ultimately delivered the local rule report.** This is an engineering finding about the delivery boundary. The experiment did not establish a real-world model accuracy or an advantage over human operators.

## Product decisions for a future version

Keep observed facts, their sources, timing and counterevidence under deterministic control. Separate the support for a measured finding from evidence of change relative to a healthy baseline. Give a proposed diagnostic check its own validation gate: applicability, read-only scope, evidence needed, two distinguishable outcomes and an explicit unresolved mechanism. Keep existing release behavior until that new path earns independent validation on new episodes. Test whether a local runbook alone can produce the same added step before paying a model. Use separate evaluation material for the next product version; preserve these final frozen scores. The next workstreams are ML evaluation and network diagnosis.

To reproduce the aggregate output, use the original private study and Windows operator account:

```powershell
& .\.venv-test\Scripts\python.exe -B -m demo.ablation_primary.analysis $study
```

This offline command verifies the frozen bytes, opens the existing primary ledger read-only, and outputs aggregate JSON. The original evaluator produces all research dispositions and final text. The analysis never contacts a model or edits an evaluation. Each conditional statistic includes its numerator and denominator.
