# Verifiable diagnostic plans and multilingual reports

The default remains a deterministic Chinese report. Use the model when a conditional investigation could help an operator distinguish explanations. For routine health summaries, the local report already provides the measurements, candidate causes, evidence and standard checks. The v4 model has no authority over these findings.

## Responsibilities and first-failure evidence

The current v4.1 wire schema enumerates entire validated plans. The expanded report keeps the v4 evidence roles and conditional investigation structure. See the [v4.1 contract and local runbooks](local-runbooks.md) for plan selection, the evaluation corpus and the retrieval boundary.

The v3 wire schema allowed arbitrary strings for references. The local contract accepted only known aliases after trimming whitespace and one matched display wrapper, then required uniqueness and coverage. Its mock constructed answers from the evidence dictionary, which exercised downstream composition but rarely stressed that boundary. A saved `alias_format` proves a syntax-gate failure. A well-formed but absent alias takes a different path. A summary `duplicate_evidence` establishes repetition of a known canonical alias. Neither receipt contains the rejected spelling or the outcome of later checks. Old journals cannot be regraded as if their raw answers were available.

| Owner | Input or decision | Published meaning |
| --- | --- | --- |
| Deterministic reporting | Observations, units, denominators, evidence roles, alignment, missing evidence and alternatives | Facts and candidate explanations with local citations. Correlation cannot establish cause. |
| Model, `grounded-plan-v4` | Optional highlights and up to three conditional investigations; may abstain | A hypothesis, a first discriminating observation and a different follow-up if inconclusive. These describe proposed tests. |
| Local validator, `diagnostic-plan-v4` | Case-specific enums, relation-specific allowed tests and independent evidence graph | Validated plan or deterministic fallback, along with a redacted first-failure path. |
| Presentation | One saved plan, one locale, captured numbers and stable IDs | Text, Markdown or an additive localized JSON view. Changing language is entirely offline. |

For two competing hypotheses on the *same observed event*, the model can construct a differential plan. For example, it can examine process pressure for a host-contention hypothesis, then examine queueing on the interface for a bandwidth hypothesis if the first test is inconclusive. Both hypotheses require the same event alias. A coincident timestamp alone cannot link two checks. A test shared by both alternatives cannot serve as a distinguishing test. The operator can choose which evidence to collect; the program never executes the plan. With no relevant event, the schema does not offer an investigation field. The model may select no highlights or investigations, and all facts and opposing evidence still appear.

The wire schema enumerates only known references. Locally, harmless surrounding whitespace, one matched pair of display brackets and duplicate *highlight* references can be normalized. Unknown IDs, punctuation inside IDs, repeated investigation targets, unsupported comparisons, swapped roles, added properties and fabricated observations cause fallback. The model never transcribes support, counterevidence, missing data, numbers or certainty. A duplicate highlight cannot repair an invalid investigation. Strict schema delivery by a particular live model is tested only in a separately authorized pilot.

## Reading reports on Windows

```powershell
python -m reporting --synthetic-case mixed-path --provider mock --lang en-US
python -m reporting --synthetic-case overlap --provider mock --lang ja-JP --format markdown
python -m reporting.batch show --journal $journal --case mixed-path --lang zh-CN
python -m reporting.batch summary --journal $journal --lang ja-JP --format json
```

For an existing private runtime report, capture once and change language without a second database snapshot or model call. In Windows PowerShell 5.1, set console decoding to UTF-8 before piping native output. Direct Markdown export creates a new UTF-8 file exclusively and avoids the shell's default redirection encoding. The JSON reader accepts UTF-8 with or without BOM. Use only trusted local report files.

```powershell
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
$dir = Join-Path $env:LOCALAPPDATA 'StatusMonitor\evaluation'
$id = [guid]::NewGuid().ToString('N')
$json = Join-Path $dir "runtime-$id.json"
$end = [DateTimeOffset]::UtcNow
$from = $end.AddMinutes(-15).ToString('o')
$to = $end.ToString('o')
python -m reporting --monitor 9 --revision 1 --route local --start $from --end $to --format json | Set-Content -LiteralPath $json -Encoding UTF8
python -m reporting --read-report $json --lang en-US
python -m reporting --read-report $json --lang ja-JP --output (Join-Path $dir "runtime-$id-ja.md")
```

JSON keeps the source contract, original-language fields and provider receipts for compatibility. The `presentation` object contains the localized reader view. Locales preserve the source precision, UTC interval, units, references, uncertainty and evidence roles. For older journals, the reader reconstructs a view from retained observations, marks the limitation, and never claims to have translated an unavailable original. Rejected model prose is never shown.

