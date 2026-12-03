# Grounded diagnostics with the OpenAI Responses API

The independent reporting CLI defaults to offline execution. OpenAI is an optional, manually invoked provider. The HTTP adapter uses the project's pinned HTTPX 0.28.1 on Python 3.12, keeping the existing dependency set and a single application-controlled retry budget. The monitoring API, both workers, the detector and database schema have no dependency on this feature.

## Offline, mock and transfer preview

The following PowerShell commands work without a key or a database. The frozen `mixed-path` case contains an HTTP 503 and an independently failed control. Its response tests the ability to retain opposing evidence. For a local monitoring report, replace `--synthetic-case mixed-path` with the existing Monitor, recorded revision and UTC interval arguments. Synthetic mode rejects all monitoring inputs. The older `--mock-provider` and `--mock-explanation` flags retain their original behavior.

```powershell
python -m reporting --synthetic-case mixed-path
python -m reporting --synthetic-case mixed-path --provider mock --format json
python -m reporting.evaluation

$model = "gpt-5.4-mini-2026-03-17"
$preview = python -m reporting --synthetic-case mixed-path --provider preview --model $model --max-requests 1 | ConvertFrom-Json
$preview.body | ConvertTo-Json -Depth 20
$preview | Select-Object body_bytes, max_requests, external_requests, approval_sha256
```

The preview includes the entire logical outbound JSON body, the destination, prompt version, evidence version and request cap. It reads no key. The digest binds the canonical wire bytes, source scope, model and maximum request count. A change to the input, endpoint payload or budget invalidates that approval. A digest identifies reviewed data; authorization to send it and incur charges comes from the operator. Keep production previews and reports private.

## Single synthetic live acceptance, only after separate approval

Use an existing protected `OPENAI_API_KEY` environment secret. Keep the key out of shell history, source files, CI secrets, command arguments and pasted output. Select a model supporting Responses and strict Structured Outputs with `--model` or `STATUSMONITOR_OPENAI_MODEL`. This release's local/CI acceptance used no paid calls. The following is the proposed **one invocation, one request** trial, using the preview above.

```powershell
$result = python -m reporting --synthetic-case mixed-path --provider openai --model $model --max-requests 1 --approve-transfer $preview.approval_sha256 --format json
$runExit = $LASTEXITCODE
$path = Join-Path $env:LOCALAPPDATA ("sm-synthetic-diagnosis-" + [guid]::NewGuid() + ".json")
$result | Set-Content -LiteralPath $path -Encoding utf8
$result | ConvertFrom-Json | Select-Object diagnostic_run, diagnostic_provider, grounded_diagnosis
python -m reporting.evaluation --score-result $path
```

Inspect `$runExit`: 0 denotes a completed report, 2 a scope/input failure, and 3 a requested diagnosis that fell back. An API failure can still incur a charge. Keep the fallback receipt and stop after that invocation. The cap applies to the process; invoking the command again creates another budget. The saved-result scorer reads only local synthetic live-result files, including fallbacks with an external attempt. It trusts the local file's provenance. The regular CLI also supports live monitoring scopes with an exact matching approval. The proposed acceptance authorizes only the named synthetic case once separate permission is given.

