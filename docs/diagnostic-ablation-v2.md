# Diagnostic ablation study v2

The response budget and grading contract changed after the first paired live pilot. Keep that pilot in the [v1 study](diagnostic-ablation-study.md) with its original outcomes. The four v2 engineering slots repeat the already inspected round-one D event. They are excluded from the primary cohort of 21 physical events. Freeze all 84 primary requests and the rubric before receiving any primary answer. Changing a prompt, grading rule, case, knowledge card, model or output cap requires a new version and analysis cohort.

## Paired inputs and bounded receipts

The [release seal](../demo/ablation_v2/release.json) pins the protocol implementation, allocation, evidence, request bodies and frozen v1 parent. The four model arms retain their original counterbalanced order, measured trace, matching knowledge cards or relation menus, model snapshot, low reasoning effort, 25-second total deadline and zero retries. The common v2 schema adds an event-bound evidence key and names the pattern, check, executable action, measured contrary evidence and two hypothetical outcomes separately. All arms get 3,072 output tokens. The deterministic and fixed-order knowledge controls are unchanged. Two results from the same physical intervention still count as one group.

The research transport retains the HTTP status, provider request/response IDs, model and service tier, response and message statuses, incomplete reason, error code, visible text segments including refusals, token details, elapsed time and calculated cost. Missing counts remain unknown. A private receipt is committed before grading. An incomplete answer or refusal has no validated model report. Partial text remains eligible for independent review of its readable claims. Message content and receipts stay in the operator's private directory. Headers, keys and private model reasoning are excluded. The study shares no transport or release-policy changes with the production diagnostic system.

The collector bounds the entire identity-encoded response at 8 MiB, with no additional 8 KiB visible-text cutoff. A bad envelope, interrupted connection or overflow retains the charge reservation and stops the run. Long complete messages and partial messages are exercised with a mock transport. Only real provider testing can establish whether the larger output budget resolves the earlier truncations.

## Interpreting the scores

The research grader validates the event binding, identifier, measurement source, component, phase, unit implicit in the signal, and value. Simple patterns such as 503 may cite other matching samples; near-boundary recovery evidence must follow the same affected channel. Complex patterns require the relevant combination of observations, for example a path-local failure aligned with a healthy witness, or an HTTP completion joined to the same cycle's delayed commit and visibility observations. A healthy HTTP sample can supply contrary evidence for a CPU pressure explanation. Ambiguous but plausible alternatives enter human review.

Unknown pattern codes yield vocabulary errors without inferred scope, factual or check errors. A recognized pattern explicitly attached to the wrong scope is a measurable attribution error. The grader distinguishes a mismatched CPU instrument, an unsupported citation, a contradicted sampled HTTP pattern and an explicit assertion of established cause. Free prose, novel mechanisms, alternative procedures and their practical value require independent readers. The automated rules cover the frozen instrument vocabulary and do not adjudicate arbitrary language.

Grade three separate artifacts: available original model text, the research contract decision and the final locally rendered report. Only valid complete plans that also satisfy the existing conservative study projection may contribute to that report. Keep the baseline fallback distinct from raw quality. Report a rejected response with useful insights when the readers actually find them. Blinded comparisons include both local controls, with separate reader votes and opportunity denominators. [Reader rubric](../demo/ablation_v2/rubric.md)

For retrospective v1 review the tool maps field names and leaves all model-provided values intact. On the original Vanilla answer this identifies an unknown pattern, the check identifier in the action field, and two hypothetical statements in the counterevidence list. The observations about the two measured 503 paths remain eligible for credit. This mapping is not a v2 model run or a retroactive change to the v1 grade.

## Frozen estimates

Estimates use the pinned o200k tokenizer and the v1 framing allowance. The uncached standard prices used per million tokens are USD 0.75 input and USD 4.50 output. Cached input costs USD 0.075 where the receipt confirms it. Confirm that pricing is still current before authorizing live use. [Official model pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

| Cohort | Requests | Estimated input | Estimate at 2,048 output/request | Estimate at 3,072 output/request |
| --- | ---: | ---: | ---: | ---: |
| Seen D engineering retest | 4 | 36,374 | USD 0.0641445 | USD 0.0825765 |
| Primary events | 84 | 1,069,354 | USD 1.5761595 | USD 1.9632315 |
| Entire v2 preview | 88 | 1,105,728 | USD 1.6403040 | USD 2.0458080 |

Each pilot request requires a conservative available reservation of USD 0.313824 (full model context plus the output ceiling). Known receipts replace individual reservations with estimated charges. A proposed cumulative USD 0.50 engineering budget admits the four usual-size requests and can stop the run earlier if necessary. The historical v1 pilot was charged separately. Use the sealed preview for each arm's exact bytes and input estimate; billable usage comes from future provider receipts.

## Operator commands

Run from the repository root in the original Windows user account. The isolated v2 billing directory is `%LOCALAPPDATA%\StatusMonitor\evaluation\ablation-015b2a-v2-live-01`. Preserve the original directory across restarts. The first setup uses `prepare` beside the private acquisition followed by `init-journal`. Both check an existing matching edition. Offline inspection requires no API credential.

```powershell
$study = Read-Host 'Absolute path to the existing private v1 acquisition'
$py = '.\.venv-test\Scripts\python.exe'
$plan = & $py -m demo.ablation_v2 preview $study | ConvertFrom-Json
$plan
& $py -m demo.ablation_v2 status $study
& $py -m demo.ablation_v2 review-v1 $study
```

**After separate authorization only**, use an independent operator PowerShell with the operator-supplied credential. Verify the digest against the reviewed [release](../demo/ablation_v2/release.json). The command below authorizes exactly the four engineering slots. No primary dispatch command is included in this release.

```powershell
$approved = 'a0276c6cb5d3dcf1c7f00c27d11daea893782ebee76a0efa43f2b41bb5486a98'
if ($plan.manifest_sha256 -ne $approved) { throw 'Study digest changed' }
& $py -m demo.ablation_v2 live-pilot $study --approve-manifest $approved --max-total-requests 4 --max-total-usd 0.50
& $py -m demo.ablation_v2 status $study
```

One OS writer lock covers dispatch. Each slot is durably reserved before network I/O. A known incomplete receipt with complete usage counts as one call and remains available for research; the other paired arms can proceed. A provider rejection, model mismatch, invalid/missing billing or reasoning data, missing incomplete reason, ambiguous transport, leftover reservation, or budget stop requires inspection. No automatic retry or replacement is allowed. Keep the journal intact if blocked. SQLite cannot establish remote billing after local storage loss.

After receipts are available, export a new private pilot kit with `python -m demo.ablation_v2 kit $study --cohort pilot`. Give each reader only their own folder. Use `python -m demo.ablation_v2 readers <edition-directory>` after independent grading. The final product's plain-language one-sentence summary remains a future presentation requirement.
