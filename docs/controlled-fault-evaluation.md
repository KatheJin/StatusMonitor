# Controlled fault study

This experiment measures whether observations distinguish competing explanations of the same symptom. The primary example is a gap between committed HTTP checks. A paused checking loop and a completed probe waiting to commit can produce nearly identical gaps. The worker runbook asks for evidence on both sides of that boundary. A missing result alone leaves the mechanism unknown. [Worker comparison](../knowledge/K-RUNTIME.v1.json)

## Run locally

Use a local Docker engine, Compose v2, Git, Python 3.12 and the repository's Python dependencies. The build uses the pinned application requirements. Pull the database image before running on a fresh machine. Set the output to a **new directory outside Git**, on a private local disk. The controller refuses an existing output directory. Each execution creates its own image, PostgreSQL 16 database, volume and three internal networks. No host ports are published.

```powershell
docker pull postgres:16
$study = Join-Path $env:LOCALAPPDATA ("StatusMonitor/fault-evaluation/run-" + (Get-Date -Format yyyyMMdd-HHmmss))
python -m demo.faultlab.run --output $study --profile full --guard-production
if ($LASTEXITCODE -eq 0) {
    python -m demo.faultlab.evaluate $study --output (Join-Path $study "offline-grading.json")
}
```

The optional production guard only reads the existing loopback database-health endpoint. Any unsuccessful read, two-second timeout, or duration above the greater of 750 ms and eight times the initial median aborts the study. Omit the flag on a machine without that deployment. It detects a gross health regression and cannot rule out small performance changes. The full profile holds each of the two worker faults for 132 seconds. Smoke CI uses eight-second interventions for those cases. Both profiles use real elapsed time. The observer's **one-second laboratory cadence** makes phases visible in short experiments. The production Worker keeps its 60-second schedule.

## Experimental boundaries

| Component | Measurement and vantage | Authority |
| --- | --- | --- |
| Target | The existing HTTP fixture handler, application completion time and the target container's cgroup-v2 CPU usage | Has no database connection or published port |
| Observer | Calls the existing Worker cycle and Checker against the isolated target. Records cycle start, HTTP completion and successful commit separately | Can write only to the lab database reachable on its store network |
| Witness | Continuously probes the same target through a second bridge. Independently commits a heartbeat and reads database-visible result IDs | Reads the lab result stream and writes a lab heartbeat |
| Controller | Changes a closed set of lab modes, verifies project ownership and records UTC intervention times | Operator-side Docker client only. No application receives its socket or credentials |
| Shared physical host | Recorded topology. No machine-wide load is injected or host utilization inferred | A shared clock, kernel, storage and Docker VM limit physical independence |

Three separate internal bridges carry observer-to-target, witness-to-target and database traffic. The controller picks unused Docker subnets. Scenario E disconnects only the test target's observer-facing endpoint, then restores its original IP. Each application container has a 0.5-core quota, 176 MiB, 64 PIDs, read-only root and a 12 MiB temporary filesystem. The database has a 0.5-core quota and 224 MiB. CPU stimuli compete within the relevant container quota. Each stimulus expires, the controller has a 14-minute deadline and lab processes have a 15-minute watchdog. Application counters and cgroup accounting use different units. A reading of 0.5 cores can saturate this quota while the machine has spare capacity.

The controller removes only the newly allocated project's containers, networks, volume and tagged image at exit. If the machine stops abruptly, read the random project name from the private frozen protocol. Inspect containers, volume and networks with the exact `com.docker.compose.project` label, and verify the saved image identity before removing those resources. Preserve the output directory. Build cache and shared base images follow the existing Docker lifecycle policy.

## Interventions and evidence