## Evaluation and a three-request pilot

Keep the 15 frozen stimuli, oracle and three held-out cases unchanged. Compare modes and versions on the same cohort. Freeze the journal and record the denominator for each measurement.

- Raw schema validity counts answers matching the exact case-specific schema before normalization. Raw **contract** pass also requires semantic validity and zero repairs.
- Normalized pass counts answers accepted after all checks, including raw passes. Report repaired-only passes separately. A received invalid JSON answer fails both. Missing provider outputs have no assessed-answer denominator and still contribute to case-level fallback. Old receipts without a raw comparison stay unknown.
- The frozen oracle evaluates published facts, mandatory citations and uncertainty. Published fact errors use published reports as the denominator. Unknown intent in a rejected answer cannot be scored as factual correctness or as a factual error.
- Report fallbacks against all graded cases and display pending, unknown and evaluator-error outcomes separately. A conditional investigation and a same-event contrast quantify added content. They do not measure time saved or usefulness.
- To assess incremental value, use blind paired review of the local baseline and validated v4 report on the same events. Record whether the proposed observation separates the alternatives, is feasible, duplicates the baseline, or could mislead. Include abstentions and fallbacks, preserve counterevidence, and record time to a defensible next check. A three-case feasibility pilot cannot estimate the full-suite pass rate.

A suggested future pilot covers a steady case, a case with opposing evidence and one with competing explanations. Inspect the three exact synthetic requests first. Each reservation allows one attempt without an automatic retry. Start only after separate authorization, using an operator-supplied key and a **new** private journal. Keep the same file and preview when resuming.

```powershell
$model = 'gpt-5.4-mini-2026-03-17'
$dir = Join-Path $env:LOCALAPPDATA 'StatusMonitor\evaluation'
$scopeArgs = @('--mode','openai','--model',$model,'--budget','3','--include','steady','--include','mixed-path','--include','overlap')
$preview = python -m reporting.batch preview @scopeArgs | ConvertFrom-Json
$preview.requests | ConvertTo-Json -Depth 40
$journal = Join-Path $dir 'frozen-v1-grounded-plan-v4-1-new-pilot.db'

# Only after the operator separately authorizes the transfer and cost
python -m reporting.batch run @scopeArgs --journal $journal --new --approve-transfer $preview.approval_sha256 --limit-this-run 1
python -m reporting.batch run @scopeArgs --journal $journal --approve-transfer $preview.approval_sha256
python -m reporting.batch summary --journal $journal --lang en-US
```

Using the adapter's recorded standard rates for this snapshot, a planning assumption of 1,500 uncached input tokens and 600 output tokens per call gives USD 0.011475 across three calls. With the same input assumption and the configured output ceiling of 1,536 per call, the estimate is USD 0.024111. Input token counts and billing rates can vary. The hard limit is the number of attempts, not a monetary ceiling. Review raw/normalized results, billing and human-rated utility before authorizing a fresh full-suite comparison.

## Proposed retrieval boundary

1. Start with reviewed, versioned runbooks. Have a separate opt-in intake for sanitized historical cases with permission, retention and redaction metadata. Store document ID, revision, content hash, language, owner, applicability, review date and section locator. Revoke individual revisions when outdated.
2. Build a bounded search query from language-neutral symptom and scope codes. Begin with lexical lookup over a small local corpus. Preserve original-language passages and citations; localize display independently. Evaluate cross-language retrieval before introducing embeddings or another service.
3. Keep live observation IDs (`E`) separate from knowledge citations (for example `K` plus document revision and section). Retrieved advice can justify a *proposed test*, never certify that a host condition occurred. Historical similarity is not causal evidence. Review relevance, freshness, scope and conflicts before passing any excerpt.
4. Give the model a distinct proposed-hypothesis interface with both namespaces, alternatives, supporting and opposing observations, conditions that would disconfirm it, and a bounded next check. Only the deterministic layer validates references, measurements, polarity and authority. Novel claims remain explicitly unverified unless evidence and a reviewed validation rule support them. Prose outside the validated contract must not become a factual diagnosis.
5. Treat passages as untrusted data. Do not execute instructions in documents, expand privileges, call an external service, or let a citation request credentials. Limit excerpt size, restrict corpus access and keep secrets and raw logs out of retrieval. With no relevant source, stale/conflicting advice, inappropriate access or invalid citations, preserve the existing evidence-only report.
6. Test with wrong versions, contradictory runbooks, irrelevant language matches, adversarial instructions, missing retrieval and revoked historical entries. Compare groundedness, citation resolution and operator usefulness against the no-retrieval baseline before rollout. This design requires no retrieval infrastructure or production changes today.
