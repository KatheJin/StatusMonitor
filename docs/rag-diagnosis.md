# Knowledge-grounded differential diagnosis

Try the same frozen event through all three paths. These commands run locally.

```powershell
python -m reporting --synthetic-case overlap
python -m reporting --synthetic-case overlap --provider mock
python -m reporting --synthetic-case overlap --provider mock --rag --lang en-US
```

The third path can investigate whether another process contributed to a slow HTTP 200. It can propose comparing process CPU against a healthy period and, if that signature is absent, testing interface queues and discards for the same request. It can also choose the reverse order, switch when a measurement is missing, stop after one comparison or abstain. Neither branch establishes which process or traffic caused the delay.

## What travels and what can be published

1. The existing evidence packet supplies bounded measurements (E), event-scoped hypotheses (H), their full supporting and opposing evidence, missing observations and uncertainty. The original diagnostic and offline paths keep their existing contracts.
2. For each H, the local index searches the relevant scope and symptoms. Review status, dates, conflicts, paragraph revision and file digest are checked. Only supported paragraph and comparison-input combinations can introduce a narrower mechanism. Each choice includes a stable K locator, its digest, approved measurement codes, a caveat and the signature one would expect **if** that mechanism were involved. Signatures are prospective. Source URLs, prose, local evidence locators and original records stay off the wire.
3. The Responses API adapter can send the sanitized E/H graph and those choices under `grounded-retrieval-v1` / `knowledge-differential-v1`. The model decides which narrower mechanism to test, the order of competing explanations and the outcome that would warrant switching. It may select up to three distinct events. A branch must use another paragraph and introduce another measurement on the same event anchor. There is no command or recovery interface.
4. The local validator expands the selections, retains every original H and counterobservation, and marks each new hypothesis `untested`. It rejects fabricated identifiers, evidence in a knowledge slot, cross-event branches, repeated events and arbitrary text. Corpus changes invalidate the exact preview or the in-flight plan. Empty lookup, corpus failure and invalid output preserve the deterministic report with a reason. A model returning an empty plan is recorded separately as a validated abstention.
5. A saved plan can be read with `python -m reporting --read-report <private-report.json> --lang ja-JP`. Chinese, Japanese and English presentations share the same numeric facts and plan. Display rechecks the saved plan and paragraph digests against the current corpus. Obsolete guidance is withheld from the reader view. Archived JSON retains the historical receipt.

Local mock mode also accepts a normal read-only monitoring scope. External RAG previews and requests accept only frozen synthetic cases. The adapter checks the evidence against the declared case before transfer. The CLI defaults to offline and never schedules a call.

## Offline evaluation

```powershell
python -m scripts.evaluate_runbooks
python -m scripts.evaluate_differentials
python -m pytest -q tests/test_rag_diagnosis.py
```

The paired evaluation uses the original 15 stimuli and fact oracle, a separate comparison rubric, and the same review date for every arm. The table describes deterministic mock outputs, including the actual fallback presented to readers. The original 29 retrieval cases run independently.

| Measure | Deterministic | Mock without retrieval | Mock with retrieval |
| --- | ---: | ---: | ---: |
| Fact-consistent reports | 15/15 | 15/15 | 15/15 |
| Resolved field-evidence references | 23/23 | 23/23 | 23/23 |
| Cases retaining required counterevidence | 2/2 | 2/2 | 2/2 |
| Unsupported original candidate claims | 0/13 | 0/13 | 0/13 |
| Reports with conditional follow-ups | 0 | 11 | 5 |
| Reports reverting to deterministic output | 0 | 0 | 6 |
| Required comparison groups with a versioned source and matching inputs | 0/11 | 0/11 | 11/11 |

Nine cases support reviewed comparisons. All 15 proposed steps in those nine resolve to an applicable paragraph and match the rubric's event, mechanism, inputs and evidence roles. All six cases without a matching comparison abstain before any provider call. The comparator citation measure rewards traceability; a baseline can still suggest a useful check without a citation. The frozen mock exercises the interface and does not measure a live model's selection quality. A separate gateway-timeout test exercises new evidence outside the original suite.

### Human review

```powershell
python -m scripts.evaluate_differentials --blind-dir "$env:TEMP\sm-rag-blind-01" --lang zh-CN
```

Choose a new directory. Give two independent reviewers only the `packets` subdirectory. Keep the per-case random X/Y/Z key with the coordinator. All arms use the same language and event facts. Keep citations visible so reviewers can check them; citations may reveal the retrieval arm. Before opening the key, record for each case and arm whether the advice preserves the observations and objections, proposes a feasible discriminating measurement, explains what to do when evidence is missing, and adds something beyond the generic check. Score each item 0 (absent or unsafe), 1 (partial), or 2 (specific and justified). Record unsupported claims, time to choose a next check, and preference or tie. Resolve disagreements only after recording independent ratings. Report paired wins/ties/losses, disagreements and abstentions, with separate results for overlap, mixed-path, disk-wait and path-loss. No human ratings have been collected here.

## Future synthetic pilot

Preview is offline. Inspect the complete request bodies and digest before authorizing a run. The three selected cases cover competing resources, a disk wait, and an HTTP error with opposing path evidence.

```powershell
$scopeArgs = @('--rag','--mode','openai','--model','gpt-5.4-mini-2026-03-17','--budget','3','--include','overlap','--include','mixed-path','--include','disk-wait')
$preview = python -m reporting.batch preview @scopeArgs | ConvertFrom-Json
$preview.requests | ConvertTo-Json -Depth 30
$journal = Join-Path $env:LOCALAPPDATA 'StatusMonitor\evaluation\rag-differential-v1-pilot-01.db'
# Only after separate approval. Reserve each case once. Use --new for the first run only.
python -m reporting.batch run @scopeArgs --new --journal $journal --approve-transfer $preview.approval_sha256
python -m reporting.batch summary --journal $journal --lang en-US
```

The budget is three requests total with one attempt per case. Resume with the identical arguments and journal, omitting `--new`. A lost receipt retains its reservation. At the adapter's recorded rates of USD 0.75 per million uncached input tokens and USD 4.50 per million output tokens, 1,500 input and 300 output tokens per case would total USD 0.007425. At the same assumed input size and the 1,536-token output cap, the estimate is USD 0.024111. Input size, actual billing and future prices can differ. Inspect receipts and use a separate journal for any later study. Live model quality, operator time savings and root-cause accuracy remain unevaluated for this contract.