| Case | Intended intervention | Required differentiating observation |
| --- | --- | --- |
| A | Pause new Worker cycles | Independent writer and observer telemetry stay live, cycles disappear between observed cycles and no unfinished probe accounts for the pause |
| B | Hold a completed check before commit | The same cycle completes HTTP, stays invisible across independent database reads and becomes visible after release |
| C / D | Add response delay / return 503 | Timed HTTP 200 above 500 ms / an observed HTTP 503 |
| E | Cut only the observer path | A failed observer attempt and a successful witness attempt within two seconds, to the same target |
| F / G | Compete for target / observer CPU | At least two elevated cgroup samples at the named component. HTTP impact is assessed separately |
| H | Repeat target load as a healthy control | Elevated CPU **and** observed fast HTTP 200s during the intervention |
| I | Slow replies with competing CPU loads | Slow HTTP 200s and elevated CPU at both named components. Their independent contributions remain unknown |
| J | Withhold observer and writer channels during a pause | The blinded diagnosis must abstain. The operator retains the unmasked recovery record |
| T | Delay response headers beyond the five-second Checker timeout | Observer timeout and subsequent healthy committed check |

The engine keeps observation time, source, component, metric, unit (defined by the schema), per-case evidence ID and acquisition availability. Relative times are seconds from the comparison interval; CPU values are cores over an explicit interval, HTTP and commit latencies are milliseconds, status is an HTTP code and visibility is an ordinal. Cycle and check identities are re-numbered per case with their joins preserved. Missing samples do not count as successful checks. Recovery is the first healthy, fast check from a post-release cycle that actually commits. It does not measure when every resource returned to its baseline.

The production correlation engine groups Windows host signals around HTTP events. Its host knowledge queries consume symptom names. Historical packets cannot establish ownership of a remote target from such measurements. Runtime reports explain this vantage limit. The experimental schema binds source, component and scope before a claim can enter evaluation. The target, observer and two measured paths have distinct identities. Knowledge is a source of proposed checks. It cannot supply an absent observation or identify a failed WAN link.

## Measured local acceptance

One frozen full run on Windows Docker Desktop on 2026-12-05 produced the following isolated observations. The rate guard made 70 successful reads (maximum 31 ms). The private freeze manifest digest was `6d323b6b06d206e848774a5befca583b290af3778ba73c2e88746faaaf33fa7a`. All 11 cases had an independently recorded post-release healthy commit. For J the recovery measurement was available only to the operator. No private traces are distributed with the repository.

| Case | Observation during intervention | Seconds from release to healthy commit |
| --- | --- | ---: |
| A | 0 cycles in the observation interior, 131 independent writes, 132.90 s between commits | 0.862 |
| B | Corresponding HTTP completion and later commit, 131.984 s waiting to commit, 132.97 s between commits | 0.641 |
| C | 7 slow 200s, median 737.82 ms (baseline 31.12 ms) | 1.455 |
| D | 7 responses with HTTP 503 | 0.935 |
| E | 1 observer timeout while the independent path returned seven 200s | 0.367 |
| F | Target CPU averaged 0.501 cores; 7 successful observations, median 76.33 ms | 0.496 |
| G | Observer CPU averaged 0.501 cores; 7 successful observations, median 103.86 ms | 0.920 |
| H | Target CPU averaged 0.498 cores; 7 successful observations, median 66.36 ms | 0.946 |
| I | Both containers averaged about 0.5 cores; 7 slow 200s, median 832.06 ms | 2.731 |
| J | Eight 200s at the witness. Without observer/writer evidence the mechanism remained unknown | 1.669 |
| T | Two observer timeouts. No HTTP status was received for those attempts | 1.621 |

An exploratory run exposed a classification mistake: severing a bridge can result in a timeout as well as an immediate connection error. The frozen rule checks the **paired path observations**, including timeouts. In the timeout-only control, the second path also lacked a successful response. All intervention counts above exclude the predefined transition edges. In B the decisive HTTP completion occurred near the beginning and was joined by its cycle ID across the full observation interval. These trials do not establish the cause of any historical production gap.

## Freeze and replay

The controller freezes the plan, thresholds, profile and source digests before injection. It records the image identities at setup. `ground-truth.ndjson` contains the UTC operator actions, including application and release, and the time of the first recovered commit. `observations.json` contains the real measurements. The controller writes one blinded JSON file per random case, measurements and missing channels only. `results.json` is for retrospective review. `manifest.json` contains SHA-256 digests. Preserve the exact manifest separately for comparisons across runs. Hashes detect changes relative to a trusted manifest; local access controls protect the original.

Use `demo.faultlab.evaluate` against the same frozen code and runbook revision. The evaluator checks all file digests, input scope, case membership and recovery. Missing expected effects produce a nonzero result and remain available for inspection. It matches observations to intervention labels only after evaluating each blinded case. The operator directory is never passed to a model or a retrieval query.

