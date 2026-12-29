"""Small frozen synthetic population. No file, prompt or grant input."""
from contextlib import closing, contextmanager
from dataclasses import dataclass
from pathlib import Path
from random import Random
import sqlite3
from tempfile import TemporaryDirectory

from demo.offline.archive import add, create, key
from .questions import QUESTIONS

SEED = 26122908
EPOCH = 1768463380
LANES = ("gateway", "ref1", "ref2")


@dataclass(frozen=True)
class Case:
    family: str
    intent: str
    variant: int = 0
    step: int = 2
    origin: int = EPOCH
    left: int = 0
    right: int = 60
    bursts: tuple = ((6, 11),)
    # All planted changes use session slots, never selection-relative seconds.
    changes: tuple = ()
    retention: str = "raw"
    holdout: bool = False

    @property
    def question(self):
        return QUESTIONS[self.intent][self.variant]

    def sample(self, role, slot):
        if self.retention == "empty":
            return None
        for lane, t, value in self.changes:
            if (role, slot) == (lane, t):
                return value
        if role == "gateway":
            return "timeout" if slot in (45, 55) else 3
        for first, count in self.bursts:
            if slot in range(first, first + self.step * count, self.step):
                return "unreachable" if slot == first + self.step * (count - 1) else "timeout"
        return 12 if role == "ref1" else 24


def population():
    rng = Random(SEED)
    rows = []
    for family, value in (("complete", 3), ("gap", None), ("negative", "timeout"),
                          ("offline", "offline"), ("unreachable", "unreachable")):
        for intent in QUESTIONS:
            rows.append(Case(family, intent, changes=(("gateway", 16, value),)))
    for family in ("minute", "mixed", "empty", "long", "clipped"):
        for intent in ("when", "compound", "count"):
            rows.append(Case(family, intent, right=3660 if family == "long" else 120,
                             retention=family if family in ("minute", "mixed", "empty") else "raw",
                             bursts=((6, 16),) if family == "clipped" else ((6, 11),)))
    # Entire geometries held out together. The split is not a claim of blind testing.
    designs = [
        ("stagger", dict(bursts=(), changes=(("ref1", 10, "timeout"), ("ref2", 12, "timeout")))),
        ("quiet", dict(bursts=(), changes=(("gateway", 45, 3), ("gateway", 55, 3)))),
        ("tied", dict(bursts=((4, 4), (34, 4)), changes=(("gateway", 36, None),))),
        ("offset", dict(bursts=((10, 11),), left=5, right=57, changes=(("gateway", 20, None),))),
        ("midnight", dict(origin=EPOCH - EPOCH % 86400 + 86386, step=1, bursts=((10, 11),))),
        ("boundary", dict(step=5, bursts=((40, 6),), left=13, right=85,
                          changes=(("gateway", 60, "offline"),))),
        ("partial", dict(step=1, changes=(("ref1", 9, None),))),
        ("exact-cap", dict(bursts=((4, 15),))),
    ]
    for family, options in designs:
        for intent in QUESTIONS:
            rows.append(Case(family, intent, variant=1, holdout=True, **options))
    rng.shuffle(rows)
    return {c.family + "-" + c.intent: c for c in rows}


CASES = population()


def case_for(name):
    if type(name) is not str or name not in CASES:
        raise ValueError("unknown synthetic exercise")
    return CASES[name]


@contextmanager
def fixture(name):
    c = case_for(name)
    with TemporaryDirectory() as folder:
        path = Path(folder) / "synthetic.db"
        create(path)
        with closing(sqlite3.connect(path)) as db, db:
            add(db, 1, c.origin, max(60, c.right), c.sample, cadence=c.step, raw=c.retention != "minute")
            if c.retention == "mixed":
                db.execute("DELETE FROM q_raw WHERE slot=60")
        saved = path.read_bytes()
        try:
            yield path, dict(key=key(1), start=c.origin + c.left, end=c.origin + c.right)
        finally:
            if path.read_bytes() != saved:
                raise RuntimeError("archive changed")
