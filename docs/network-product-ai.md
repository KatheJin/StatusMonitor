# Optional OpenAI advice for Windows network history

## Desktop V3 in 0.3.5 and 0.3.6

Open Troubleshooting for a saved one-time check or select a completed monitoring interval in Monitoring. The desktop runs independently of the developer dashboard. Review the local findings and the exact preview before approving one request. Selected observations are projected into counts and representative facts. The service receives only the finding-linked knowledge in the request. A retrieved card can remain local.

The V3 schema binds each finding to its investigation option, ordered evidence, counterevidence, knowledge aliases and three constrained clauses. The model chooses the focus, wording and order. The local parser checks the individual clauses and the assembled report. Unsupported claims, mismatched numbers and unknown references are rejected. Local results remain available. The 0.3.6 monitoring clauses identify public HTTPS outcomes before distinguishing no ICMP replies from partial replies. Unknown echo samples contribute to neither count.

The operator's 0.3.5 real V3 response passed validation with historical statistics, 378 input tokens, 300 output tokens and 5,692 ms elapsed. Guidance was retrieved locally but absent from this request. Joint use of monitoring statistics and retrieved knowledge in a live model request remains unverified. No accuracy advantage has been established.

## Separate developer workflow

Start the usual loopback network dashboard on port 8770. Select a completed run in **Network diagnostics**. Its measurements, deterministic findings, historical baseline and local runbooks work offline. **Investigate further** includes the existing preview profiles and offline simulation. **Analyze with your OpenAI key** opens a separate product workflow for that run.

## Desktop 0.3.4 report contract

The 0.3.4 Windows desktop requested `network-grounded-report-v2` in zh-CN, ja-JP or en-US. The original 8770 selection workflow and stored v1 receipts remain compatible. The signed-off request binds the run, evidence digest, language, exact serialized input, output schema, model and limits. Preview and polling never call a provider. One journal claim permits at most one request with no automatic retries. V2 budgets up to 1,280 output tokens and keeps the 16,384-byte input cap and 25-second timeout. Check the new estimate even if an earlier call used the same model.

The response has a ranked plan plus an original paragraph in controlled natural language. The model composes the wording, places the qualification and chooses the focus. The first choice determines which observations, comparisons and knowledge apply. The per-request grammar constrains allowed claims, qualifiers and read-only checks. A second local pass checks the plan, complete paragraph, quantities, polarity, supporting and contrary aliases, source digests and their relationship to the finding. Only validated wording is kept. Normal transfers can support a report with an empty plan. A null report and empty plan signal abstention. Invalid or missing text cannot be published as a successful v2 report. The local assessment, offline guidance and any available usage receipt survive rejection.

A local match does not imply transmission. Only finding-linked material enters the request. Context-only matches such as insufficient history remain local. A citation identifies guidance, never proof of causality. No extra diagnostic accuracy has been demonstrated. This constrained vocabulary limits paraphrasing and the report leads with a single finding. The local evidence and plan cover additional observations.

### Prior operator evidence

On December 12, 2026 the operator reported one real 0.3.3 call with independently configured BYOK. Model `gpt-5.4-mini-2026-03-17` used 536 input and 367 output tokens in 6,374 ms. The preflight estimate was USD 0.00465225 and the receipt estimate was USD 0.0020535. The latter is an estimate based on reported usage. Final billing was not verified. Item validation passed with `K-HOST@1#memory`. Different reports retrieved memory, connection-phase and history guidance. No key, raw report, private receipt or history is included here. This trial exercised v1 only.

## Configure and authorize one request

1. From the repository root, in an interactive Windows PowerShell, run the command below. Paste your own OpenAI API key at the hidden prompt. Configuration initializes a private product journal and stores current-user DPAPI ciphertext. It makes no model request. Use a credential-free shell for the web server.
2. Choose a reviewed OpenAI model in the dashboard and select **Preview one request**. Inspect the recipient, exact UTF-8 JSON body, SHA-256, estimated cost, output limit and timeout. The preview works without a key. For a run without applicable differential checks, or with oversized evidence, the page retains the local report.
3. If the data, model and price are acceptable, select the confirmation checkbox and **Authorize and send once**. Changing the model clears confirmation. Approval authorizes one POST to the OpenAI Responses API and zero retries. Refresh, history selection, status polling and language changes have no send authority.
4. Read the released steps, supporting observations, counterevidence, conditional follow-up and receipt in your preferred language. Terminal errors preserve the local report. If the sender stopped without a certain receipt, check your provider billing manually. Preserve the journal to prevent a replay.