| Evaluation arm | Visible comparison inputs |
| --- | --- |
| Deterministic | Scoped observations and frozen measurement rules |
| Vanilla LLM | Same observed evidence |
| LLM + RAG | Same evidence plus reviewed symptom-matched runbook cards |
| Constrained LLM | Same evidence plus evidence-supported permissible claim relations |
| Constrained LLM + RAG | Same evidence, allowed relations and applicable cards |

The offline transport double returns the rule answer for each simulated arm. Its role is to exercise pairing, evidence validation, use of citations and fallback. Unit cases separately inject fabricated references, wrong scope, certainty, checks and missing counterevidence. The evaluator keeps raw output, local validation result and the presented report separately. Valid evidence facts can be abstained on; the coverage denominator still includes them. API latency and tokens are unknown for offline runs and external charges are zero.

### Task 015 evaluation protocol

1. Collect **new independent episodes** with healthy controls, A/B and F/G matched in duration, order counterbalanced and reviewers blinded. Keep tuning, calibration and final episodes physically separate in the split. The present fixed-order study is a feasibility set.
2. Freeze the evidence digest per case, review rubric, model, prompt, retrieval corpus, output ceiling, maximum calls and total approved cost before opening any real arm. Shuffle case/arm order. Keep a durable, private receipt for each unique pair. An uncertain receipt consumes its dispatch budget.
3. Give every arm the same observation interval and IDs. Separate intervention labels, diagnostic model inputs, and reviewer packets. Generate the deterministic arm locally. Obtain separate operator authorization before any paid calls in a future experiment. A reviewed evidence-size bound must be established first; a long raw trace is unsuitable for direct transmission.
4. Grade the original response, semantic decision and final presented report independently. For unconstrained prose, two blinded readers annotate atomic claims, cited observations, direction, scope, uncertainty and proposed tests; adjudicate disagreements before uncovering the arm. A correct unstructured claim can earn raw-stage credit even if the product cannot safely publish it. Report both raw and final scores.
5. `demo.faultlab.review.blind_review` produces randomized reader packets and a separate private assignment key. `paired_summary` requires all five arms per case and matching evidence. Each adjudicated row supplies `case`, `arm`, `evidence`, the three stage outputs, corresponding integer judgement counts, `fallback`, `valid_output`, `appropriate_abstention` (nullable), `cost_usd` and `api_latency_ms` (nullable). Use `python -m demo.faultlab.review private-adjudication.json` for the aggregate. Score proposed checks for executability and the ability to distinguish competing mechanisms. Report rates with denominators, fallback, valid outputs and unknown receipts. A false causal statement remains an error even if the final fallback was safe.
6. For ML comparison run a separate, sufficiently long **60-second** study, warm up 15-minute windows and use the existing feature contract. Fit preprocessing and model on healthy training windows, calibrate on disjoint validation events, embargo overlapping windows and compare fixed, MAD and Isolation Forest on held-out episodes at the same false-alert budget. The short traces here do not qualify as production training data.

## Dashboard and approval lifecycle

The private journal reader is independent of the rolling snapshot. A saved ticket remains selected through automatic refresh, language changes and an unavailable current generation. Draft approvals remain bound to their original generation. A changed preview or expired receipt asks for a new preview. Local and saved reports show the proposed check with its citation and keep supporting runbook detail collapsed. Downloads retain the stored report. Newly generated timelines identify left-, right- and both-boundary gaps; the displayed duration only covers the selected window. Historical views remain in their original form.

**Future design requiring separate authorization.** Pin the minimal immutable evidence projection, exact wire bytes, time interval, generation digest, corpus digests, model, budget and expiry in private storage at preview time. Display the pin's creation time, age and exact digest at approval. Recheck current target authorization, corpus revocation and operator cancellation before dispatch. Bind a single atomic claim to the same digest and keep uncertain receipts terminal. Separate expiry and eviction of an unused pin from retention of a dispatched receipt. Exercise revocation, stale snapshots, races, restart, full storage and permission-denied cases before enabling this change. A pin introduces longer private-data retention and could allow dispatch after a source changes. The current generation and approval checks remain in force.
