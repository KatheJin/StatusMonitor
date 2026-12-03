# Local knowledge retrieval

Use local runbooks to decide what to check next. The reporting command works without the library unless the reader explicitly requests it. Lookup reads reviewed files from the checkout. It makes no network request, needs no model, and changes no monitoring or Shadow state.

```powershell
python -m reporting --synthetic-case mixed-path --knowledge --lang zh-CN
python -m reporting --synthetic-case overlap --knowledge --lang ja-JP --format markdown
python -m reporting --read-report $privateReport --knowledge --lang en-US
python -m reporting.batch show --journal $privateJournal --case overlap --knowledge --lang en-US
python -m reporting.knowledge --scope grafana --symptom panel_empty --term inspector --lang en-US
python -m scripts.evaluate_runbooks --details
```

Text, Markdown, JSON and UTF-8 Markdown export use the existing reporting options. A saved report's previous knowledge appendix is discarded on read. An explicit lookup resolves today's approved revisions. Preserve an original export for historical audit. Viewing a saved evaluation does not regrade it. OpenAI transfer previews and live calls do not accept the knowledge option.

## Corpus and citations

The [review manifest](../knowledge/manifest.json) selects one revision of each book. Each section is an authored runbook paragraph group with a scope, symptom triggers, optional prerequisites, source locators, evidence requirements, a diagnostic step and a limitation. The three language editions share the same citation. For example, `K-HTTP@1#origin` recommends locating the first proxy or origin hop that recorded an error. A 503 and an unreachable same-path control remain independent observations with their original evidence roles.

