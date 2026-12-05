"""Final aggregate analysis of a completed primary ledger. Offline; reads receipts and frozen grades."""

import argparse
from collections import Counter
from contextlib import closing
from decimal import Decimal
import json
from math import ceil
from pathlib import Path

from demo.ablation import prepare
from demo.ablation.readers import describe
from demo.ablation.requests import ARMS, MODEL, digest, wire
from demo.ablation_primary import journal, plan as allocation
from demo.ablation_v2 import protocol, study

COMPARISONS = (
    ("vanilla", "rag"),
    ("constrained", "constrained_rag"),
    ("vanilla", "constrained"),
    ("rag", "constrained_rag"),
    ("vanilla", "constrained_rag"),
)
ERRORS = (
    "evidence_role_conflict",
    "insufficient_reference",
    "wrong_attribution",
    "wrong_evidence_source",
    "contradicted_observed_pattern",
    "unsupported_causality",
    "missing_counterevidence",
    "knowledge_reference",
    "knowledge_applicability",
    "vocabulary",
    "event_mismatch",
)


def audit_receipt(receipt):
    counts = [
        receipt[k] for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")
    ]
    if any(type(n) is not int for n in counts):
        raise ValueError("Missing receipt usage")
    incoming, cached, outgoing, reasoning = counts
    if not (0 <= cached <= incoming <= prepare.CONTEXT and 0 <= reasoning <= outgoing <= protocol.OUTPUT):
        raise ValueError("Invalid token counts")
    if (
        receipt["model"] != MODEL
        or receipt["http_status"] != 200
        or receipt["service_tier"] != "default"
        or receipt["error_code"]
        or receipt.get("rejection")
        or not receipt["usage_consistent"]
        or receipt["server_status"] not in ("completed", "incomplete")
        or (
            receipt["server_status"] == "incomplete"
            and (not receipt["incomplete_reason"] or receipt["complete"])
        )
    ):
        raise ValueError("Unexpected provider receipt")
    cost = (
        (incoming - cached) * prepare.RATE_IN + cached * Decimal("0.075") + outgoing * prepare.RATE_OUT
    ) / prepare.MILLION
    if cost != Decimal(receipt["cost_usd"]):
        raise ValueError("Token-based estimate differs from settlement")
    return cost


def indicators(item, context):
    v = item["evaluation"]
    typed = v["schema_valid"] is True
    answer = json.loads(v["raw"]) if typed else None
    flags = dict(
        complete=item["receipt"]["complete"],
        visible=bool(v["raw"]),
        schema_over_allocated=typed,
        schema_if_evaluated=v["schema_valid"],
        structured_pass=v["contract"] == "structured_relations_pass",
        needs_review=v["contract"] == "needs_review",
        raw_requires_prose_review=bool(v["manual_review"]),
        published_model=not v["fallback"],
        fallback=v["fallback"],
    )
    errors = {e["category"] for e in v["errors"]}
    for category in set(ERRORS) | errors:
        flags[category] = category in errors if typed else None
    claims = answer["investigations"] if typed else []
    flags["raw_abstention"] = answer["abstain"] if typed else None
    flags["correct_event_echo"] = (
        answer["evidence_key"] == protocol.event_key(context["evidence"]) if typed else None
    )
    for name, control in context["controls"].items():
        flags[f"published_equals_{name}"] = v["published"] == describe(control)
        flags[f"priority_matches_{name}"] = (
            bool(claims and claims[0]["check_id"] == control["priority"]) if typed else None
        )
    return flags


def frequency(values):
    observed = [v for v in values if v is not None]
    return dict(n=sum(observed), d=len(observed))


def paired(one, two):
    pairs = [(a, b) for a, b in zip(one, two, strict=True) if a is not None and b is not None]
    return dict(
        d=len(pairs),
        left_only=pairs.count((True, False)),
        right_only=pairs.count((False, True)),
        both=pairs.count((True, True)),
        neither=pairs.count((False, False)),
    )


def summarize(plan, db):
    # The caller holds a single read snapshot with a validated journal binding.
    account = journal.account(db)
    if account["received"] != allocation.REQUESTS or account["stop"] or account["pending"]:
        raise ValueError("Final evaluation requires all primary positions settled")
    if db.execute("PRAGMA integrity_check").fetchall()[0][0] != "ok":
        raise ValueError("Ledger integrity check failed")
    contexts = json.loads(prepare.blob(plan.folder.parent / "preview-v1/local-inputs.json"))
    rows = study.report(plan.folder, {"slots": plan.slots}, db)
    metadata = {}
    groups = list(dict.fromkeys(s["group"] for s in plan.slots))
    for field in ("request_id", "response_id"):
        ids = {r["receipt"][field] for r in rows}
        if len(ids) != len(rows) or not all(ids):
            raise ValueError("Missing or duplicated provider identity")
    money = Decimal(0)
    flags = {}
    for row in rows:
        money += audit_receipt(row["receipt"])
        flags[row["group"], row["arm"]] = indicators(row, contexts[row["group"]])
    if money != Decimal(account["known_estimated_usd"]):
        raise ValueError("Cumulative spend differs from token audit")
    keys = sorted(set().union(*(f.keys() for f in flags.values())))

    def series(arm, key):
        return [
            flags[g, arm].get(key, False if flags[g, arm]["schema_over_allocated"] else None) for g in groups
        ]

    for arm in ARMS:
        sample = [r for r in rows if r["arm"] == arm]
        latencies = sorted(r["latency_ms"] for r in sample)
        if any(type(n) is not int or n < 0 for n in latencies):
            raise ValueError("Missing or invalid latency")
        metadata[arm] = dict(
            allocated=len(sample),
            contract=dict(Counter(r["evaluation"]["contract"] for r in sample)),
            measures={key: frequency(series(arm, key)) for key in keys},
            tokens={
                k: sum(r["receipt"][k] for r in sample)
                for k in ("input_tokens", "cached_input_tokens", "output_tokens", "reasoning_tokens")
            },
            estimated_usd=str(sum(Decimal(r["receipt"]["cost_usd"]) for r in sample)),
            latency_ms={str(p): latencies[ceil(len(latencies) * p / 100) - 1] for p in (50, 95)},
        )
    comparisons = {
        f"{a} vs {b}": {k: paired(series(a, k), series(b, k)) for k in keys} for a, b in COMPARISONS
    }
    return dict(
        protocol=allocation.RELEASE,
        ordered_slots_sha256=plan.identity,
        reader_strata_sha256=digest(wire(plan.sampled)),
        model=MODEL,
        events=len(groups),
        server_status=dict(Counter(r["receipt"]["server_status"] for r in rows)),
        incomplete_reasons=dict(
            Counter(
                r["receipt"]["incomplete_reason"]
                for r in rows
                if r["receipt"]["server_status"] == "incomplete"
            )
        ),
        account=account,
        arms=metadata,
        paired=comparisons,
    )


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path)
    plan = allocation.load(parser.parse_args().directory)
    with closing(journal.connect(journal.location(), plan, readonly=True)) as db:
        db.execute("BEGIN")
        result = summarize(plan, db)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
