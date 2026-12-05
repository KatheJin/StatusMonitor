"""Local-only paired review of raw output, semantic decision and published report.

Two independent readers grade shuffled texts without seeing the arm or operator ledger.
Disagreements are resolved before scoring. A missing judgement is never counted as success.
"""
import argparse
from collections import defaultdict
from pathlib import Path
from hashlib import sha256
import json
import math
import random

from demo.faultlab.evaluate import ARMS

VERSION = "fault-blind-review-v1"
STAGES = ("raw", "semantic", "published")
COUNTS = ("observation_errors", "observations", "unsupported_causes", "causal_claims",
          "counterevidence_retained", "counterevidence_available", "misattributions", "attributions",
          "executable_checks", "discriminating_checks", "suggested_checks")
RATES = {
    "fact_error_rate": ("observation_errors","observations"),
    "unsupported_cause_rate": ("unsupported_causes","causal_claims"),
    "counterevidence_retention": ("counterevidence_retained","counterevidence_available"),
    "scope_error_rate": ("misattributions","attributions"),
    "actionable_check_rate": ("executable_checks","suggested_checks"),
    "discriminating_check_rate": ("discriminating_checks","suggested_checks"),
}


def blind_review(records, seed):
    """No arm, labels, reference answer, receipt or fallback flag appears in a reader packet."""
    rows = []
    for rec in records:
        for stage in STAGES:
            rows.append((rec["case"],rec["arm"],stage,rec[stage],rec["evidence"]))
    rng = random.Random(seed)
    rng.shuffle(rows)
    packets, key = [], {}
    for i,(case,arm,stage,text,evidence) in enumerate(rows):
        alias = f"R{i+1:05}"
        key[alias] = case,arm,stage
        packets.append(dict(id=alias, output=text, observations=evidence))
    return packets, key


def grounded_counts(row):
    """Denominators are counts of reviewed claims or opportunities, including zero opportunities."""
    if set(row)!=set(COUNTS) or any(type(v) is not int or not 0<=v<=10000 for v in row.values()):
        raise ValueError("Incomplete adjudication")
    if any(row[n]>row[d] for n,d in RATES.values()) or row["discriminating_checks"]>row["executable_checks"]:
        raise ValueError("Invalid review denominator")
    return row


def paired_summary(records):
    """Each input is an offline adjudicated record. Unknown cost or latency remains unknown."""
    cases=defaultdict(set)
    groups=defaultdict(list)
    identities={}
    for r in records:
        case,arm=r["case"],r["arm"]
        if not isinstance(case,str) or arm not in ARMS or arm in cases[case]:
            raise ValueError("Invalid or repeated study pair")
        digest=sha256(json.dumps(r["evidence"],sort_keys=True,allow_nan=False).encode()).hexdigest()
        if identities.setdefault(case,digest)!=digest:
            raise ValueError("Unpaired input evidence")
        cases[case].add(arm)
        if set(r["judgements"])!=set(STAGES) or type(r["fallback"]) is not bool or type(r["valid_output"]) is not bool:
            raise ValueError("Incomplete outcome")
        if r["appropriate_abstention"] is not None and type(r["appropriate_abstention"]) is not bool:
            raise ValueError("Invalid abstention grade")
        for k in ("cost_usd","api_latency_ms"):
            v=r[k]
            if v is not None and (type(v) not in (float,int) or not math.isfinite(v) or v<0):
                raise ValueError("Invalid receipt")
        for stage in STAGES:
            grounded_counts(r["judgements"][stage])
        groups[arm].append(r)
    if not cases or any(arms!=set(ARMS) for arms in cases.values()):
        raise ValueError("Missing arm for paired case")
    result={}
    for arm, rows in groups.items():
        outcomes={}
        for stage in STAGES:
            total={k:sum(r["judgements"][stage][k] for r in rows) for k in COUNTS}
            outcomes[stage]={name:dict(numerator=total[n],denominator=total[d],
                rate=total[n]/total[d] if total[d] else None) for name,(n,d) in RATES.items()}
        costs=[r["cost_usd"] for r in rows if r["cost_usd"] is not None]
        latency=sorted(r["api_latency_ms"] for r in rows if r["api_latency_ms"] is not None)
        abstentions=[r["appropriate_abstention"] for r in rows if r["appropriate_abstention"] is not None]
        result[arm]=dict(cases=len(rows), stages=outcomes,
            fallback_count=sum(r["fallback"] for r in rows), valid_output_count=sum(r["valid_output"] for r in rows),
            assessed_abstentions=len(abstentions), justified_abstentions=sum(abstentions),
            known_cost_subtotal_usd=sum(costs) if costs else None, unknown_cost_cases=len(rows)-len(costs),
            measured_latency_cases=len(latency),
            api_p50_ms=latency[math.ceil(.5*len(latency))-1] if latency else None,
            api_p95_ms=latency[math.ceil(.95*len(latency))-1] if latency else None)
    return dict(version=VERSION, paired_cases=len(cases), arms=result)

if __name__=="__main__":
    cli=argparse.ArgumentParser(description=__doc__)
    cli.add_argument("records",type=Path,help="Private, adjudicated JSON array")
    args=cli.parse_args()
    if args.records.stat().st_size>16_000_000:
        cli.error("Review input exceeds the size limit")
    print(json.dumps(paired_summary(json.loads(args.records.read_bytes())),indent=2,allow_nan=False))
