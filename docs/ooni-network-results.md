# What did the four OONI model calls add?

Two post-selected OONI Web Connectivity measurements from distinct report groups were reviewed with the same pinned OpenAI model. C received field evidence and basic checks. D additionally received reviewed knowledge and the applicable checks it introduced. A retained the deterministic findings. B offered the local checks and knowledge with a fixed order. The developer compared the stored original selections, saved item dispositions and released checks against those controls. All four provider receipts were complete. This review used the original decisions without rerunning the evaluator or sending requests. The measurement-derived material follows the OONI attribution and separate CC BY-NC-SA 4.0 terms. [Data notice](../demo/public_network/data/NOTICE.md) · [Frozen protocol and controls](ooni-network-pilot.md)

| Position | Input / output tokens | Elapsed | Estimated USD | Released / proposed | Published result |
| --- | ---: | ---: | ---: | ---: | --- |
| M07/C | 945 / 345 | 4,578 ms | 0.00226125 | 0 / 1 | Deterministic fallback |
| M07/D | 1,117 / 884 | 3,656 ms | 0.00481575 | 1 / 2 | Partial |
| M11/C | 1,346 / 537 | 4,141 ms | 0.00342600 | 2 / 3 | Partial |
| M11/D | 1,645 / 578 | 4,422 ms | 0.00383475 | 1 / 3 | Partial |

All four outputs passed JSON Schema. Four of nine proposed checks passed item validation. Total estimated cost was USD 0.01433775, with no outstanding reservation.

## What the user would receive

**M07.** The probe recorded a TCP refusal and no HTTP status. The helper connected and returned HTTP 200. Whether the HTTP attempt and the refused TCP attempt referred to the same connection is unknown. A identifies the failed stage. B suggests comparing connections from the same path and, with the transport runbook, inspecting phase records. C selected that connection comparison but cited the probe's HTTP-stage failure and the helper's HTTP success as additional TCP-role evidence. D released the connection comparison with the phase check as a conditional follow-up. Its second item repeated the phase check as a primary recommendation and again attached the additional HTTP evidence. The recorded rejection in both positions was an evidence-role mismatch. All cited observations existed. Treating the stages as independent confirmation would require an association the data cannot establish.

**M11.** The probe had both successful and failed connection attempts, failed handshakes and a transfer timeout. These observations can belong to different attempts. A records the stage outcomes. B offers connection, handshake and timeout comparisons in a stable order with the applicable local guidance. C released the connection and handshake checks. Its rejected deadline comparison used the two distinct expected outcomes in reverse order. The stored rejection was `non_discriminating`; inspection establishes an ordered-field mismatch. The record does not show that the proposed outcomes were indistinguishable. D released the connection check. Its two other basic checks attached real transport runbook paragraphs about phases and timeouts. Both violated the frozen per-check citation relation. A related paragraph can be relevant to a human reader without licensing that particular field in the protocol.

## Interpretation

The five rejections comprised two stage/evidence-role mismatches, two check/citation mismatches and one branch-order mismatch. None establishes an invented measurement or a verified wrong root cause. The conditional follow-up in M07/D makes the order explicit. Its checks were already available under B. All published steps came from the local library. The study produced no demonstrated decision advantage over the fixed local ordering. There is no ground-truth cause, operator execution, resolution outcome or independent utility rating for either measurement. Two engineering cases cannot estimate population accuracy, and changing retrieval also changed the available choices.

The product experiment that followed uses a separate contract. Its test results do not revise these four receipts or the frozen scores. [Product design and usage](network-product-ai.md)
