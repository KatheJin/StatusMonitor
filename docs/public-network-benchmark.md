# Public network evidence benchmark v1

The four-slot operator trial has concluded. See the [frozen pilot](ooni-network-pilot.md) and [four-receipt outcome](ooni-network-results.md). The benchmark commands below remain offline.

This offline benchmark asks whether Status Monitor can describe a third-party measurement faithfully and recommend a check that could distinguish explanations. It contains **20 real OONI Web Connectivity measurements in eight OONI report groups**. The existing Windows assessment, synthetic advice study, and 84-call diagnostic experiment remain independently reproducible.

## Reproduce the result

From the repository root with the existing Python dependencies:

```powershell
python -m demo.public_network.benchmark stats
python -m demo.public_network.benchmark summary
python -m demo.public_network.benchmark evaluate
python -m demo.public_network.benchmark preview
python -m demo.public_network.benchmark preview --case M07 --arm D
python -m pytest -q tests/test_public_network.py
```

The checked-in [measurements](../demo/public_network/data/measurements.json) and [protocol](../demo/public_network/data/protocol.json) suffice for these commands and CI. Each command checks the corpus fingerprint and regenerates the four request hashes. `evaluate` includes the per-case rule signatures, local procedures, raw Mock selections, item decisions and released suggestions. Preview outputs the exact prospective body, price assumptions and authorization state. There is no live execution command.

To reproduce ingestion, choose a **new**, access-controlled user directory outside Git. The acquisition command makes sequential anonymous HTTPS GETs only to the OONI archive API, refuses redirects, waits between requests and stops on rate limits or other errors. It refuses to overwrite a directory. Each response is bounded to 2 MB, the capture to 50 MB and the run to four pages plus at most twenty measurements. A failed capture remains in its own directory. A nonzero verification exit means the capture cannot be substituted for this release. Changes to API listing metadata may change a page digest even if the underlying records have stayed the same.

```powershell
$archive = Join-Path $env:LOCALAPPDATA 'StatusMonitor\public-corpus\ooni-wc-v1-reproduction'
python -m demo.public_network.acquire $archive
python -m demo.public_network.benchmark verify-archive $archive
```

## Sample selection and provenance

We fetched the first five entries from each fixed listing, in API order. The selectors were DE/non-anomalous and IR/anomalous on 2025-01-15, RU/anomalous and US/non-anomalous on 2025-01-16. The precise date bounds, query fields, page byte counts and hashes are in the corpus. The API anomaly flag stratifies the convenience sample. It never enters the diagnostic input. Report IDs were grouped before removal. Each record retains an archive digest, schema and test versions, UTC start and a corpus-local group. Separate groups do not prove independent households or outages. An individual measurement cannot be counted as multiple independent incidents by splitting its stages.

The frozen acquisition comprises 1,078,059 raw measurement bytes and 16,048 listing bytes (1,094,107 total). Initial API availability checks are outside this count. Observed starts range from 2025-01-15 23:57:13 to 2025-01-17 00:00:00 UTC, including one exact end-of-day boundary returned by the API. Fourteen measurements use test 0.4.3 and six use 0.4.2, all data format 0.2.0. Whole-test runtimes range from 0.278906 to 21.4377979 seconds. Each raw response and selection page is reproducible against its own SHA-256. The canonical adapted JSON has SHA-256 `6a3bc620c009aaffb15c20f1892bc3c87796887fad7cdba5b785e8ea4996e20d`.

