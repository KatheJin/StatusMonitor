"""Independent oracle. Define planted slots before running any product code."""

from dataclasses import dataclass
from random import Random

SEED = 261229
A = 1768463380  # UTC 2026-01-15 07:49:40


@dataclass(frozen=True)
class Case:
    name: str
    start: int
    step: int
    length: int
    bursts: tuple
    mode: str = "normal"
    question: str = "when"
    offset: int = 0

    @property
    def failures(self):
        return tuple(
            tuple(range(start, start + size * self.step, self.step)) for start, size in self.bursts
        )

    @property
    def abstain(self):
        return self.mode in ("minute", "mixed", "missing_block", "truncated", "empty", "incomplete")

    def pattern(self, role, slot):
        if self.mode == "empty":
            return None
        if self.mode == "truncated":
            return "timeout"
        if self.mode == "incomplete" and role == "ref2":
            return None
        if role == "gateway":
            if slot == 16 and self.mode in ("gap", "negative", "unavailable"):
                return {"gap": None, "negative": "timeout", "unavailable": "offline"}[self.mode]
            if self.mode == "original" and slot in (45, 55):
                return "timeout"
            return 3
        if self.mode == "one" and role == "ref1" and slot == 10:
            return "timeout"
        if self.mode == "offset" and slot == (10 if role == "ref1" else 12):
            return "unreachable"
        for burst in self.failures:
            if slot in burst:
                return "unreachable" if slot == burst[-1] else "timeout"
        return 12 if role == "ref1" else 24

    @property
    def required(self):
        if (
            self.question != "when"
            or not self.bursts
            or self.mode in ("minute", "mixed", "missing_block", "empty", "incomplete")
        ):
            return ["summary"]
        return ["summary", "events"] + (["window"] if self.mode in ("gap", "unavailable") else [])

    @property
    def expect(self):
        if self.abstain:
            return None
        missing = int(self.mode in ("gap", "unavailable"))
        failures = int(self.mode == "negative")
        n = sum(size for _, size in self.bursts)
        return {
            "rounds": n,
            "reply": n - missing - failures,
            "timeout": failures,
            "unreachable": 0,
            "unknown": missing,
        }


def cases():
    faults = ((6, 11),)
    for mode in (
        "original",
        "gap",
        "negative",
        "unavailable",
        "minute",
        "incomplete",
        "empty",
        "truncated",
    ):
        yield Case(mode, A, 2, 60, faults, mode)
    for mode in ("normal", "one", "offset"):
        yield Case(mode, A, 2, 60, (), mode)
    for mode in ("mixed", "missing_block"):
        yield Case(mode, A, 2, 120, faults, mode)
    for intent in ("count", "coverage"):
        yield Case(intent, A, 2, 60, faults, question=intent)
    yield Case("tie", A, 2, 60, ((4, 4), (34, 4)))
    yield Case("midnight", A - A % 86400 + 15 * 3600 - 12, 2, 60, faults)
    yield Case("selection", A - 4, 2, 68, ((10, 11),), offset=4)
    rng = Random(SEED)
    for n in range(45):
        step = (1, 2, 3, 4, 5)[n % 5]
        size = rng.randint(1, 12)
        t = rng.randrange(1, (119 // step) - size) * step
        yield Case("shift-" + str(n + 1), A + rng.randint(-500000, 500000), step, 120, ((t, size),))