As checked on 2026-12-03, standard GPT-5.4 mini prices per million text tokens are USD 0.75 input, 0.075 cached input and 4.50 output. For planning, 1,500 uncached input tokens and 600 output tokens would cost about USD 0.003825 for one request. With the same input assumption and the 1,536 output token cap the estimate is USD 0.008037. Input tokenization, actual usage, account access and current pricing require real verification. These scenarios are estimates, not invoice limits. The model is configurable. Unknown prices, tiers or incomplete receipts produce a null estimate. [Model and pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

## Transfer and response contracts

`diagnostic-evidence-v2` assigns temporary E aliases to locally computed measurements. The allowlist covers actual checks and UP/DOWN counts, observed/expected slots, scored/eligible anchors, success-only p95 with its denominator, and bounded facts supporting a candidate. Relations carry an H alias, observed event class, relative alignment category, supporting and opposing references, approved missing information, open alternatives and diagnostic codes. Exact timestamps, source record IDs, target URLs, hostnames, adapter names, IP addresses, user paths, error messages, logs, headers and HTTP bodies stay outside the model input. The key is used only in the TLS Authorization header. The second outbound validator checks nested keys, scalar types, metric units, codes and references before creating a request.

The endpoint is fixed to `POST https://api.openai.com/v1/responses` with strict `text.format` JSON schema, `store=false`, and a standard service tier. No redirects, environment proxies, remote tools or conversation history are used. `store=false` addresses response storage. Separate platform retention policies and abuse-monitoring controls still apply. [Responses API](https://developers.openai.com/api/reference/resources/responses/methods/create) · [Structured Outputs](https://developers.openai.com/api/docs/guides/structured-outputs) · [Data controls](https://developers.openai.com/api/docs/guides/your-data)

`grounded-zh-v2` asks the provider to compose a Chinese summary and diagnostic paragraphs using cited clauses. The model chooses focus, ordering, connective wording, support and counterargument structure. The output also lists confirmed observations, explanations, alternatives, missing evidence, checks and uncertainty. The local validator resolves each clause, prints measured quantities and units, requires the correct evidence roles and rejects invented facts, omitted opposition, unapproved natural-language assertions or upgraded certainty. No unconstrained prose enters the authoritative diagnosis. The deterministic report remains intact on refusal, invalid syntax, incompatible schema, semantic failure or transport failure. A period with a truncated timeline, more than eight candidate relations or over-budget evidence calls for a shorter report; counterevidence is never dropped to fit the prompt.

## Bounds and receipts

| Boundary | Behavior |
| --- | --- |
| Input / output | 12 KiB evidence, 24 KiB request body, 1,536 maximum generated tokens, 64 KiB HTTP response envelope and 8 KiB structured text. Reject unexpected compression, multiple answer texts, extra fields, duplicate JSON keys and tool calls. |
| Time | Connect and write 3 s, pool 2 s, read ≤15 s and whole attempt 30 s. One request by default; an explicitly previewed two-request budget permits one bounded retry. A short Retry-After may be honored up to 2 s. |
| Retry | Connection establishment, short rate limiting and selected server errors may retry. Authentication, quota, missing model, redirect, refusal, incomplete output, malformed responses, ambiguous read timeouts and grounding failures return a categorized fallback. |
| Telemetry | Requested and recognized returned model IDs, per-attempt latency and usage, overall elapsed time, external request count, validation, fallback, and real model participation. Published estimates use cached/uncached input and output receipts at known standard-tier prices. A missing receipt leaves the total unknown even when a later attempt has a known subtotal. |
| CI | No external key is configured. Real transport is blocked when CI or GITHUB_ACTIONS is present. HTTP contract tests inject HTTPX MockTransport with a fake bearer value; the synthetic mock itself has no HTTP client. |

## Evaluation

`diagnostics-eval-v1` includes 15 synthetic cases, including three separately held-out combinations (future control observation, two distinct events, disk load with healthy HTTP). Inputs and oracle labels are independent of the generated report. Oracle files are never transferred. Seven additional output corruptions exercise aliases, missing opposition, certainty, quantities, denominators, missing data and attempted instruction injection. MockTransport tests independently exercise HTTP envelopes, retries, costs and deadlines. Changes to the frozen stimulus or oracle require a new evaluation version for longitudinal comparison.

For deterministic and local mock modes, the run observed 15/15 structurally valid, 23/23 correctly assigned supporting/opposing references, 0/13 unsupported candidate claims, 15/15 cases consistent with the oracle, 15/15 preserving uncertainty and 0/15 fallbacks. The three held-out cases passed in both modes. All seven adversarial outputs fell back. The structural measure for deterministic mode is presence of the local report structure; for model output the JSON shape is checked separately from semantic validation. Reference accuracy checks named roles and expected citations. Unsupported-claim rate covers published candidate relations. Fact consistency checks observations, candidate classes, counterevidence, counts, coverage denominator and success p95. Semantic rates with zero published claims or zero applicable references have a null denominator. Examine fallback alongside these rates.

The local modes used zero API tokens and incurred zero API cost. The operator subsequently verified one live synthetic `mixed-path` request (4,515 ms, 748 input and 179 output tokens, estimated USD 0.0013665). Its validated result covers that case only. See the [resumable batch guide](continuous-evidence.md) for separate evaluation of the remaining cases. Natural monitoring and production diagnosis quality require separate evidence.