| Book | Reviewed sections | Primary sources |
| --- | --- | --- |
| [HTTP](../knowledge/K-HTTP.v1.json) | Trace 5xx responses; distinguish gateway/upstream waiting for 502/504 | [RFC 9110 §15.6](https://www.rfc-editor.org/rfc/rfc9110#section-15.6) |
| [Transport](../knowledge/K-TRANSPORT.v1.json) | Client timeout phases; DNS, TCP and TLS timing | [HTTPX exception hierarchy](https://www.python-httpx.org/exceptions/), [curl connection timings](https://curl.se/libcurl/c/CURLINFO_CONNECT_TIME_T.html) |
| [Host](../knowledge/K-HOST.v1.json) | CPU ownership, memory pressure and disk I/O latency | [Microsoft performance troubleshooting](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/troubleshoot-performance-problems-in-windows) |
| [Link](../knowledge/K-LINK.v1.json) | Interface utilization, queueing, loss and independent controls | [Microsoft network counters](https://learn.microsoft.com/en-us/windows-server/networking/technologies/network-subsystem/net-sub-performance-counters) |
| [Runtime](../knowledge/K-RUNTIME.v1.json) | Container usage/limits, PostgreSQL waits, worker execution versus commits | [Docker stats](https://docs.docker.com/reference/cli/docker/container/stats/), [PostgreSQL 16 statistics](https://www.postgresql.org/docs/16/monitoring-stats.html), immutable repository source listed in the book |
| [Power](../knowledge/K-POWER.v1.json) | Sleep/wake boundaries and reboot classification | [Microsoft power diagnostics](https://learn.microsoft.com/en-us/windows-hardware/design/device-experiences/powercfg-command-line-options), [Windows reboot events](https://learn.microsoft.com/en-us/troubleshoot/windows-server/performance/troubleshoot-unexpected-reboots-system-event-logs) |
| [Observability](../knowledge/K-OBS.v1.json) | Scrape health versus user availability; panel versus source query | [Prometheus jobs and instances](https://prometheus.io/docs/concepts/jobs_instances/), [Grafana query troubleshooting](https://grafana.com/docs/grafana/latest/visualizations/panels-visualizations/query-transform-data/troubleshoot-queries/) |

The operational comparisons are project-authored guidance informed by the cited sources. No historical incidents are asserted. The manifest stores review dates, the inclusive review horizon, approval/revocation and a SHA-256 of the UTF-8 file normalized to LF. Each source index points to a specific official document or immutable project file. Runbook IDs and section IDs remain stable; a change after publication requires a new revision, digest, source check, language review and PR. Expiry is checked using the current UTC date, separately from the report's observation period. Update the review manifest after confirming applicability. A withdrawn entry is a tombstone; an older revision on disk is never reactivated implicitly.

The repository and its review manifest are the trust root. A checksum detects unreviewed file changes and is not an author signature. Unlisted files are ignored. Unresolved declared conflicts suppress both eligible documents before ranking, including one-sided declarations. Conflicts are curated; the engine does not infer contradictions in arbitrary prose. Corrupt active content or invalid metadata withholds the entire appendix. Missing/expired/no-match knowledge leaves the evidence-only report usable.

## Ranking and evidence boundaries

The report reuses its checked evidence packet. It forms a separate query for each event and candidate using the observed symptom, supporting measurements and applicable component. A 4xx cannot select the 5xx procedure. A bare gap can suggest checking worker writes; it cannot establish a sleep transition. High link throughput without a qualifying HTTP event cannot produce a contention diagnosis. The standalone lookup also serves operator-declared scopes such as PostgreSQL waits, a blank Grafana panel or memory pressure. The reporter does not invent those observations when the monitoring contract cannot supply them.

An in-memory metadata index first checks scope, triggers and required context. BM25 ranks eligible paragraphs using language-neutral codes and terms plus the editorial English guidance and evidence requirements, with a fixed citation tie-break. The default is three results per query (maximum five). Within a hypothesis distinct matches are retained up to that same bound in query order. The reporting evidence contract bounds the number of hypotheses. No passages are fetched from links at runtime. The report language is selected after retrieval, so switching language cannot change rank or citations. The lookup CLI accepts normalized symptom codes and optional lexical terms, not arbitrary natural-language questions.

- **E** identifies an actual observation or aggregate. The local index resolves each alias to its original evidence reference.
- **H** identifies an existing candidate and keeps its supporting, opposing and uncertainty fields.
- **K** identifies reviewable knowledge. It can motivate a comparison and specify evidence needed. It cannot appear as observation support, mark a test as completed, or establish a cause.

## Reproducible evaluation

The independent [relevance fixture](../tests/fixtures/runbook-relevance-v1.json) fixes the review date, top-K, acceptable paragraph IDs, an English action rubric, synthetic adverse mutations and expected sets for a paired comparison. The evaluator ranks the real local corpus. Temporary copies represent expired, revoked, conflicting and tampered content and an unlisted instruction-injection document. The unchanged 15 diagnostic stimuli and their original oracle still run separately.

At K=3, macro recall and mean reciprocal rank use the 20 positive queries. Returned precision and citation accuracy use all returned paragraphs. Citation accuracy independently resolves the document revision, paragraph, source locators and guidance. Abstention requires a completed lookup with no hits; an integrity failure must produce the separate unavailable state. Applicability is a proxy: a returned paragraph must have a relevant identifier and contain the independent rubric's expected terms in its proposed step. This check does not measure operator usefulness or diagnose a real cause.

| Offline measurement | Result |
| --- | --- |
| Recall@3 / MRR@3 | 1.00 / 1.00 |
| Relevant hits / returned; resolvable citations / returned | 22/23; 23/23 |
| Correct abstentions; required integrity fallback | 8/8; 1/1 |
| Suggested steps passing the applicability rubric | 22/23 |
| Paired baseline reports preserved; expected citation sets | 15/15; 15/15 |
| Reports with additional cited guidance | 9/15, with 15 paragraph recommendations across these reports |

For a connection-pool-specific question the first hit is the timeout procedure, but lookup also returns broader DNS/connection/TLS timing advice. This is the extra hit in the precision denominator. The deterministic paired reports already supplied 29 diagnostic check lines. Added citations and more specific comparisons do not imply 15 novel fixes. The small, code-oriented benchmark does not measure multilingual free-text retrieval, live model performance, or root-cause accuracy.

## Bounded change to the v4 contract

The v4 wire schema's independent enums could admit a valid follow-up test for the wrong hypothesis. Version `grounded-plan-v4.1` / `diagnostic-plan-v4.1` offers only prevalidated complete options such as `H1:process_pressure>H2:link_queue`. For each pair of same-event competitors the menu uses a single orientation. The model can abstain or select up to three options. The local validator independently rechecks the expanded choices, candidate and event boundaries, uniqueness, discriminating tests and follow-up differences before publication. Evidence roles and certainty are still constructed locally. A selection set can still fail local validation, for example if it repeats a primary hypothesis. Prior v4 journals remain readable in all languages. A fresh request digest and journal are required for a separately authorized future retest. No live v4.1 claim follows from the fixture tests.

## Task 011C proposal

`reporting.knowledge.prepare_context` is a local draft input adapter. It resolves approved knowledge afresh and returns typed E/H/K links, paragraph digests, comparison-input codes and caveats. It omits raw document prose, source URLs, file paths and local database identifiers. Its 12 KiB cap fails closed without trimming counterevidence. No current provider accepts this context, and the appendix is assembled after the existing report. Retrieved documents are data and there is no execution interface.

For 011C, combine that context with the existing de-identified observation packet under a new, previewable transfer contract. Require a model to cite a valid K for a proposed check and valid E references for observations, retain H counterevidence and phrase prospective outcomes conditionally. Resolve citations and render authoritative facts locally. Test fabricated citations, swapped E/K roles, injected instructions, scope mismatch, revocations and conflicting documents before a separately budgeted synthetic pilot. Compare operator usefulness and appropriate abstentions against both the deterministic baseline and lexical-only advice.

Consider local embeddings only when a broader held-out set demonstrates misses caused by paraphrases or cross-language vocabulary. Compare hybrid lexical/vector ranking to the same relevance and rejection benchmarks with explicit latency, memory and storage budgets. Consider pgvector only when corpus size, concurrent readers and revision updates justify a persistent index. Keep approval, scope, expiry, conflict and role validation independent of the ranking implementation.
