"""Primary execution allocation. The released protocol owns the requests and all grading rules."""

from collections import Counter, defaultdict
from dataclasses import dataclass
from decimal import Decimal
import json
from pathlib import Path

from demo.ablation import prepare as v1
from demo.ablation.requests import ARMS, digest, wire
from demo.ablation_v2 import protocol

RELEASE = "a0276c6cb5d3dcf1c7f00c27d11daea893782ebee76a0efa43f2b41bb5486a98"
REQUESTS = 84
USD = Decimal("2.50")
BATCH_SIZE = 12
SAMPLE_SEED = "primary-reader-strata-v1"


@dataclass(frozen=True)
class Plan:
    folder: Path
    slots: tuple
    sampled: tuple

    @property
    def identity(self):
        return digest(wire([s["slot"] for s in self.slots]))

    def batch(self, number):
        if number not in range(1, 8):
            raise ValueError("Expected batch 1 through 7")
        return self.slots[(number - 1) * BATCH_SIZE : number * BATCH_SIZE]


def allocation(manifest, answers):
    pilot = [s for s in manifest["slots"] if s["cohort"] == "pilot"]
    slots = tuple(s for s in manifest["slots"] if s["cohort"] == "primary")
    prior = {a["group"] for a in answers if a["round"] == 1 and a["scenario"] == "D"}
    if (
        len(manifest["slots"]) != 88
        or len(pilot) != 4
        or len(slots) != REQUESTS
        or len(prior) != 1
        or {s["group"] for s in pilot} != prior
        or {s["group"] for s in slots} & prior
        or len({s["slot"] for s in manifest["slots"]}) != 88
    ):
        raise ValueError("Unexpected engineering or primary allocation")
    groups = []
    for i in range(0, REQUESTS, 4):
        event = slots[i : i + 4]
        if len({s["group"] for s in event}) != 1 or {s["arm"] for s in event} != set(ARMS):
            raise ValueError("An event must contain the four contiguous frozen arms")
        groups.append(event[0]["group"])
    if len(set(groups)) != 21 or Counter(a["group"] for a in answers) != Counter(groups + list(prior)):
        raise ValueError("Unexpected primary event identity")
    # Operator-only stratum labels, never used to construct a model request.
    strata = defaultdict(list)
    for a in answers:
        if a["group"] not in prior:
            strata[a["scenario"]].append(a["group"])
    if len(strata) != 11:
        raise ValueError("Unexpected reader strata")
    winners = {min(gs, key=lambda g: digest(wire([SAMPLE_SEED, g]))) for gs in strata.values()}
    return slots, tuple(g for g in groups if g in winners)


def load(root):
    folder, manifest, seal = protocol.sealed(root)
    if seal != RELEASE:
        raise ValueError("This executor is bound to the original v2 release")
    answers = json.loads(v1.blob(folder.parent / "preview-v1/grader/answers.json"))
    return Plan(folder, *allocation(manifest, answers))


def preview(plan):
    batches = []
    for number in range(1, 8):
        rows = plan.batch(number)
        tokens = sum(s["estimated_input_tokens"] for s in rows)
        estimate = (tokens * v1.RATE_IN + len(rows) * protocol.OUTPUT * v1.RATE_OUT) / v1.MILLION
        batches.append(
            dict(
                batch=number,
                events=3,
                requests=len(rows),
                estimated_input_tokens=tokens,
                estimated_usd_at_output_cap=str(estimate),
            )
        )
    return dict(
        release=RELEASE,
        ordered_primary_slots_sha256=plan.identity,
        reader_sample_sha256=digest(wire(plan.sampled)),
        reader_sample_events=len(plan.sampled),
        model=protocol.MODEL,
        reasoning="low",
        output_cap=protocol.OUTPUT,
        timeout_s=protocol.TIMEOUT,
        retries=0,
        cumulative_requests=REQUESTS,
        cumulative_usd=str(USD),
        reservation_per_request_usd=str(protocol.RESERVATION),
        batches=batches,
    )
