# Optional network investigation on 8770

For the Windows product workflow with an operator-owned OpenAI key and single-request approval, see [OpenAI advice for network history](network-product-ai.md). The simulation below remains available offline.

Open a completed network test, expand **Investigate further**, and choose **Review local checks**. This reads the selected assessment and reviewed runbooks. The section includes a redacted request preview, local evidence lookup and an explicit **Run offline simulation** button. The three simulation settings return an ordinary draft, a draft with one misassigned evidence role, or a model-unavailable result. Selecting a profile, revisiting history, refreshing or translating the page sends no model requests. No action runs a suggested check. The same interface works in Chinese, Japanese and English.

![Saved synthetic 503 and slow-response case with a rejected recommendation](images/dashboard/network-advice-synthetic.png)

## What can be published

The unchanged `network-assessment-v1` owns observations, phase classification, limitations, historical baselines and the unknown root cause. The new projection consumes its completed findings. A local evidence alias resolves to the original run and stage on the device. Generated explanations can propose how to distinguish alternatives. They cannot edit a finding.

* The model-facing projection assigns temporary E aliases to measured facts, S aliases to scopes and H aliases to findings. Only reviewed metric names, categorical outcomes, bounded numbers and units enter the payload. IP addresses, interface indexes, target names, URLs, original IDs, absolute timestamps, system settings, operator notes and credentials stay out. Historical tickets remain contextual material. A historical reference can never become current counterevidence.
* The local BM25 index and a separately pinned network supplement return active, reviewed paragraph-level K citations. Knowledge can justify a test. It cannot serve as field evidence. A relation can qualify for an additional procedure when a particular paragraph matched. For instance, HTTP 504 permits the gateway deadline check, while 503 alone only qualifies for the origin status comparison. A missing or expired corpus leaves the evidence-only procedures available.
* Each item proposes a first check, two distinct expected observations and, optionally, a different follow-up if the first check is inconclusive. A per-request schema limits vocabulary. Local validation independently checks finding, permitted test, conditional branches, knowledge applicability, observed anchor and opposing observations. Duplicate or unrelated proposals and unsupported certainty are rejected with a position and a safe reason. A supporting subset must retain the anchor; the local renderer restores the full supporting context. All required contrary evidence must be present in its proper role.
* A bad individual item cannot erase valid siblings. A malformed or oversized envelope produces no model content. Unsupported narrative is never rendered. The unconditional factual report remains available on failure or abstention. Novel procedures outside the reviewed catalog still need a separate technical review.
* Published text and conditional outcomes come from reviewed multilingual renderings. A model can organize alternative checks and conditional ordering. This study gives no evidence yet that a real model chooses a better investigation.

The dashboard imports no live sender or approval journal for its network endpoints. The GET prepares a preview. The same-origin POST accepts only a digest-bound, offline simulation with a bounded timeout and zero retries. The digest is computed using the existing approval function over the exact candidate body, model/destination profile, assessment identity, prompt and budget. It is not a live authorization. Recompute on submission. A changed preview returns HTTP 409. The existing production snapshot invoker and its separate one-shot journal remain isolated.

## Provider configuration

`reporting.network_advice.Profile` holds a provider, model and secret-source **kind** (`none` or `operator_secret_store`). It accepts no credential value. Preview dialects are OpenAI Responses, OpenAI-compatible Chat Completions and Ollama Chat. The browser selects fixed examples. Custom model identifiers may be used in an offline Python preview. Compatible and Ollama destinations are placeholders for future operator-local configuration. Their server capability, model support and authentication are unverified. There is no URL entry field or active connector. The web process does not resolve secret references. Before any live activation, the operator-only caller must resolve the configured origin and credential, enforce one-shot claims and revalidate the exact bytes. An existing production-monitor approval cannot authorize a networking request.

## Frozen comparison and limitations

`demo/network_advice/cases.json` contains 3 development cases and 12 separately specified evaluation fixtures. They are synthetic observations, not independent real network failures or a blind model-quality test. Expected observations and citations stay in the evaluator. Each case flows through the 017C assessment and the same redactor as the browser. `protocol.json` freezes the case digest and the exact C/D request digests, sizes and estimated budgets at the review date. Changes require a new protocol before paid comparisons. The earlier 84-request study remains separate. [Previous ablation results](diagnostic-ablation-results.md)

