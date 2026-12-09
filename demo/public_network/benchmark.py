"""Replay a frozen public corpus or preview four requests. This module has no model transport."""
import argparse
import asyncio
from collections import Counter
from datetime import date
from decimal import Decimal
import json
from pathlib import Path

from demo.network_advice.study import Captured
from reporting import network_advice as advice
from reporting.grounded import encoded
from reporting.network_assessment import VERSION, phase
from .acquire import digest
from .ooni import SOURCE, import_archive, validate_observation

DATA = Path(__file__).parent / "data"
DAY = date(2026, 12, 9)
PILOT = ("M07", "M11")
HYPOTHESES = {"dns_issue": "resolver_or_name", "tcp_issue": "path_or_listener",
              "tls_issue": "tls_peer_or_trust", "timeout_issue": "unknown", "http_issue": "http_responder"}
LIMITATIONS = ["unmatched_attempts", "no_same_path_control", "no_matched_latency_baseline",
               "no_host_telemetry", "no_independent_root_cause_label"]


def classify(row):
    stage, state, code = row["stage"], row["state"], row["status"]
    if state == "completed" and stage == "http" and code is not None:
        outcome = "http_ok" if code < 300 else "http_redirect" if code < 400 else "http_status_error"
        return phase(dict(quality="observed", outcome=outcome, status=code)), code
    if state == "failed":
        outcome = {"dns": "dns_failure", "tcp": "tcp_failure", "tls": "tls_failure"}.get(stage)
        if stage == "http" and row["error"] == "generic_timeout_error":
            outcome = "request_timeout"
        return phase(dict(quality="observed", outcome=outcome)), outcome
    return "unmeasured", None


def assessment(case):
    if case["source"] != SOURCE:
        raise ValueError("Unsupported measurement source")
    rows = {f"R{i}": r for i, r in enumerate(case["observations"], 1)}
    for row in rows.values():
        validate_observation(row)
    facts, findings = {}, []
    for ref, row in rows.items():
        rule, value = classify(row)
        stage = row["stage"]
        facts[ref] = dict(metric="transfer" if stage == "http" else stage, value=value,
                          quality="observed" if row["state"] in ("completed", "failed") else "unknown",
                          source="ooni_" + row["observer"], scope=row["observer"],
                          unit="HTTP" if row["status"] is not None else "outcome")
        if row["observer"] != "probe" or rule not in HYPOTHESES:
            continue
        # These observations limit a measurement-wide outage claim. They need not be the
        # same IP, redirect hop, method or transaction. Never claim a matched path.
        limits = [k for k, r in rows.items() if r["stage"] == stage and r["state"] == "completed"
                  and (stage != "http" or 200 <= r["status"] < 400)]
        findings.append(dict(rule=rule, hypothesis=HYPOTHESES[rule], supporting=[ref], contrary=limits))
    return dict(version=VERSION, evidence=facts, findings=findings, missing=[], baselines=[],
                profile="public", origin="public_measurement", root_cause="unknown")


def prepare(case, rag):
    a = assessment(case)
    prepared = advice.prepare(a, rag=rag, today=DAY)
    bundle = prepared["bundle"]
    bundle.update(measurement_source=SOURCE, limitations=LIMITATIONS,
                  scope_note="Counts group stage attempts within one measurement. Helper observations use a different vantage. "
                             "Limits on a blanket failure do not establish a matched transaction or an accessible origin.")
    comparison = case.get("dns_address_sets")
    if comparison is not None:
        if set(comparison) != {"A", "AAAA"} or not all(v in {"equal","overlap","disjoint","unknown"} for v in comparison.values()):
            raise ValueError("Unexpected DNS comparison")
        bundle.update(dns_address_sets=comparison, dns_scope="Same input hostname and record family at probe and helper. "
                      "Different answers can be legitimate and do not establish a resolver failure.")
    for alias, ref in prepared["local_refs"].items():
        row = case["observations"][int(ref[1:]) - 1]
        bundle["facts"][alias].update(stage=row["stage"], state=row["state"], method=row["method"],
                                      count=row["count"], error=row["error"])
    return prepared


def request(case, arm):
    if arm not in ("C", "D"):
        raise ValueError("Unknown preview arm")
    p = prepare(case, arm == "D")
    return advice.preview(p, advice.Profile(), case["id"])


async def evaluate(case):
    results = {}
    for rag, local, mock in ((False, "A", "C"), (True, "B", "D")):
        p = prepare(case, rag)
        b = p["bundle"]
        checks = sorted(b["procedures"])
        results[local] = dict(checks=checks, knowledge=sorted(b["knowledge"]))
        r = advice.preview(p, advice.Profile(), case["id"])
        provider = Captured(advice.OfflineModel(b))
        result = await advice.simulate(p, r, provider=provider)
        results[mock] = dict(status=result["status"], accepted=result["accepted"],
                             raw_mock=provider.raw, rejected=result["rejected"], checks=[v["test"] for v in result["accepted"]],
                             external_requests=result["external_requests"])
    return dict(id=case["id"], group=case["group"], root_cause="unknown",
                rules=sorted({h["rule"] for h in assessment(case)["findings"]}), arms=results)


