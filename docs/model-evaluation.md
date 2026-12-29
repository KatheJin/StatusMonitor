# Choosing tools on synthetic saved intervals

Windows still uses [local rule analysis](windows-desktop.md#analyze-one-saved-selection). The evaluator runs from a checkout with Python 3.12. It accepts a finite exercise name, creates a new temporary SQLite archive and pins a read-only selection. Do not supply history, MCP grants, prompts, credentials or service addresses. No experimental modules, SDK or transport are packaged.

## Reproduce offline

From the checkout root, with assertions enabled:

```sh
python -B -S -m demo.offline.evaluate
python -B -S -m demo.model_eval.legacy
python -B -S -m demo.model_eval.evaluate
python -B -S -m demo.model_eval.evaluate --case gap-compound --policy account
python -B -S -m demo.model_eval.evaluate --case gap-compound --policy locate
python -B -S -m demo.model_eval.evaluate --case negative-compound
python -B -S -m demo.model_eval.evaluate --case gap-compound --fault foreign
python -B -S -m demo.model_eval.pilot
```

The first two commands replay 21 earlier scenarios and 63 desktop cases. The third grades both scripts, the unchanged desktop rules on the shared subset, and separate fault injections. The last command only prints the proposed parameters. The scripts mimic decision policies. No output from these commands measures live model quality.

The generator uses seed 26122908. Eight complete families (40 exercises) form a fixed holdout across geometries, sampling intervals and paraphrases. Forty exercises cover the other families. All questions come from a closed, reviewed Chinese vocabulary. The desktop gets its equivalent preset. Compare only the 49 overlapping prompts. These fixtures and answers are public and inspectable. The split does not establish generalization.

## Follow a decision

1. The host owns a newly created synthetic selection. The shared loop still enforces six decisions, five tool calls, a 15-second total and three seconds per step, byte caps and simulated units. Desktop dispatch still checks its predetermined next query. Only the separate evaluator uses a choice of actions.
2. The provider sees one sentence, relative offsets, temporary references, observations and strict functions. The host regenerates the permitted set before execution and checks current authority, file identity, parameters, duplicate calls, deadlines and cancellation. The prompt contains no exercise label, grading key or prescribed order.
3. A joint round requires two simultaneous reference non-replies. A count can end after one summary. Timing may need event detail. A focused read must match the interval derived from verified detail, including the last scheduled slot. An offset of zero denotes selection start. Only the host translates offsets to session slots and UTC.
4. For a compound question, `coverage` separates missing, unavailable, timeout and unreachable gateway samples in the verified intersection. It uses no further database read. It can precede or follow location. A gap inside one located period also needs a focused read. Neither order can bypass the same evidence requirements. The 32-row cap includes the gateway and both references. Minute, mixed, long, partial and clipped selections retain available lane counts and suppress unsupported pair timing.
5. A finish must cite the complete current reference set exactly once and preserve every limitation. Only bounded interpretation and advice categories are accepted. The host constructs the displayed rows. Scheduled span and nominal coverage do not measure downtime. Echo results cannot identify the responsible operator or quantify meeting audio loss.

For the paired examples the start is 07:49:40 UTC. The reference failures occupy slots 6 through 26 at two-second intervals. Both variants have 95 replies across 120 planned samples. Only one has a gateway timeout at slot 16. In the other, no gateway sample exists there. Compare `facts.coverage.exceptions` and `facts.events.groups`. The failed trace should end in `references` with no answer.

The independent scorecard reconstructs slots before executing the runner. It checks fields (including unexpected or missing values), times, required and surplus calls, displayed evidence, abstentions and rejected proposals. Fractions are [numerator, denominator]. A zero denominator means no opportunity. Inspect raw outcomes, executed actions and displayed answers separately. Failures remain in the denominator. The legacy scorecard retains its original units.

## Optional SDK check

Use an isolated environment. The installation command downloads packages. The check itself uses injected HTTP only.

```sh
python -m pip install --only-binary=:all: openai==2.54.0 httpx==0.28.1
python -B -m demo.model_eval.sdk_checks
```

See the [Python SDK](https://github.com/openai/openai-python), [function calls](https://developers.openai.com/api/docs/guides/function-calling/) and [reasoning protocol](https://developers.openai.com/api/docs/guides/reasoning/). The SDK subprocess has an allowlisted environment and no inherited model configuration. It serializes one strict call at a time. The parent checks authority again at the transport boundary. Short IDs map to original call IDs only within this conversation. The stateless transcript replays necessary encrypted items in memory. Plain reasoning, unsupported items, extra calls and arbitrary text cannot become facts. Errors do not trigger retries or rule substitution. Cancellation terminates and reaps the local child. Remote billing may still occur after dispatch.

## Review the four-question proposal

The proposed order is `complete-count`, `gap-compound`, `negative-compound` and `minute-compound`. Two offline paths suggest 2, 5, 4 and 2 requests. Neither these counts nor an expected path is sent. The first question tests the protocol. The middle two use identical wording and differ at one gateway slot. The last can support only coarse counts. The old six questions still exercise 19 injected requests in `sdk_checks`. They run separately and have no live entry.

Each step records offered names, eligible investigation tools, evidence readiness for a correctly formed finish, the proposed and executed action, local references, timing and refusal. An early finish may be listed but fail evidence checks. Only steps with at least two valid investigations offer a choice. The two scripts demonstrate possible orders. An actual paired exchange would establish protocol operation. For a real provider, `verified_choices` counts an executed choice only after a completed exchange and an independently verified result. Its denominator includes dispatched multi-tool opportunities even on failure. Equal orders can be correct. Nothing here tests arbitrary natural-language diagnosis.

Run `python -B -m pytest -q tests/test_pilot_review.py` to rehearse in a clean child with a disposable home, simulated time and blocked external I/O. It checks duplicate starts, interruption after durable reservation, missing usage, cancellation, a step over three seconds and a fifth wait crossing 15 seconds. The question clock includes worker startup and local processing. The startup, tool and response-wait components exclude some host overhead. The limits are unchanged.

## Separate live review

No live authorization is included. There is no live CLI switch, attended caller or CI activation.

1. Preview with `python -B -S -m demo.model_eval.pilot` in the reviewed checkout. Check the source and plan digest, snapshot, fields, prices, [retention](https://developers.openai.com/api/docs/guides/your-data) and account terms again before requesting separate approval. Storage disabled does not guarantee zero retention. A change requires a fresh proposal.
2. A trusted attended caller still needs to be supplied and reviewed. Only after explicit one-batch authorization may it construct an `Approval` with the exact reviewed digest and UTC issue time and invoke `pilot.run_batch(approval, current=..., cancelled=..., confirm=...)` in the isolated Windows terminal. Its `confirm(plan, digest)` must ask the operator for a separate affirmative decision. Neither a digest, test string, environment value nor command-line argument constitutes permission. Approval expires after 900 seconds. Pricing expires after seven UTC date increments.
3. The host checks authority, worker readiness and synthetic storage before reading the dedicated credential once. Never print it. Missing or malformed input leaves no new marker. Exclusive journal creation still arbitrates concurrent starts. Each reservation is flushed before dispatch. Keep `current` and `cancelled` connected to immediate revocation and cancellation throughout, including at the final send check. Cancellation cannot retract an earlier send.
4. Reconcile attempted and unattempted questions, failures, reservations, observed dispatches, estimates and pending amounts against the actual bill. The one-time marker in the operator home contains only budget events. Preserve it even on interruption. Never delete it to rerun or automatically retry. An ambiguous dispatch may still be charged.

The provisional [model rates and context](https://developers.openai.com/api/docs/models/gpt-5.4-mini) were reviewed on 2026-12-28 UTC. Recheck them before any authorization. The full 400,000-token input bound at USD 0.75 per million plus 2,048 output tokens at USD 4.50 per million reserves USD 0.309216 before every dispatch. The calculation charges all replay at the uncached rate and includes reasoning in output. Limits are USD 0.31 per request, 0.40 per question and 0.60 for the entire batch including the protocol trial. At most six requests and five tools per question, 24 requests total. A funding limit can stop the run much earlier. The byte check includes tools, instructions and cumulative history. Bytes are not billed tokens. Unknown pricing, missing usage or an ambiguous send closes the batch. Estimates, injected usage, simulated units and verified bills are separate quantities.