| Arm | Material and release |
| --- | --- |
| A | Observed findings and the original deterministic next check. |
| B | A plus local applicable procedures, alternatives and reviewed sources. |
| C | A plus a simulated provider using base evidence-linked checks. |
| D | The same simulated provider, limits and evidence as C, plus B's applicable knowledge comparisons and procedures. |

The primary metric is the number of applicable, executable **additional checks relative to B**. Evaluate raw proposals, schema validity, individual dispositions, conditional order, field evidence and the final report separately. Record contrary-role mistakes, assertions of cause, inapplicable or non-discriminating checks, abstention and fallback. A raw item may violate several rules; rejection counts use the first failing rule per item. Unknown prose quality and practical benefit remain unscored. For a later paired operator review, hide arm names and compare whether the proposal requests an available measurement, states distinguishable outcomes and changes the operator's next step versus B. Record useful, equivalent, harmful or unassessable with a reason. Do not score an abstention as a successful model answer.

In the 12 held-out fixtures, all four arms retained the expected observed findings. Ten cases had a relevant, finding-linked K reference and two had no eligible model investigation. Each mock arm returned suggestions in 10/12 and abstained before invoking the provider in 2/12. D chose a different first check for at least one finding in 6/10 actionable cases; every selected procedure was already available in B. The difference measures selection by a programmed mock. Token usage and real model latency are unknown. External cost was zero. The mixed-reply challenge also passes the raw request schema while a semantically misassigned evidence role is correctly rejected.

A Windows historical replay used the already saved ordinary-network result with two successful HEAD transfers and zero comparable predecessors. It returned history guidance and zero eligible model calls. Separate loopback tests use a real fixture HTTP 503, connection refusal and a responding control. Isolated tests verify the selected runbook and mock release. These observations do not measure WAN reliability, model quality or diagnostic accuracy.

```powershell
python -m demo.network_advice.study evaluate
python -m demo.network_advice.study evaluate --case overlap --details
python -m demo.network_advice.study preview --details
python -m demo.network_advice.study preview --case listener --arm D --details
```

The detailed evaluation retains raw mock answers, typed rejection reasons, published suggestions and conditional sequences. The approved procedure catalog structurally bounds novelty: D can add a conditional sequence to B's menu, but cannot invent a new procedure. Whether the sequence improves the next decision requires separate assessment. To review an independently saved synthetic answer offline, project it into a private JSON object with `case_id`, `arm`, `body_sha256` and `answer`. Run `python -m demo.network_advice.study review --case listener --arm D --response <private-file>`. The tool verifies the frozen slot. A digest verifies association with the expected body, not provider receipt authenticity. Keep the original receipt separately.

## Next authorization

The synthetic pilot below is paused. The current proposed experiment uses frozen third-party historical measurements. [Public network benchmark and offline previews](public-network-benchmark.md)

Proposed pilot: two synthetic cases (TCP refusal with a responding control; HTTP 504 plus observer CPU pressure), each paired C and D on `gpt-5.4-mini-2026-03-17`, low reasoning effort. Four requests maximum, 1,024 output tokens each, 25 s, zero retries. The preview can be run offline and makes no calls. Use a **new private pilot journal**, separate from both the old study and product journals. Bind each slot to the preview hash, endpoint, model and budget, reserve once before sending, save raw response and usage before item validation, and stop on model mismatch, missing receipt, stale material or insufficient budget. Verify live pricing and availability before authorizing. Assess B first; stop after this pilot unless an applicable benefit beyond B is observed. No live executor for this network protocol is enabled in this release.

At the repository's recorded rates of USD 0.75 per million input tokens and USD 4.50 per million output tokens, estimated ceilings for the four requests total **USD 0.03060825**, using UTF-8 request bytes plus 512 tokens of framing allowance for each input. This is a planning estimate, not a provider billing guarantee. Proposed cumulative authorization is **USD 0.04** with a pre-send token/rate check. No current spending authorization is implied.

## Future ML use

A future model could detect phase-specific deviations after enough distinct comparable sessions accumulate. Partition by observer, transport and DNS responsibility, target, method, response status, route identity and provenance. Keep lab and public paths separate. Keep later samples and overlapping windows outside the training split. Establish time coverage, seasonal variation, independent affected events and false-alert exposure before training. Current 8770 history is insufficient. Reuse the existing median/MAD reference as the baseline. Production GET-based Shadow scores remain a separate population.
