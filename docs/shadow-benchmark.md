# Fixed-v1 shadow workload rehearsal

These measurements use generated minute-cadence histories in an isolated PostgreSQL 16.15 database on Docker Desktop (Engine 29.9.2, Compose 5.6.1, 16 logical CPUs and about 6.7 GiB assigned to the Linux VM). The container runs the real fixed-v1 consumer, restricted role, security-barrier input view, row policies and durable prediction transaction. The worker limit is 0.5 CPU, 192 MiB and 64 PIDs. Measurements use warm buffers on one machine. The fixture histories model event times; no multi-day collection or model-quality study is implied.

Each workload resumes a mature stream with exactly 256 pending anchors, 16 per batch and the worker's 100 ms full-batch pause. The fixture owner seeds the earlier cursor position. Each run drains 256 to zero and reconciles the predictions. The four-monitor case adds three unauthorized co-resident histories to measure contention and filtering. Only one monitor is scored. Run `python -m scripts.verify_shadow_readiness --full` to reproduce. CI uses a shorter one-day workload.

## Reading the measurements

Read time includes both SQL lookups and the read-only transaction. Feature time covers `extract_at()`; score time covers the fixed scorer; write time covers the prediction and cursor transaction. HTTP measurements time 40 local API manual checks through the shared real checker while AI is stopped and up to 40 while replay is active. A separate 60-second Monitoring Worker also checks the local API. The HTTP evidence measures this shared check path and has no external network dependency. The off pass precedes the on pass, so cache state and desktop scheduling can affect the difference. Small-sample p99 values have limited precision.

Database CPU and WAL cover the mixed replay and concurrent HTTP workload. Database cgroup memory is sampled at the endpoints, worker RSS is the process high-water mark. Relation growth comes from PostgreSQL page allocation and includes free space. JSONB bytes are the sum of stored column sizes and are already included in table bytes. The last scenario reuses the same range with fixture-only deletion of the preceding predictions, so index page reuse is expected.

## Measured distributions

Milliseconds, shown as p50 / p95 / p99. Each phase has 256 observations per row.

| History | Read window | Extract features | Score | Write |
| --- | --- | --- | --- | --- |
| 1 × 1d | 2.85 / 3.60 / 5.04 | 0.085 / 0.126 / 0.156 | 0.0103 / 0.0148 / 0.0289 | 6.06 / 9.06 / 12.96 |
| 1 × 7d | 6.66 / 9.11 / 11.39 | 0.092 / 0.146 / 0.206 | 0.0108 / 0.0167 / 0.0296 | 6.55 / 9.62 / 13.04 |
| 1 × 30d | 16.34 / 25.03 / 31.38 | 0.093 / 0.133 / 0.190 | 0.0108 / 0.0158 / 0.0358 | 6.58 / 9.09 / 11.74 |
| 4 × 30d | 46.13 / 64.80 / 70.94 | 0.089 / 0.128 / 0.164 | 0.0106 / 0.0145 / 0.0352 | 6.28 / 9.75 / 10.66 |

| History | Synthetic minute anchors | 256 → 0 (s) | Anchors/s | AI CPU (s) | AI peak RSS (MiB) | DB CPU (s) | DB memory start/end (MiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 × 1d | 1440 | 4.135 | 61.91 | 0.722 | 45.7 | 1.701 | 33.2 / 31 |
| 1 × 7d | 10080 | 5.304 | 48.26 | 0.856 | 45.9 | 2.855 | 36.8 / 36.6 |
| 1 × 30d | 43200 | 8.398 | 30.48 | 0.837 | 45.8 | 6.647 | 64.4 / 64.9 |
| 4 × 30d | 172800 | 16.532 | 15.49 | 0.858 | 45.8 | 16.369 | 128.4 / 128.3 |

| History | HTTP off p50/p95/p99 (ms) | HTTP replay p50/p95/p99 (ms) | Samples off/on | Table delta (KiB) | Index delta (KiB) | JSONB bytes/row | Mixed WAL (KiB) |
| --- | --- | --- | --- | --- | --- | --- | --- |
| 1 × 1d | 52.11 / 71.85 / 76.38 | 50.22 / 59.82 / 65.06 | 40/40 | 280 | 32 | 781.0 | 371.7 |
| 1 × 7d | 55.39 / 76.07 / 113.42 | 54.76 / 63.61 / 65.25 | 40/40 | 256 | 24 | 817.2 | 380.0 |
| 1 × 30d | 54.48 / 61.70 / 146.83 | 54.92 / 100.73 / 106.04 | 40/40 | 256 | 32 | 839.0 | 453.6 |
| 4 × 30d | 50.01 / 78.34 / 88.66 | 51.83 / 61.38 / 70.91 | 40/40 | 256 | 8 | 839.0 | 392.7 |

## Query plans and operating limits

| History | Find anchor (ms / shared hits) | Fetch window (ms / shared hits) |
| --- | --- | --- |
| 1 × 1d | 0.568 / 21 | 0.571 / 29 |
| 1 × 7d | 0.572 / 22 | 4.059 / 142 |
| 1 × 30d | 0.606 / 14 | 9.614 / 568 |
| 4 × 30d | 28.745 / 1706 | 15.876 / 569 |

EXPLAIN ANALYZE with BUFFERS used the restricted login. The queries used the primary key, small authorization scans, sorting and subquery scans. The measured plans needed zero shared disk reads. In the original four-monitor self-join, the window lookup registered 2,266 shared hits, and full read p95 was 108.88 ms. Reusing the already read microsecond timestamp and exposing the singleton authorization as scalar conditions reduced the window lookup to 569 shared hits. The anchor lookup can still scan unrelated later IDs. The existing core indexes were sufficient for the authorized one-check-per-minute input at the measured scale. There is no new core index.

At one prediction per minute, the single-monitor 30-day table and index growth observed per 256 anchors would correspond to about 47.5 MiB per 30 days. This is an allocation estimate; evidence width, retained payloads, retry updates, dead tuples, model versions and backups change actual requirements. PostgreSQL CPU is significant during maximum-rate catch-up. The 30-day single-monitor HTTP p95 rose from 61.70 to 100.73 ms in this run, while some other passes were faster during replay. Use a bounded or forward-only start and an agreed core latency budget. Measure again before adding other authorized targets, widening a replay range or increasing the batch.

The workload did not drain 30 full days of predictions, exercise cold disk or evaluate anomaly quality. It also did not establish a production latency SLO. Recovery testing separately observed the existing API return one 500 after a physical database restart, followed by 200; the monitoring scheduler can lose one cycle while its connection pool discards a stale connection. The AI worker reconnected with pending work intact.
