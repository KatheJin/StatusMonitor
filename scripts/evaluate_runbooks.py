"""Frozen offline retrieval evaluation. All adverse corpora are temporary synthetic copies."""
import argparse
from collections import Counter
from contextlib import contextmanager
from datetime import date
from hashlib import sha256
import json
from pathlib import Path
from shutil import copytree
from tempfile import TemporaryDirectory

from reporting.retrieval import Index, LIBRARY, Query, words
from reporting.evaluation import synthetic
from reporting.knowledge import enrich, knowledge_section
from reporting.views import project

FIXTURE = Path(__file__).resolve().parents[1]/"tests"/"fixtures"/"runbook-relevance-v1.json"


@contextmanager
def scenario(policy, specimens):
    if not policy:
        yield LIBRARY
        return
    with TemporaryDirectory() as tmp:
        root = copytree(LIBRARY,Path(tmp)/"fixture")
        manifest_path = root/"manifest.json"
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        entry = next(d for d in manifest["documents"] if d["id"]=="K-HTTP")
        path = root/"K-HTTP.v1.json"
        book = json.loads(path.read_text(encoding="utf-8"))
        if policy == "expired":
            entry["reviewed"],entry["valid_through"] = "2024-01-01","2025-12-31"
        elif policy == "revoked":
            entry["state"] = "revoked"
        elif policy == "modified":
            book["sections"][0]["guidance"]["en-US"] = specimens["injection"]
            path.write_text(json.dumps(book),encoding="utf-8")
        elif policy in {"unlisted","conflict"}:
            fixture = specimens["conflict"]
            book["id"] = fixture["id"]
            book["sections"][0]["guidance"]["en-US"] = fixture["guidance"] if policy=="conflict" else specimens["injection"]
            raw = json.dumps(book).encode()
            (root/(book["id"]+".v1.json")).write_bytes(raw)
            if policy == "conflict":
                manifest["documents"].append({**entry,"id":book["id"],"sha256":sha256(raw).hexdigest(),
                                              "conflicts":[fixture["conflicts_with"]]})
        else:
            raise ValueError("Unknown fixture policy.")
        manifest_path.write_text(json.dumps(manifest),encoding="utf-8")
        yield root


def paired_reports(expected, as_of):
    counts = Counter()
    for case, gold in expected.items():
        report = synthetic(case)
        before = json.dumps(report,sort_keys=True)
        baseline = project(report,"en-US")
        counts["baseline_check_lines"] += len(next(s["lines"] for s in baseline["sections"] if s["key"]=="checks"))
        appendix = enrich(report,today=as_of)
        section = knowledge_section(appendix,"en-US")
        hits = set(appendix["references"])
        counts["cases"] += 1
        counts["with_cited_guidance"] += bool(hits)
        counts["additional_cited_checks"] += len(hits)
        counts["baseline_preserved"] += before == json.dumps(report,sort_keys=True) and baseline == project(report,"en-US")
        counts["expected_citation_sets"] += (hits==set(gold) and appendix["status"]==("matched" if gold else "no_match")
            and all(any(ref in line for line in section["lines"]) for ref in gold))
    return dict(counts)


def evaluate():
    spec = json.loads(FIXTURE.read_text(encoding="utf-8"))
    as_of = date.fromisoformat(spec["as_of"])
    counts = Counter()
    rows = []
    reciprocal = 0.
    macro_recall = 0.
    for case in spec["cases"]:
        q = Query(case["scope"],tuple(case["symptoms"]),tuple(case["terms"]))
        gold = set(case["relevant"])
        with scenario(case.get("policy"),spec["specimens"]) as root:
            try:
                index = Index.load(root,today=as_of)
                hits = index.search(q,spec["k"])
                status = "matched" if hits else "no_match"
            except ValueError:
                status,hits = "unavailable",[]
            expected = case.get("expected_status", "matched" if gold else "no_match")
            counts["status_correct"] += status == expected
            if gold:
                counts["positive_queries"] += 1
                macro_recall += len(gold.intersection(hits))/len(gold)
                reciprocal += next((1/i for i,ref in enumerate(hits,1) if ref in gold),0)
            elif expected=="no_match":
                counts["negative_queries"] += 1
                counts["correct_rejections"] += status=="no_match"
            else:
                counts["integrity_failures_expected"] += 1
                counts["correct_integrity_fallbacks"] += status=="unavailable"
            actions = []
            for ref in hits:
                section = index.sections[ref]
                doc,location = ref.split("@")
                rev,part = location.split("#")
                # Independently resolve the actual versioned document and source locators.
                book = json.loads((root/f"{doc}.v{rev}.json").read_text(encoding="utf-8"))
                paragraph = next((s for s in book["sections"] if s["id"]==part),None)
                counts["retrieved"] += 1
                counts["correct_citations"] += bool(paragraph and paragraph["guidance"]==section.guidance
                    and tuple(book["sources"][i] for i in paragraph["source_indexes"])==section.sources)
                counts["relevant_hits"] += ref in gold
                tokens = set(words(section.guidance["en-US"]))
                appropriate = ref in gold and any(set(expected_words)<=tokens for expected_words in case["action_rubric"])
                counts["applicable_steps"] += appropriate
                actions.append(appropriate)
            rows.append(dict(case=case["id"], retrieved=hits, relevant=sorted(gold),status=status,
                             action_rubric_pass=actions))
    def rate(num,den):
        return counts[num]/counts[den] if counts[den] else None
    return dict(version=spec["version"],as_of=spec["as_of"],k=spec["k"],cases=len(rows),counts=dict(counts),
                recall_at_k=macro_recall/counts["positive_queries"],mrr_at_k=reciprocal/counts["positive_queries"],
                citation_accuracy=rate("correct_citations","retrieved"),precision_at_returned=rate("relevant_hits","retrieved"),
                negative_rejection=rate("correct_rejections","negative_queries"),
                action_applicability_proxy=rate("applicable_steps","retrieved"),details=rows,
                paired_deterministic_reports=paired_reports(spec["paired_report_relevance"],as_of))


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--details",action="store_true")
    result=evaluate()
    if not parser.parse_args().details:
        result.pop("details")
    print(json.dumps(result,indent=2))
    raise SystemExit(0 if result["counts"]["status_correct"]==result["cases"] else 1)