The Git corpus excludes hostnames, URLs, IP addresses, network/provider identifiers, report IDs, certificate material, response bodies and headers. Apply the separate **CC BY-NC-SA 4.0** terms to the derived data. OONI asks API users to keep requests modest and recommends bulk archives for larger studies. The observed pilot throughput is not a guaranteed API quota. [Attribution and reuse terms](../demo/public_network/data/NOTICE.md) · [OONI data policy](https://ooni.org/about/data-policy/) · [API access](https://docs.ooni.org/data) · [Web Connectivity specification](https://github.com/ooni/spec/blob/master/nettests/ts-017-web-connectivity.md)

### Source selection

| Source investigated | Fit and acquisition decision |
| --- | --- |
| OONI | Probe and test-helper stages, attempts and HTTP responses fit the diagnostic evidence problem. Imported one small fixed slice. |
| RIPE Atlas | Valuable for probe-specific ICMP RTT, unanswered packets and path comparisons. An initial bounded historical query returned an empty array, and short broader time slices timed out. No Atlas corpus or packet-loss evaluation in v1. [Historical results API](https://atlas.ripe.net/docs/apis/rest-api-reference/measurements/measurements_results/) |
| RCAEval | Documented injected microservice faults could support a differently scoped RCA evaluation. An injected service-level fault would require a separate truth and telemetry contract. [Dataset and paper references](https://github.com/phamquiluan/RCAEval) |
| M-Lab NDT | Candidate for future performance models. Throughput of a bulk transfer has a different unit, workload and target from HTTP transaction latency. [NDT measurements](https://www.measurementlab.net/data/ndt/) |

## Field compatibility

| Source evidence | Retained semantics | Diagnostic use and limits |
| --- | --- | --- |
| DNS queries and helper DNS | Observer, family, success with address, explicit failure, attempt count. Set relation on same initial hostname and address family across vantages, with all addresses removed. | Local rules accept explicit probe DNS failures. Disjoint answers alone do not establish a DNS outage. Aggregate probe DNS inconsistency from OONI remains evaluation metadata. |
| Probe TCP, TLS and helper responses | Distinct observer, stage, successes/failures, allowlisted error class, multiplicity. | Apply existing network phase rules to probe-stage failures. Helper and other successful attempts bound broad outage claims. Matching an IP, socket or transaction across these aggregates is unsupported. |
| HTTP requests and helper result | Method if recorded, status if valid, transfer failure otherwise. Preserve redirections as attempts. A 403 is a response. | Status 0 or helper sentinel -1 yields no HTTP status. Helper method stays unknown. A timeout in a request spanning a failed handshake is not a second independent incident. |
| Timing | UTC start; duration of complete test in seconds. | No HEAD conversion, Windows latency baseline, ICMP RTT, packet-loss estimate or joined timing waterfall. The field `t` can be a relative event timestamp. |
| Source interpretation | OONI anomaly, confirmed, accessible, blocking and DNS consistency in a separate object. | Labels do not enter prompts, rules or retrieval. Every injected condition and independent root-cause label is null. |
| Host, VPN, proxy, gateway, clock alignment | Unavailable for this window and vantage. | Do not infer local computer state, equivalence to a Windows path, precise clock alignment or verified remote cause. |

The adapter maps only reviewed semantics to the evidence, hypothesis and advice portion of `network-assessment-v1`. The local run builder and its HEAD baseline are never invoked. A public projection declares its origin, method, observer, state and evidence limitations. The shared advice engine supplies the reviewed procedures, BM25 knowledge search, alias projection, structured preview and item validator. A new adapter should supply separately scoped measurements, a version gate, source-specific review of units and labels, and its own applicability tests before participating.

## Paired offline results

The probe recorded 26 successful DNS queries, 37 completed and 10 failed TCP attempts, 24 completed and 11 failed TLS handshakes, and 27 HTTP attempts. Seventeen GET attempts had a status (9 × 200, 4 × 301, 3 × 302, 1 × 403); ten had no response status. Six measurements have no probe TLS-handshake entry. Helper HTTP statuses were 19 × 200 and 1 × 403. A-record sets were equal in 10/20, disjoint in 9/20 and partially overlapping in 1/20. AAAA comparison was unavailable in 14/20. Dynamic DNS and CDN differences remain possible.

| Arm | Result on the same 20 measurements |
| --- | --- |
| A, deterministic | 13 with at least one supported probe-stage issue. Eight with TCP failures, six with TLS failures, five with transfer timeouts and one with an HTTP status issue. These counts overlap. Seven with no supported issue. |
| B, deterministic plus knowledge | The reviewed transport paragraph offered one additional type of check, phase trace comparison, in 12/20. Its execution requires matched client and comparison records. The archive alone cannot perform that check. |
| C, deterministic plus Mock | 13 validated, seven abstentions, 20 published items, zero rejected. |
| D, deterministic plus Mock and retrieval | 13 validated, seven abstentions, 20 published items, zero rejected. No procedure outside the B library. The mock can repeat the phase comparison for different findings in one measurement. |

A regression compares all 20 case signatures with a developer reading of the raw stage fields. This checks transcription and observer attribution. No case has independently confirmed network root cause. There were zero external model requests and zero model cost. Real model quality, latency, tokens, usefulness of ordering and root-cause accuracy remain unmeasured.

**Examples from the capture**

- M01 had a failed TCP attempt alongside completed connections and a GET 200. An individual connection attempt failed. A measurement-wide or device-wide outage is unsupported.
- M07 had an OONI DNS interference inference, a recorded address answer, a refused TCP connection, no TLS attempt, no HTTP status, and helper HTTP 200. A useful next check compares connection outcomes from a matching vantage. Resolver failure is unproven.
- M11 recorded both successful and failed TCP attempts, two failed TLS attempts and a transfer timeout. The helper responded. Aggregate attempts do not identify the same socket, and several stage observations may describe one failure chain.
- M16 returned probe GET 403 and helper status 200, although the source anomaly flag was false. Both local arms propose the same responder check. Applicability depends on access to matching origin/intermediary records.

## Original four-slot preregistration

The following is the pre-call design and estimated budget. All four positions have since settled. Retain the frozen inputs and use the linked results for observed usage and item decisions.

The candidate pair M07/G02 and M11/G03 uses different targets, dates and report IDs, outside the synthetic cases. Selected after inspecting archive coverage, these are engineering cases with no claim of blinded holdout or population independence. The A/B comparisons require no model. C/D share the same observations, allowlisted model and item-validation rules. D additionally includes approved knowledge cards and their applicable checks, changing the available choices. Compare raw decisions, rejected items and released advice separately. Before seeing model output, use the criteria frozen in the protocol: source/observer accuracy, preservation of contrary evidence, prerequisites for checks, conditional order beyond B, and resource use. A new procedure is impossible outside the whitelist. An ordering that simply repeats local policy has no demonstrated gain.

Four distinct bodies, model `gpt-5.4-mini-2026-03-17`, low reasoning effort, 1,024 output tokens, 25 seconds, zero automatic retries. Each preview contains only aggregate stage facts, aliases, method, vantage, address-set relations, uncertainty, structured response contract and applicable procedures/cards. It omits source labels, raw measurements, target identity and exact timestamps. With standard input/output prices of USD 0.75/4.50 per million tokens, the conservative planning estimate (serialized UTF-8 bytes plus 512 input framing tokens, maximum output) totals **USD 0.03762375**. This is a planning estimate of cost, with no observed billing. [Model and standard prices](https://developers.openai.com/api/docs/models/gpt-5.4-mini)

Review all four body hashes and the data license, then authorize at most four requests and a cumulative USD 0.04 in a separate step. A subsequent sender must bind the exact destination, snapshot, budget, slot and digest in a new private ledger, reserve cost before dispatch, preserve receipts and stop on a hash mismatch, exhausted budget, ambiguous receipt or timeout. The preview has no key access, send path or authority to reuse either prior study ledger.
