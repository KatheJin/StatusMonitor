"""Blind research exports. Reception, research grading and presented report have separate denominators."""

from hashlib import sha256
import json
from pathlib import Path
import secrets

from demo.ablation.prepare import blob
from demo.ablation.readers import GRADE_FIELDS, STAGES, describe, read_ratings, summarize, write_csv
from demo.ablation.requests import wire


def export(folder, results, seal, cohort):
    original = folder.parent / "preview-v1"
    contexts = json.loads(blob(original / "local-inputs.json"))
    selected = [r for r in results if r["cohort"] == cohort]
    groups = sorted({r["group"] for r in selected})
    if not any(r.get("receipt") for r in selected):
        raise ValueError("No received model outputs in this cohort")
    # Distinct immutable editions as the pilot fills. Never replace a completed reader's work.
    edition = folder.parent / ("readers-v2-" + cohort + "-" + sha256(wire(selected)).hexdigest()[:12])
    edition.mkdir(mode=0o700)
    operator = edition / "operator"
    operator.mkdir()
    answers = json.loads(blob(original / "grader/answers.json"))
    (operator / "answers.json").write_bytes(wire([a for a in answers if a["group"] in groups]))
    outputs = {}
    for g in groups:
        for arm, c in contexts[g]["controls"].items():
            text = describe(c)
            outputs[g, arm] = dict(raw=text, semantic="Local rule output.", published=text)
    for r in selected:
        if "evaluation" in r:
            val = r["evaluation"]
            outputs[r["group"], r["arm"]] = dict(
                raw=val["raw"] or None,
                semantic=wire(
                    {k: val[k] for k in ("schema_valid", "contract", "errors", "manual_review", "partial")}
                ).decode(),
                published=val["published"],
            )
    keys = {}
    rng = secrets.SystemRandom()
    for reader in ("reader-1", "reader-2"):
        target = edition / reader
        (target / "evidence").mkdir(parents=True)
        rng.shuffle(groups)
        aliases = {g: f"X{i:03}" for i, g in enumerate(groups, 1)}
        for g, x in aliases.items():
            (target / "evidence" / (x + ".json")).write_bytes(
                wire(dict(observations=contexts[g]["evidence"], review_library=contexts[g]["cards"]))
            )
        tasks = [(g, a, stage) for (g, a), v in outputs.items() for stage in STAGES if v[stage] is not None]
        rng.shuffle(tasks)
        mapping = {}
        packets = []
        for i, (g, a, stage) in enumerate(tasks, 1):
            alias = f"R{i:04}"
            mapping[alias] = [g, a, stage]
            packets.append(dict(id=alias, evidence=aliases[g], output=outputs[g, a][stage]))
        (target / "reports.json").write_bytes(wire(packets))
        write_csv(target / "ratings.csv", ("id", *GRADE_FIELDS), [{"id": p["id"]} for p in packets])
        pairs = []
        for r in selected:
            g, a = r["group"], r["arm"]
            if (g, a) not in outputs:
                continue
            for stage in ("raw", "published"):
                if not outputs[g, a][stage]:
                    continue
                for control in ("deterministic", "knowledge_rule"):
                    sides = [(a, outputs[g, a][stage]), (control, outputs[g, control]["published"])]
                    rng.shuffle(sides)
                    pairs.append((g, stage, *sides))
        rng.shuffle(pairs)
        comparisons = []
        for i, (g, stage, left, right) in enumerate(pairs, 1):
            alias = f"P{i:04}"
            mapping[alias] = [g, stage, left[0], right[0]]
            comparisons.append(dict(id=alias, evidence=aliases[g], left=left[1], right=right[1]))
        (target / "comparisons.json").write_bytes(wire(comparisons))
        write_csv(
            target / "preferences.csv",
            ("id", "choice", "why", "actionable_delta"),
            [{"id": p["id"]} for p in comparisons],
        )
        (target / "instructions.md").write_bytes((Path(__file__).with_name("rubric.md")).read_bytes())
        keys[reader] = mapping
    (operator / "key.json").write_bytes(wire(keys))
    (operator / "dispositions.json").write_bytes(
        wire(
            [
                dict(group=r["group"], arm=r["arm"], fallback=r["evaluation"]["fallback"])
                for r in selected
                if "evaluation" in r
            ]
        )
    )
    files = {
        p.relative_to(edition).as_posix(): sha256(p.read_bytes()).hexdigest()
        for p in edition.rglob("*")
        if p.is_file() and p.suffix != ".csv"
    }
    (operator / "seal.json").write_bytes(wire(dict(study=seal, files=files)))
    return edition.name


def grades(edition):
    report = summarize(edition)
    ratings, _ = read_ratings(edition)
    dispositions = json.loads(blob(edition / "operator/dispositions.json"))
    rejected = {(d["group"], d["arm"]) for d in dispositions if d["fallback"]}
    # Report reader-specific counts; never assign a human grade on behalf of a missing reader.
    per_reader = {}
    for reader in ("reader-1", "reader-2"):
        votes = [
            votes[reader]["novelty"]
            for (g, a, stage), votes in ratings.items()
            if stage == "raw" and (g, a) in rejected and reader in votes
        ]
        per_reader[reader] = dict(graded_raw_fallbacks=len(votes), useful=sum(v == "useful" for v in votes))
    return {**report, "useful_raw_reasoning_with_fallback": per_reader}