```powershell
.\.venv-test\Scripts\python.exe -m dashboard.network_sender configure
```

Run the same command to replace the dedicated key, or use `python -m dashboard.network_sender forget` in the same environment to remove the product copy. Removing that copy preserves saved approvals and results. A request already sent cannot be recalled.

![Chinese network advice from an isolated browser session using a mock receipt and synthetic measurements](images/dashboard/network-product-synthetic.png)

## Input, output and cost

`network-check-selection-v1` builds on the existing network assessment, allowlisted projection, BM25 runbooks and reviewed differential procedures. The wire contains scoped observation aliases, bounded measured values and units, candidates, supporting and contrary relationships, missing evidence, reviewed knowledge and permitted conditional choices. Raw URLs, addresses, observer identifiers, absolute times, file paths, headers, logs and archive record IDs stay local. Read the precise payload before giving consent. The fixed HTTPS client uses direct OS routing, ignores proxy environment variables and does not follow redirects. If your policy requires an application proxy, use the offline workflow.

The model may return up to three option IDs in priority order or abstain. Each represents a finding, a primary check and an optional follow-up if the initial check is inconclusive. Publication verifies membership, applicability and duplication, then attaches the local evidence roles, ordered conditions, translations and applicable citations. An invalid item is rejected individually. An invalid envelope, refusal or unexpected model releases no model plan. Root cause stays unknown. The transport accepts no tools or executable instructions. The ordered checks remain operator decisions.

For v1 both reviewed models use low reasoning, a 512-token output cap and a 25-second network deadline. The preview uses serialized payload bytes plus a 512-token framing allowance, standard uncached input rates and the maximum output. It is a conservative estimate. The receipt estimate uses reported input, cached input and output tokens when the pricing and default service tier are known. Missing usage, latency or fees remain unknown. The provider bills the operator directly. [GPT-5.4 mini pricing](https://developers.openai.com/api/docs/models/gpt-5.4-mini) · [GPT-5.4 pricing](https://developers.openai.com/api/docs/models/gpt-5.4)

## Trust and recovery

The input limit is 16,384 serialized bytes. With the displayed framing allowance and output cap, a maximum-sized eligible preview estimates USD 0.014976 for the mini snapshot and USD 0.049920 for the full snapshot. Shorter previews use their actual byte count. The sender presents the key to the fixed HTTPS origin as a bearer authorization header. The key is excluded from the model input, browser, journal and application logs.

The web process checks configuration presence and never resolves the secret. The same-origin POST accepts only the bound run, model and approval digest. A private SQLite journal records the intent before a separate fixed-command process starts with a minimal environment. Only the sender opens its designated DPAPI file. It reads the archive in a read-only SQLite transaction, reconstructs the approved request and checks the complete preview before transmission. A unique ticket, atomic claim and OS writer lock limit dispatch to one attempt. A receipt is recorded before local publication. An interrupted in-flight attempt becomes uncertain and cannot be replayed with that ticket. Each language reads the same stored selection.

The default Windows network archive, product journal and product key live in three separate current-user Local AppData directories. The journal is capped at 256 entries and fails closed at capacity. Retain it across restarts. These protections assume a trusted Windows account. Other programs running as that user can potentially use the same DPAPI and filesystem privileges. Server-side `store=false` does not guarantee zero provider retention.

An unclaimed approval expires after 120 seconds. An in-flight claim older than 60 seconds is shown as uncertain. Saved results reopen by exact ticket. If baseline samples have rolled out of the bounded network archive or the knowledge version has changed, the new preview has a different ticket. The previous record stays in the private journal.

Only the ordinary Windows 8770 instance using its default history can launch this sender. Isolated CI uses an explicitly injected HTTP mock. OpenAI-compatible and Ollama remain offline preview profiles. Real paid product acceptance requires the operator's key, review of an eligible run and a separate single-request confirmation. The four older OONI receipts used their own research contract and journal. [Offline review](ooni-network-results.md)
