"""Paired offline engineering acceptance. No provider credentials, database or external network."""
import argparse
import asyncio
from collections import Counter
from datetime import date
import json
from pathlib import Path
import random
from unittest.mock import patch

from reporting import rag
from reporting.diagnostics import diagnostic
from reporting.evaluation import dataset, metrics, score, synthetic
from reporting.locales import LANGUAGES
from reporting.presentation import format_view
from reporting.retrieval import Index
from reporting.views import project

RUBRIC = Path(__file__).resolve().parents[1]/"tests/fixtures/rag-differentials-v1.json"


def compare(case, report, mode, rubric):
    run = report.get("diagnostic_run", {})
    fallback = run.get("fallback", False)
    # Grade the report the reader actually receives, including deterministic
    # fallback. Count fallback and model acceptance separately.
    counts = score(case, report, "deterministic" if fallback else mode)
    d = report.get("grounded_diagnosis", {})
    facts = {f["alias"]:f["observation"] for f in d.get("confirmed", [])}
    hypotheses = {h["id"]:h for h in d.get("candidates", [])}
    rows = d.get("differential", {}).get("rows", [])
    steps = [row[key] for row in rows for key in ("first", "next") if row[key]]
    expected = rubric["cases"][case["id"]]
    acceptable = {cite: (group, inputs) for group in expected
                  for cite, inputs in rubric["comparisons"][group].items()}
    found = set()
    for step in steps:
        cite = step["knowledge"]
        if cite in acceptable:
            group, inputs = acceptable[cite]
            h = hypotheses.get(step["hypothesis"], {})
            if (set(inputs) == set(step["comparison"]["inputs"]) and step["status"] == "untested"
                    and facts.get(step["anchor"], {}).get("metric") == rubric["anchor_metrics"][group]
                    and h.get("supporting") == step["supporting"] and h.get("contradictory") == step["contradictory"]
                    and step["mechanism"] in rubric["mechanisms"][cite]):
                found.add(group)
                counts["applicable_cited_steps"] += 1
    counts.update(cited_steps=len(steps), required_comparisons=len(expected),
                  covered_comparisons=len(found), fallback=int(fallback),
                  no_knowledge=int(not expected), abstained_without_knowledge=int(not expected and not steps
                      and run.get("retrieval_status") == "no_match" and run["external_requests"] == 0),
                  with_conditional_plan=int(any(r["next"] for r in rows) or bool(d.get("plan", {}).get("investigations"))),
                  no_match_fallback=int(fallback and run.get("retrieval_status") == "no_match"),
                  raw_outputs=int(run.get("raw_schema_valid") is not None),
                  raw_valid=int(run.get("raw_schema_valid") is True),
                  cited_same_event_contrast=int(any(r["next"] and r["first"]["hypothesis"] != r["next"]["hypothesis"]
                                                   and r["first"]["anchor"] == r["next"]["anchor"] for r in rows)))
    if case["oracle"]["opposition"]:
        evidence = report["correlation"]["evidence"]
        if d:
            refs = {f["alias"]:f["reference"] for f in d["confirmed"]}
            counter = [refs[a] for h in d["candidates"] for a in h["contradictory"]]
        else:
            counter = [a for e in report["correlation"]["timeline"] for h in e["candidates"] for a in h["contradictory"]]
        counts["opposition_cases"] += 1
        counts["opposition_preserved"] += {evidence[a]["metric"] for a in counter} == set(case["oracle"]["opposition"])
    return counts


def blind_pack(directory, cases):
    root = directory.resolve()
    if root.is_relative_to(RUBRIC.parents[2]):
        raise ValueError("Select a new private directory outside the repository.")
    root.mkdir(exist_ok=False)
    packets = root/"packets"
    packets.mkdir()
    rng = random.SystemRandom()
    key = {}
    for case in cases:
        codes = ["X", "Y", "Z"]
        rng.shuffle(codes)
        key[case["id"]] = dict(zip(("deterministic","mock","rag_mock"), codes))
    (root/"coordinator-key.json").write_text(json.dumps(key,indent=2), encoding="utf-8")
    return packets, key


async def evaluate(blind_dir=None, lang="en-US"):
    rubric = json.loads(RUBRIC.read_bytes())
    suite = dataset()
    assert set(rubric["cases"]) == {case["id"] for case in suite["cases"]}
    index = Index.load(today=date.fromisoformat(rubric["review_date"]))
    totals = {}
    if blind_dir is not None:
        packets, key = blind_pack(blind_dir, suite["cases"])
    # A frozen review clock is confined to this offline evaluation. The actual
    # preview, provider and saved-report reader always use the current corpus.
    with patch.object(rag.Index, "load", return_value=index):
        for arm in ("deterministic", "mock", "rag_mock"):
            counts = Counter()
            for case in suite["cases"]:
                report = synthetic(case["id"])
                if arm != "deterministic":
                    report = await diagnostic(report, "mock", "local-mock", ["synthetic",case["id"]],
                                              with_rag=arm == "rag_mock")
                counts.update(compare(case, report, arm, rubric))
                if blind_dir is not None:
                    view = project(report, lang)
                    view.update(title=case["id"], introduction=[])
                    view["sections"] = [s for s in view["sections"] if s["key"] != "receipt"]
                    name = case["id"]+"-"+key[case["id"]][arm]+".md"
                    (packets/name).write_text(format_view(view, True)+"\n", encoding="utf-8")
            totals[arm] = metrics(counts)
            totals[arm]["structured_validity"] = counts["raw_valid"]/counts["raw_outputs"] if counts["raw_outputs"] else None
    return totals


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--blind-dir", type=Path, help="Create a new private packet directory and a separate coordinator key")
    parser.add_argument("--lang", choices=LANGUAGES, default="en-US")
    args = parser.parse_args()
    result = asyncio.run(evaluate(args.blind_dir, args.lang))
    print(json.dumps(result, indent=2))
    c = result["rag_mock"]["counts"]
    ok = all(v["fact_consistency"] == v["reference_accuracy"] == v["uncertainty_preservation"] == 1
             and v["unsupported_claim_rate"] == 0 for v in result.values())
    raise SystemExit(0 if ok and c["covered_comparisons"] == c["required_comparisons"]
                     and c["abstained_without_knowledge"] == c["no_knowledge"]
                     and c["cited_steps"] == c["applicable_cited_steps"]
                     and c["fallback"] == c["no_match_fallback"] else 1)
