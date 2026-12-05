"""Paired study v2. The sealed v1 observations, cards, controls and allocation are read-only."""

from copy import deepcopy
import json
from pathlib import Path
from tempfile import TemporaryDirectory

from demo.ablation import prepare as v1
from demo.ablation.requests import ARMS, MODEL, WIRE_CAP, digest, wire

HERE = Path(__file__).parent
VERSION = "paired-trace-diagnosis-v2"
OUTPUT = 3072
TIMEOUT = 25
PILOT_LIMIT = 4
RESERVATION = (v1.RATE_IN * v1.CONTEXT + v1.RATE_OUT * OUTPUT) / v1.MILLION
RENAMES = {
    "pattern": "pattern_id",
    "check": "check_id",
    "action": "action_text",
    "supporting": "supporting_ids",
    "contrary": "counterevidence_ids",
    "outcome_one": "expected_outcome_one",
    "outcome_two": "expected_outcome_two",
}
INSTRUCTIONS = (
    " Use a vocabulary key in pattern_id and its comparison identifier in check_id. "
    "Use action_text for the human-readable proposed operation. "
    "Use only measured local evidence IDs in supporting_ids and counterevidence_ids. "
    "A hypothetical result belongs in expected_outcome_one or expected_outcome_two. "
    "A directly measured pattern uses certainty observed_pattern; a tentative explanation may use "
    "hypothesis. Do not assert an established cause. Cite the supplied evidence_key for this event. "
    "Prefer one discriminating investigation; keep genuinely competing explanations when useful."
)


def event_key(evidence):
    return "trace-" + digest(wire(evidence))[:20]


def upgrade(body):
    obj = json.loads(body)
    payload = json.loads(obj["input"])
    key = event_key(payload["evidence"])
    payload["evidence_key"] = key
    obj["input"] = wire(payload).decode()
    obj["max_output_tokens"] = OUTPUT
    obj["instructions"] += INSTRUCTIONS
    fmt = obj["text"]["format"]
    fmt["name"] = "paired_trace_v2"
    schema = fmt["schema"]
    schema["properties"]["evidence_key"] = {"type": "string", "enum": [key]}
    schema["required"].append("evidence_key")
    investigation = schema["properties"]["investigations"]["items"]
    investigation["properties"] = {RENAMES.get(k, k): v for k, v in investigation["properties"].items()}
    investigation["required"] = [RENAMES.get(k, k) for k in investigation["required"]]
    result = wire(obj)
    if len(result) > WIRE_CAP:
        raise ValueError("Transfer exceeds the registered byte cap")
    return result


def as_v1(raw):
    obj = deepcopy(raw)
    obj.pop("evidence_key", None)
    reverse = {v: k for k, v in RENAMES.items()}
    for i, claim in enumerate(obj["investigations"]):
        obj["investigations"][i] = {reverse.get(k, k): v for k, v in claim.items()}
    return obj


def sources():
    names = ("protocol.py", "grading.py", "receipts.py", "study.py", "review.py", "__main__.py", "rubric.md")
    return {name: digest((HERE / name).read_bytes().replace(b"\r\n", b"\n")) for name in names}


def private_study(root):
    root = Path(root).absolute()
    if root.resolve(strict=True) != root or any(
        (p / ".git").exists() or p.is_symlink() or p.is_junction() for p in (root, *root.parents)
    ):
        raise ValueError("Use the original private study directory outside Git")
    for path in (root / "preview-v2", root / "preview-v2/requests"):
        if path.is_junction() or path.is_symlink():
            raise ValueError("Unexpected redirected preview")
    return root


def prepare(root):
    original, manifest, parent = v1.sealed(private_study(root))
    answers = json.loads(v1.blob(original / "grader/answers.json"))
    (pilot,) = [a["group"] for a in answers if a["round"] == 1 and a["scenario"] == "D"]
    if {s["group"] for s in manifest["slots"][:4]} != {pilot}:
        raise ValueError("Engineering retest must match the original pilot")
    encode = v1.tokenizer()
    final = original.parent / "preview-v2"
    with TemporaryDirectory(dir=original.parent) as temp:
        draft = Path(temp) / "preview"
        (draft / "requests").mkdir(parents=True)
        slots = []
        for old in manifest["slots"]:
            body = upgrade(v1.blob(original / "requests" / (old["slot"] + ".json")))
            slot = digest(wire([VERSION, old["group"], old["arm"]]))[:24]
            (draft / "requests" / (slot + ".json")).write_bytes(body)
            slots.append(
                dict(
                    group=old["group"],
                    arm=old["arm"],
                    slot=slot,
                    cohort="pilot" if old["group"] == pilot else "primary",
                    sha256=digest(body),
                    bytes=len(body),
                    estimated_input_tokens=v1.counts(body, encode),
                    evidence_sha256=old["evidence_sha256"],
                    cards_sha256=old["cards_sha256"],
                )
            )
        for cohort, count in (("pilot", 1), ("primary", 21)):
            grouped = {}
            for s in slots:
                if s["cohort"] == cohort:
                    grouped.setdefault(s["group"], []).append(s["arm"])
            if len(grouped) != count or any(sorted(a) != sorted(ARMS) for a in grouped.values()):
                raise ValueError("Incomplete paired allocation")
        data = wire(
            dict(
                version=VERSION,
                parent_sha256=parent,
                model=MODEL,
                effort="low",
                output_cap=OUTPUT,
                timeout_seconds=TIMEOUT,
                retries=0,
                pricing=manifest["price_usd_per_million"],
                sources=sources(),
                slots=slots,
            )
        )
        (draft / "manifest.json").write_bytes(data)
        if final.exists():
            if any(
                v1.blob(final / f.relative_to(draft)) != f.read_bytes()
                for f in draft.rglob("*")
                if f.is_file()
            ):
                raise ValueError("Existing v2 preview differs; keep it intact")
        else:
            draft.rename(final)
    return digest(data)


def sealed(root):
    original, _, parent = v1.sealed(private_study(root))
    folder = original.parent / "preview-v2"
    data = v1.blob(folder / "manifest.json")
    seal = digest(data)
    if seal != json.loads((HERE / "release.json").read_bytes())["manifest_sha256"]:
        raise ValueError("Unreleased v2 preview")
    manifest = json.loads(data)
    if manifest["parent_sha256"] != parent or manifest["sources"] != sources():
        raise ValueError("Protocol or source material changed")
    for s in manifest["slots"]:
        if digest(v1.blob(folder / "requests" / (s["slot"] + ".json"))) != s["sha256"]:
            raise ValueError("Released request has changed")
    return folder, manifest, seal


def budget(manifest):
    result = {}
    for cohort in ("pilot", "primary", "all"):
        slots = [s for s in manifest["slots"] if cohort == "all" or s["cohort"] == cohort]
        n = len(slots)
        tokens = sum(s["estimated_input_tokens"] for s in slots)

        def cost(out):
            return str((v1.RATE_IN * tokens + v1.RATE_OUT * out * n) / v1.MILLION)

        result[cohort] = dict(
            requests=n,
            input_estimate=tokens,
            max_input_estimate=max(s["estimated_input_tokens"] for s in slots),
            cost_at_2048_usd=cost(2048),
            cost_at_cap_usd=cost(OUTPUT),
            absolute_reservation_usd=str(RESERVATION * n),
            by_arm={arm: sum(s["estimated_input_tokens"] for s in slots if s["arm"] == arm) for arm in ARMS},
        )
    return result
