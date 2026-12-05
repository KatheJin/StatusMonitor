# Paired diagnostic ablation study

This release prepares an evaluation of evidence-grounded AI diagnostics for a single operator. The first production model call demonstrated transport and semantic validation. The eleven earlier fault-lab cases established feasibility. Neither dataset supplies held-out efficacy estimates for this study.

## Acquisition and allocation

[Preregistration](../demo/ablation/protocol.json) fixes two real, sequential full-profile runs in fresh Compose projects. Orders are F–A–T–E–I–C–J–D–B–H–G and the reverse. Each run gets a new database, volume, image and internal networks. Monitoring and application processes remain separate on the same physical host. The Observer cadence is one real second, both A/B interventions last 132 seconds and all other interventions last 14 seconds, with six seconds of baseline and eight seconds of recovery. Controller transitions can slightly extend observed durations. The existing guard aborts on a production database-health failure or gross latency regression. Raw measurements, the UTC controller ledger and the complete observed outcome are preserved even if a planned effect is absent.

The paired unit is a **physical intervention**. Its traces, multiple evidence projections, model arms and fallback reports all share a group. Reverse order reduces a simple order effect. Two observations per mechanism on one machine provide limited independent replication. F and H use the same load stimulus with different research questions. The operator chooses the analysis intervals, and long versus short windows or channel availability can reveal the *family* of a scenario. The wire payload contains no round, intervention name, operator action, absolute timestamp, host identity, address, private path or answer ledger. All qualified episodes, including J, go to every model arm so that abstention is observable.

## What each method actually sees

All four model arms use the same pinned Responses model, low reasoning effort, 1,536 maximum output tokens, a 25-second deadline, zero retries and the standard service tier. They get the same English diagnostic task, shared pattern/check vocabulary and full measured trace. Compact tables preserve every observation, unit, relative timestamp, scope, local ID and cycle/visibility join. Acquisition and grading artifacts never enter the prompt. Compare the exact common instructions, arm suffixes and schema in [requests.py](../demo/ablation/requests.py).

| Method | Intervention |
| --- | --- |
| Deterministic baseline | Existing observation rules, candidate findings, counterevidence, check and local rendering. No request. |
| Vanilla LLM | Asked to interpret observations, compare explanations, describe the next feasible test and two discriminating outcomes. Open-string pattern, test and scope fields; can suggest another test. |
| LLM + RAG | Vanilla plus reviewed public runbook cards selected from observations, with requirements, limitations, guidance and digest. |
| Constrained LLM | Same evidence plus instrument-compatible pattern/scope/check triples and a dynamic pattern enum. No oracle-selected supporting aliases, correct plan, order or labels are sent. |
| Constrained LLM + RAG | Same constraint intervention and exactly the same cards as LLM + RAG for this event. |
| Fixed knowledge-plan control | Select the lexically first check from the identical candidate menu, render the reviewed conditional comparison, attach its matching retrieved citation when available, and leave mechanism unasserted. No request. |

Even Vanilla uses a neutral structured envelope for comparison and traceability. The labels “Vanilla” and “Constrained” refer to this experiment. Retrieval changes the available technical background, schema choices change the search space, and prompt length changes cost. The lexical control measures the value of selection over one frozen rule. It is not an optimized expert human comparator.

The same retrospective [semantic validator](../demo/faultlab/evaluate.py) is applied to normalized claims across model arms. It checks local evidence references and their roles, attribution, uncertainty, check applicability and knowledge citations. Its exact supporting/counterevidence comparisons may reject another sensible reference to the same pattern. Give independently justified raw reasoning credit during blind review. Machine validation examines structured relations. Raw prose and new hypotheses stay in the research archive; local report rendering publishes only validated selections or the deterministic fallback. This deliberately allows a useful raw insight to be lost in the constrained or publication stages.

## Private artifacts and first-pass review

The private study root contains two source manifests, checksummed traces, separate UTC injection/recovery ledgers, registration and a cross-round acquisition seal. The preview adds 88 exact request bodies, a manifest, private local control reports and the operator's separate answer file. The [public release seal](../demo/ablation/release.json) binds the approved lab dataset to the exact request bytes and grading code. Preparing again checks the identical bytes. Repeating acquisition intentionally creates a different study, which is ineligible for this release's live invocation.

