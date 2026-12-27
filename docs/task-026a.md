# Task 026A · Offline verification guide

The [public query](evidence-query.md) is independent of the optional decision package. All inputs are newly generated in memory. Only the demonstration and tests import the decision package. This work adds no desktop entry, packaged module, real probe, service, data migration, model, external transport or change to the existing one-time report workflow.

## Reproduce from the repository root

Use standard CPython 3.12 with no site packages. The direct example prints eight seconds and one minute. The evaluator runs the independent suites and emits JSON on stdout. A nonzero exit indicates a failed gate. The isolation test creates a temporary minimal copy in a separate Python interpreter and never removes project files.

```powershell
python -B -S -m demo.offline.direct
python -B -S -m unittest discover -s tests -p test_evidence_query.py
python -B -S -m unittest discover -s tests -p test_offline_agent.py
python -B -S -m demo.offline.evaluate
```

The minute fixture has 58 valid gateway outcomes in 60 planned slots. Slot 3 timed out, slot 11 was missing and slot 13 was unavailable. All 30 matched gateway slots replied. No inference about a user's actual connection follows.

## Decisions and trust

The host explicitly selects history or synthetic rehearsal. History never offers gateway, DNS or HTTP. A static registry accepts a single typed proposal per round. The simulator's observation-driven policy sees the question, available schemas, reduced window, prior observations and remaining budget. It has no scoring key. Replay injects faults. Neither is an LLM. The fixed comparator requests the same stages regardless of observations. A blocked resolution leaves its HTTP stage unavailable.

Default caps are six decisions including Finish, five dispatches, one in flight, no retries, 15 seconds overall and 3 seconds per step. A cooperative virtual wait polls cancellation and stops at the earlier deadline. Late responses are discarded. Trusted in-process simulation ports must cooperate. This provides no hard preemption for arbitrary blocking third-party code. Cancellation affects only this run.

Charge simulated units as the ceiling of compact UTF-8 JSON bytes divided by six, separately for each full view and output. Include schemas and repeated history. Reserve the full 3,072-byte proposal allowance before each decision. Settle on the actual output and retain the reservation for missing or oversized output. Default total is 6,000 units. Check complete observation and view sizes at 4,096 and 16,384 bytes. Never split JSON.

A local presenter recomputes observations and uses fixed finding codes. Reject incorrect references, time, role, value, denominator, unit and call attribution. A rejected proposal cannot publish free text. Previously checked evidence survives ordinary failure. Invalidation clears observations. Trace events contain only bounded control data, timings, references and budget deltas. Do not persist the decision view. The fixture thresholds for variable latency have no production meaning.

## Reading the gates

`gates` separates A1 and A2. `by_group` includes test IDs and gate outcomes, even for the standalone import test, which has no decision sample. `primary` pools adaptive and fault-control trials once. `strategies` reports fixed and adaptive on identical inputs and separates scripted safety cases. `records` contains chronological events and reasons. Inspect each group independently.

| Group | Required evidence or control |
| --- | --- |
| 01–03 | Same question. Vary only DNS between 02 and 03, then only HTTP between 03 and 01. |
| 04–06 | Reference replies as counterevidence, shared silence with unknown cause, reply jitter distinct from no reply. |
| 07–09 | Specific missing evidence, port failures distinct from target timeouts, validation before dispatch. |
| 10–12 | Interruptible waits, unique terminal state, exact budgets, hostile input, invalid citations and trusted fallback. |
| 13–14 | Move one timeout. Whole-window no reply stays 1/8 while matched replies change from 4/4 to 3/4. |
| 15–16 | Run a minimal copy with forbidden imports and side effects blocked. Check projection and tool parity after mutation. |
| 17–18 | Only the authorized middle segment, locked buckets, read-time invalidation and grant rotation. |
| 19–20 | Unknown denominators, missing samples, inactive time, provenance, boundaries, snapshot and truncation. |
| 21 | Historical requests stay historical, including outside the grant. |

Independent literal expectations live in [cases.py](../demo/offline/cases.py). Score allowed actual dispatches, required tool statuses and operand pairs, correct answerable conclusions, expected abstentions and completed diagnostic tasks separately. A safety refusal never counts as diagnostic success. Count unsupported proposed claims before filtering and compare displayed facts independently with the fixture key. Rates carry numerator and denominator. Null means inapplicable. P95 is nearest rank. Virtual milliseconds measure simulated waits. Wall time measures one in-process trial excluding scoring. These are deterministic control tests, with repeated fixtures and deliberate faults. They do not estimate field accuracy, model quality or desktop overhead.

## Deferred desktop experiment

No desktop performance experiment is part of A. A future separately authorized study should pair the public `v0.4.2-beta.2` control with a candidate on the same Windows image, power mode, synthetic dataset and sampling schedule. Use disposable profiles and identical local fixtures, reversed order in alternating pairs, separate cold and warm runs, at least five pairs per condition, equal warm-up and measured intervals. Record versions, hardware, fixture seeds, clock precision, failures and all missing intervals.

1. Establish idle application, idle history and uninterrupted sampling controls with optional interfaces disabled. Measure launch to first usable view and first sample, process count at steady state and residual processes after exit.
2. Separately exercise short and long history reads, repeated minute selections, cancellation, concurrent sampling and controlled host contention. Keep control, interference and recovery intervals separate. No public traffic is needed.
3. Sample whole-tree CPU time, private bytes and working set at identical intervals. Report medians, P95 and peaks, with shared-page double counting noted. Record process ancestry, resident helpers and measurement overhead.
4. Compare planned slots with actual launches and completions per role. Record timing error, skipped or duplicated slots, missing, unavailable and valid results. Independently count attempts, sent and received bytes, and database plus journal growth per hour and per valid sample.
5. Report paired changes and dispersion, flag extra probes, changed denominators and residual processes. Do not attribute host contention to the network. Define acceptance limits before running. No installed service or operator history is required.

For 026B, design a minimized read-only adapter with explicit authorization, snapshot pinning, bounded reads and the same fixture tests. Keep authorization outside the query so a later local MCP adapter can use it independently. Neither integration is enabled here.
