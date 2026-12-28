"""A1 entry point. Run from the checkout with python -B -S -m demo.offline.direct."""
from dataclasses import asdict, replace
import json

from reporting.evidence_query import Query, facts, query, verify
from .history import Host, Memory, example, scope, series


def run():
    item = example()
    checked = [asdict(f) for f in facts(item) if f.role in ("gateway", "both") and verify(item, f)]
    return {"evidence": asdict(item), "facts": checked}


def minute():
    source = series(60)
    rows = tuple(replace(r, status="missing", rtt_ms=None, observed_ms=None)
                 if r.role == "gateway" and r.slot == 11 else
                 replace(r, status="unavailable", rtt_ms=None)
                 if r.role == "gateway" and r.slot == 13 else r for r in source.rows)
    reader = Memory((replace(source, rows=rows),))
    auth = Host(scope(end=60)).bind()
    summary = query(auth, reader, Query("summary", "s1"))
    events = query(auth, reader, Query("events", "s1", roles=("gateway",)))
    return {"summary": asdict(summary), "gateway_events": asdict(events)}


if __name__ == "__main__":
    print(json.dumps({"eight_seconds": run(), "minute": minute()}, sort_keys=True, indent=2))
