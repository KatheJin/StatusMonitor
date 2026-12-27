# Offline evidence contract · icmp-window/1

A host binds one selected session to an immutable `Grant` and supplies current authority and time separately. The public entry is `query(authority, reader, request)` in [evidence_query.py](../reporting/evidence_query.py). It returns `Evidence` or a closed `Error`. No installation, model, client or history database is needed. From the repository root run `python -B -S -m demo.offline.direct`.

```python
from demo.offline.history import Host, Memory, scope, series
from reporting.evidence_query import Query, facts, query, verify

authority = Host(scope()).bind()
item = query(authority, Memory((series(),)), Query("summary", "s1"))
print([(f.predicate, f.value, f.denominator) for f in facts(item)
       if f.role == "gateway" and f.unit == "ratio" and verify(item, f)])
# [('coverage', 8, 8), ('no_reply', 1, 8), ('matched_reply', 4, 4)]
```

| Boundary | Contract |
| --- | --- |
| Request | `sessions` lists only the authorized selection. `summary` and `events` require its alias. Optional start, end, role subset, grain in seconds and page cap from 1 to 32. Default to the entire grant. No total, hidden session cursor, comparison or implicit most-recent slice. |
| Host only | Rotate the grant generation on every issue, including regrant. Bind the internal session key, alias, permitted roles and fields, window, finest grain, snapshot and cutoff, expiry, purpose and revocation. Recheck live authority before reading and before delivery. Report-only authority is insufficient. |
| Time and source | UTC `[start,end)` in seconds relative to `2026-01-01T00:00:00Z`. Results expose the selected window, timezone, alias, grain, roles, snapshot, synthetic source and version. Events separate planned slot seconds from observation milliseconds. Observer aliases and clock uncertainty in ms may be unknown. No joining by label. |
| Coverage | Planned = valid + unavailable + missing. Valid = reply + timeout + unreachable. Report inactive seconds separately. Coverage = valid / planned. No reply = (timeout + unreachable) / valid. Omit undefined ratios. Reply-only maximum and median absolute change between adjacent replies are in ms. |
| Same slots | The example has a one-second gateway and two two-second references. Count gateway replies at the longest consecutive run of joint reference non-replies. Suppress a matched ratio with unknown gateway samples. A six-second span can represent eight nominal seconds. Neither proves outage duration or application loss. Minute-only totals cannot establish pairs. |
| Minimization | Recompute inside the window. Lock minute grants to whole aligned minutes and disallow event access. Withhold arbitrary slices of an indivisible counts-only selection. Include limitations and an explicit truncation flag. Unknown aliases and unavailable grants share one error. Other errors distinguish invalid requests, no data, unavailable grain, incomparable sources, timeout, busy, too large and internal failure. |
| References | Bind a digest to the grant generation, authorized selection, snapshot and returned content. A digest cannot fetch anything. Requery with fresh authority, then compare predicate, reference, alias, time, role, operands and unit. Private IDs, addresses, raw input, credentials and exceptions stay out of responses. |
| Consumers | The transport-free projection may remove fields. An optional decision adapter owns call IDs, proposals, budgets, trace and conversation. A future read-only adapter must obtain its own host grant and call the same public interface directly. Require a recognized major version before interpretation. New meanings need a new version. |

See the [offline verification guide](task-026a.md) for scope, failure tests and interpretation.