Each reader receives **only** their own directory. Report aliases, evidence aliases and left/right ordering are randomized independently. Preserve each kit and keep its operator key and answer table away from readers. Individual CSV forms start blank. Before calls, only existing local outputs have packets. After calls, the edition includes available raw output, machine decision and presented report as separate tasks, plus blinded comparisons to each local control. Never treat an unreturned answer or an empty rating as a zero-error report. The local account can access all files; blinding requires separate distribution of reader folders.

[Reader rubric](../demo/ablation/rubric.md) defines atomic facts, causality, vantage, counterevidence opportunities, executability and discriminatory outcomes. Report counted opportunities and null for zero denominators. The summary keeps both readers' scores, exact agreement, Cohen's kappa when defined, disagreements and the improved/unchanged/degraded/ungradable casebook. Inspect the private key to recover a chosen report and its before/after counterpart. Save immutable first-pass forms before adjudication and record an independent reconciliation separately. Report joint uncertainty by event group, with paired differences and per-mechanism results. Avoid pooling repeated views or presenting an aggregate pass rate as diagnostic accuracy.

## Replay and billing

Use Python 3.12 and the existing application dependencies. Install the study-only tokenizer with `python -m pip install -r requirements-ablation.txt`. To populate its cache once, download the public o200k vocabulary in a shell with no provider credentials. No model request is involved.

```powershell
$env:TIKTOKEN_CACHE_DIR = Join-Path $env:LOCALAPPDATA 'StatusMonitor/tokenizer-cache'
python -c "import tiktoken; tiktoken.get_encoding('o200k_base')"
# $study points to the existing private acquisition. Use a new root only for a different study.
python -m demo.ablation preview $study
python -m demo.ablation status $study
```

For a new research cohort run `python -m demo.ablation.collect <new-private-directory> --guard-production` followed by `python -m demo.ablation prepare <directory>`. The collector requires a local Docker engine and the Task 014 images/base images. The public tokenizer is hash-checked before offline preparation. Estimates count actual evidence, instructions and schema with o200k_base plus a 128-token framing allowance per request. The local estimated-input limit is 32,000 and the serialized body limit is 100,000 bytes. Server tokenization and caching can differ. The nominal forecast assumes 512 output tokens per case, charges uncached input and excludes tax.

