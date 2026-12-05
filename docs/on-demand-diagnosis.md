# On-demand diagnosis of a production snapshot

The local report and local knowledge search remain available offline. The AI + RAG panel adds an event-specific transfer preview to the production reader. Previewing, switching languages, opening history and exporting a report make **zero model requests**. The demo and the frozen synthetic evaluation commands use their original paths.

## Evidence and authority

1. Select Monitor 9, revision 1, a UTC range in the current rolling 24-hour snapshot, and an observed event. A healthy interval needs no model call. The event picker shows up to 50 events from the bounded timeline. Narrow the range for a busy period.
2. The reader pins the published generation. It rebuilds the selected event's E observations and H hypotheses from the existing report and retrieves applicable reviewed K comparisons. Period counts, coverage and success latency refer to the entire selected range. Missing measurements and contradictory observations retain their roles. Without an applicable comparison the preview offers zero requests.
3. Inspect or export the exact UTF-8 JSON body and its SHA-256. The destination, model, output limit and request limit appear beside it. The *approval digest* also binds the snapshot generation and cutoff, local scope and evidence mapping, event, knowledge versions and hashes, prompt, output contract, and budget. No snapshot or knowledge file is uploaded. The URL in the preview identifies the provider destination.
4. The loopback reader has no provider credentials. A same-origin confirmation with a custom header and an empty body authorizes one specific ticket in a private SQLite journal. A separate operator-invoked process reconstructs the bytes from the trusted snapshot before dispatch. The browser cannot supply a prompt, provider address, model, raw evidence or file path. A new publication or knowledge change invalidates the old approval. Refresh and inspect the new preview.
5. The model may select a reviewed, event-specific differential plan or abstain. The existing semantic validator checks references, conditional branches and event boundaries. The program restores supporting and opposing evidence, labels proposed checks as untested, and renders the same saved plan in Chinese, Japanese and English. The provider has no tools, database connection or recovery privileges.

The approved body contains bounded measurements, units, event-relative relations, temporary aliases, missing-evidence codes, and reviewed comparison identifiers and signatures. Local check IDs, UTC bounds, file locations, process identities, target addresses, credentials, logs and arbitrary prose stay outside the request. Extended local-only metrics fail closed. The fixed Responses API endpoint uses TLS, `store=false`, no redirects, and no environment-configured proxy. Provider retention and billing policies still apply.

## First real trial (separate operator authorization)

Use a built release of this version in its own directory. An older running dashboard serves its existing code and assets. Keep the publisher, host collector and monitoring containers running. In a **credential-free** PowerShell window set the following paths. The journal must be a new private directory outside Git, separate from the snapshots.

```powershell
$private = Join-Path $env:LOCALAPPDATA 'StatusMonitor\dashboard-production'
$snap = Join-Path $private 'snapshots'
$journal = Join-Path $private 'diagnostic-journal-v1'
$python = 'C:\GitHub\StatusMonitor\.venv-test\Scripts\python.exe'
# Preview-only reader, in the built release directory. Ctrl+C stops only this reader.
& $python -m dashboard --production-dir $snap --port 8767
```

After reviewing the pilot's purpose, selected scope, external destination and single-request budget, authorize enabling the private confirmation flow. Stop only the preview reader in its own terminal. Initialize the journal once, then start the same reader with the journal attached. On Windows initialization protects the directory with an owner-only inheritable ACL. Initialization refuses to overwrite an existing journal.

```powershell
& $python -m dashboard.invoker init --journal $journal
& $python -m dashboard --production-dir $snap --diagnostics-dir $journal --port 8767
```

In **AI diagnostics**, select a meaningful event and inspect the exact transfer. The current pilot model is `gpt-5.4-mini-2026-03-17`. The request budget is one, the output cap is 1,536 tokens, and the overall timeout is 25 seconds. Approval expires after 120 seconds and may expire sooner when a new snapshot arrives. For an offline command-line preview use the UTC strings and local event reference from this generation:

```powershell
& $python -m dashboard.invoker preview --production-dir $snap --start $start --end $end --as-of $asOf --event $event
```

Only after separate authorization, supply the key to a **separate** invoker terminal through the operator's existing secret workflow. Use the same release and paths, copy the approval digest to `$ticket`, and arm the invoker for that ticket. Confirm the checkbox and single-call button on the unchanged preview. The invoker can also be run immediately after confirmation with the wait flag omitted.

```powershell
& $python -m dashboard.invoker run --production-dir $snap --journal $journal --ticket $ticket --wait-seconds 90 --allow-external
```

The process exits after the ticket resolves or the wait expires. The private history's refresh button reads the local receipt. Changing language renders previously saved views. Markdown and JSON exports may contain private, local evidence references and should remain in operator-controlled storage. To return to preview-only mode, stop the dedicated reader and omit `--diagnostics-dir` at startup.

## Receipts and failure handling

| Outcome | Interpretation |
| --- | --- |
| Approved, expired or changed | No dispatch without a valid confirmation and armed invoker. |
| Validated or abstained | A completed response passed the contract. Abstention leaves the cause unresolved. |
| Simulated | The isolated HTTP transport returned a fixture. External requests are zero. |
| Fallback or failed | The provider or local validation failed. Any usable local report remains identified as deterministic. Known usage survives a validation or rendering failure. |
| Uncertain | A request might have reached the provider. Inspect the private receipt and the provider's accounting before considering any separately authorized trial. An interrupted in-flight ticket is never reclaimed. |

A unique ticket, atomic claim and one process lock bound dispatch. There are zero automatic retries. A crash between dispatch and receipt persistence cannot guarantee delivery or billing certainty. Output is restricted to 64 KiB of provider envelope. Usage and latency come from the receipt when available. Estimated cost is computed from the recorded model, service tier and token classes. An invoice amount is unknown. The UI never infers zero cost from a missing receipt.

Only the local account and its trusted administrators should control the release, snapshots and journal. The journal stores at most 256 approvals and shows the newest 30 in the list. A full journal declines new approvals. Keep old journals for reconciliation. There is no scheduled call, automatic cleanup or automatic regulation of a separate newly approved ticket.

## Acceptance and deployment boundary

Run `python -m pytest`, `python -m scripts.verify_dashboard_postgres`, and the dashboard's frontend build, unit tests and Playwright suite. The database exercise creates an isolated PostgreSQL projection and sends its 503 event through an in-memory MockTransport. The browser exercise uses a disposable production-shaped snapshot and journal. Both run without provider credentials. Public screenshots show synthetic evidence only.

For remote or AWS use, first design authenticated operator approval, TLS, a private snapshot channel, separate invocation identity with egress restrictions, secrets management, durable idempotency across replicas, audit retention and provider spending alerts. The local OS account and process lock currently define the trust boundary. Host metrics can use Node Exporter and Prometheus; deployment does not require a new Linux collector.

For the worker runbook experiment, Dashboard history behavior and the proposed short-lived evidence pin, see the [controlled fault study](controlled-fault-evaluation.md).