def stats(corpus):
    rows = [r for c in corpus["cases"] for r in c["observations"]]
    counters = Counter()
    for r in rows:
        counters["/".join((r["observer"], r["stage"], r["state"]))] += r["count"]
    times = [c["start_utc"] for c in corpus["cases"]]
    runtimes = [c["test_runtime_seconds"] for c in corpus["cases"] if c["test_runtime_seconds"] is not None]
    return dict(measurements=len(times), report_groups=len({c["group"] for c in corpus["cases"]}),
                first_utc=min(times), last_utc=max(times),
                raw_bytes=sum(c["raw"]["bytes"] for c in corpus["cases"]),
                page_bytes=sum(p["bytes"] for p in corpus["pages"]), attempts=dict(sorted(counters.items())),
                whole_test_seconds=dict(known=len(runtimes), minimum=min(runtimes, default=None), maximum=max(runtimes, default=None)),
                dns_address_sets={f:dict(Counter(c["dns_address_sets"][f] for c in corpus["cases"])) for f in ("A","AAAA")},
                measurements_without_probe_stage={s:sum(not any(r["stage"] == s and r["observer"] == "probe"
                    for r in c["observations"]) for c in corpus["cases"]) for s in ("dns","tcp","tls","http")})


def freeze(corpus):
    slots = {}
    selected = {c["id"]: c for c in corpus["cases"] if c["id"] in PILOT}
    if len({selected[c]["group"] for c in PILOT}) != len(PILOT):
        raise ValueError("Pilot slots must use separate report groups")
    for key in PILOT:
        for arm in ("C", "D"):
            r = request(selected[key], arm)
            if r["potential_calls"] != 1 or r["authorized_calls"] != 0:
                raise ValueError("Unexpected preview eligibility")
            # Conservative admission estimate at operator-supplied standard rates.
            cap = (Decimal(".75") * (r["bytes"] + 512) + Decimal("4.50") * r["max_output_tokens"]) / 1_000_000
            slots[key+"/"+arm] = dict(body_sha256=digest(encoded(r["body"])), bytes=r["bytes"],
                                      estimated_cap_usd=str(cap))
    return dict(version="public-network-study-v1", review_date=DAY.isoformat(),
                arms={"A":"deterministic", "B":"deterministic_with_local_knowledge",
                      "C":"constrained_advice", "D":"constrained_advice_with_local_knowledge"},
                comparison_unit="measurement_paired_across_arms_clustered_by_report",
                review=["source_stage_and_observer_consistency", "scope_limit_retention",
                        "applicability_and_prerequisites", "conditional_order_beyond_B",
                        "raw_vs_rejected_vs_published", "tokens_latency_cost"],
                root_cause_scoring="unavailable_without_independent_truth",
                corpus_sha256=digest(encoded(corpus)), model=advice.MODEL, destination=advice.DESTINATIONS["openai"],
                reasoning="low", max_output_tokens=1024, timeout_seconds=25, retries=0, authorized_calls=0,
                future_max_calls=4, proposed_budget_usd="0.04",
                input_usd_per_million="0.75", output_usd_per_million="4.50", slots=slots)


def frozen():
    corpus = json.loads((DATA / "measurements.json").read_bytes())
    protocol = json.loads((DATA / "protocol.json").read_bytes())
    if freeze(corpus) != protocol:
        raise ValueError("Corpus or protocol drift; restore the frozen files before replay")
    return corpus, protocol


async def evaluate_all(cases):
    return [await evaluate(c) for c in cases]


def summarize(rows):
    arm_counts = {}
    for arm in ("C", "D"):
        decisions = [r["arms"][arm] for r in rows]
        arm_counts[arm] = dict(dispositions=dict(Counter(d["status"] for d in decisions)),
                               published_items=sum(len(d["accepted"]) for d in decisions),
                               rejected_items=sum(len(d["rejected"]) for d in decisions),
                               beyond_local_library=sum(bool(set(r["arms"][arm]["checks"]) -
                                                             set(r["arms"]["B"]["checks"])) for r in rows))
    return dict(measurements=len(rows), report_groups=len({r["group"] for r in rows}),
                measurements_by_rule=dict(Counter(rule for r in rows for rule in r["rules"])),
                measurements_with_rule=sum(bool(r["rules"]) for r in rows),
                measurements_with_added_local_knowledge_check=sum(bool(set(r["arms"]["B"]["checks"]) -
                                                                        set(r["arms"]["A"]["checks"])) for r in rows),
                mock=arm_counts, labeled_root_causes=0, root_cause_accuracy=None,
                external_requests=0, real_model_latency_ms=None, real_tokens=None, actual_model_cost_usd=0)


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    sub.add_parser("stats")
    sub.add_parser("evaluate")
    sub.add_parser("summary")
    preview = sub.add_parser("preview")
    preview.add_argument("--case", choices=PILOT)
    preview.add_argument("--arm", choices=("C", "D"))
    sub.add_parser("verify-archive").add_argument("directory", type=Path)
    args = cli.parse_args()
    corpus, protocol = frozen()
    if args.command == "verify-archive":
        if import_archive(args.directory) != corpus:
            cli.exit(1, "Archive differs from the frozen selection.\n")
        result = {"verified": True, "corpus_sha256": protocol["corpus_sha256"]}
    elif args.command == "preview":
        if bool(args.case) != bool(args.arm):
            cli.error("Provide both case and arm for a single preview")
        result = protocol if not args.case else request(next(c for c in corpus["cases"] if c["id"] == args.case), args.arm)
    elif args.command == "stats":
        result = stats(corpus)
    else:
        result = asyncio.run(evaluate_all(corpus["cases"]))
        if args.command == "summary":
            result = summarize(result)
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