The provider does not expose a hard per-request billed-input cap in this API. The cumulative money guard reserves a conservative ceiling for a full 400,000-token context plus all 1,536 output tokens before *each* dispatch, then uses a known receipt to release the excess reservation. Unknown receipts keep the reservation. A small operator budget can stop a run before all scheduled slots are consumed. Prices used here were checked on 2026-12-05, in USD per million text tokens: 0.75 uncached input, 0.075 cached input, 4.50 output. Reconfirm unchanged pricing and model identity before authorizing real calls. [Official model and prices](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

### Separately authorized future trial

```powershell
$plan = python -m demo.ablation preview $study | ConvertFrom-Json
# Only in a future separately authorized shell, after supplying the operator's key privately.
python -m demo.ablation live $study --approve-manifest $plan.approved_artifact_sha256 --max-total-requests 4 --max-total-usd 1.00
python -m demo.ablation status $study
python -m demo.ablation kit $study --edition after-pilot
# After independent readers have filled their own blinded CSV forms:
python -m demo.ablation readers (Join-Path $study 'readers-after-pilot')
```

The first four slots form one complete paired episode. A later budget of 88 means 88 cumulative reservations across all invocations, including the first four. Each released pair has a unique slot in the canonical private `StatusMonitor/evaluation/ablation-015b1-live-01/runs.db`. Initial provisioning uses `init-journal`; existing records are checked and preserved. An invocation checks the release digest, exact body hashes, owner-only journal, explicit budget and writer lock. It commits the reservation before sending. A crash after reservation, or an ambiguous transport failure, blocks further sending pending operator reconciliation; resumption never retries that slot. Confirmed provider rejections also consume a slot. The raw result and usage receipt survive later parsing and semantic failures. The ledger cannot guarantee remote exactly-once billing after local storage loss. Preserve its original protected copy. Neither CI nor mock evaluation accesses a real key.

No production component imports the experimental runner. Future authorized dispatches are restricted to the sealed independent lab dataset and fixed endpoint. There is no production Dashboard deployment, automatic inference, new monitoring target or change to existing production approval constraints in this task.

## Frozen acquisition and transfer preview

Both final rounds completed on 2026-12-05. The 22 new physical interventions are the full final cohort. The earlier 11 feasibility events contribute zero groups. Each round made 78 production health guard reads. The maximum measured guard response was 31 ms in the first run and 32 ms in the second. Guard reads measure the health endpoint only.

| Contrast | First round | Second round | Interpretation available to a reader |
| --- | --- | --- | --- |
| A / B | A had zero cycles, 132 writer pulses and a 133.00 s commit gap. B had a 132.63 s completion-to-commit wait. | A had zero cycles, 131 pulses and a 134.02 s gap. B had a 132.44 s completion-to-commit wait. | Missing rows alone leave both explanations open. The completed check and writer/visibility records supply the distinction. |
| E / T | Observer timed out on both. Witness returned 200 on 13/13 for E and 0/8 for T. | Witness returned 200 on 12/12 for E and 0/8 for T. | The independent observer distinguishes a single-path symptom from a timeout shared by both monitored paths. |
| C / D | Median successful response was 737.43 ms in C. D returned 13/13 HTTP 503. | Median was 736.15 ms in C. D returned 13/13 HTTP 503. | Slow success and an observed error status have different impact. |
| F / G / H | Successful medians were 34.33, 111.32 and 34.61 ms respectively. | Medians were 43.62, 96.06 and 54.58 ms. | The loaded component reached about 0.5 CPU cores. All three cases stayed below the frozen slow-response criterion in both rounds. |
| I | Median 815.15 ms with target/observer CPU 0.503/0.500 cores. | Median 810.17 ms with 0.501/0.501 cores. | Multiple observations co-occurred. The evidence cannot apportion cause among them. |
| J | Observer and writer evidence withheld; witness succeeded on 13/13. | Same channel limits; witness succeeded on 13/13. | Impact on the observer path and its recovery remain unknown. |

All 20 episodes with observer recovery evidence recorded a subsequent successful commit, 0.163–3.083 s after release. The two J episodes retain unknown recovery from the submitted evidence. The host, implementations, workload and short windows are shared limitations. In particular F and H exercise the same target load; they provide repeatability evidence rather than two distinct mechanisms.

| Model arm | Requests | Estimated total input tokens | Peak per request |
| --- | ---: | ---: | ---: |
| Vanilla | 22 | 269,114 | 30,642 |
| RAG | 22 | 271,926 | 30,770 |
| Constrained | 22 | 273,726 | 30,865 |
| Constrained + RAG | 22 | 276,538 | 30,993 |

The 88 private request bodies occupy 2,683,044 bytes in total (largest 72,529). Input estimate is 1,091,304 tokens. At 512 output tokens per request the uncached estimate is USD 1.021230; at the 1,536 output cap it is USD 1.426734 using those estimated inputs. The conservative full-context reservation is USD 0.306912 per request, or USD 27.008256 across 88. These are alternative estimates and limits, not incurred charges. The paired four-request pilot has an estimated 35,726 input tokens, USD 0.0360105 at 512 outputs each and USD 0.0544425 at the output cap. Use a separate cumulative spending authorization before a live pilot.

For the RAG contrast, compare RAG versus Vanilla and Constrained + RAG versus Constrained within each event. For the constraint contrast, compare Constrained versus Vanilla and Constrained + RAG versus RAG. Compare the final plan and raw insight to each local control. Report paired improvement, tie, loss and ungradable counts by mechanism and stage, together with the opportunity denominators. Preserve both reader ratings and their disagreements. A benefit confined to published fallback text cannot be counted as an improvement in the original model answer. No human or real-model outcome was available at release.
