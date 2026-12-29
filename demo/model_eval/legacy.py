"""Offline planted-case evaluation. Replay the 63 frozen 026G cases with python -B -S -m demo.model_eval.legacy."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
from time import perf_counter
from statistics import mean

from .legacy_cases import cases, SEED, A
from demo.offline.archive import create, add, key
from demo.offline.client_fixture import A as FIXTURE_A
from desktop.diagnosis import analyze

assert __debug__ and FIXTURE_A == A
forbidden = []


def guard(event, args):
    if event.startswith(("socket.", "subprocess.", "os.system")):
        forbidden.append(event)
        raise AssertionError("Unexpected external side effect")


sys.addaudithook(guard)


def evaluate(path, case):
    create(path)
    with closing(sqlite3.connect(path)) as db, db:
        add(db, 1, case.start, case.length, case.pattern, cadence=case.step, raw=case.mode != "minute")
        if case.mode == "mixed":
            db.execute("DELETE FROM q_raw WHERE slot=60")
        if case.mode == "missing_block":
            db.execute("DELETE FROM q_minute WHERE slot=60")
    a, b = case.start + case.offset, case.start + case.length - case.offset
    data = dict(key=key(1), question=case.question, start=a, end=b)
    before = path.read_bytes()
    started = perf_counter()
    ans = analyze(path, data)
    elapsed = round((perf_counter() - started) * 1000, 3)
    unchanged = path.read_bytes() == before
    facts = ans["facts"]
    actions = [s["action"] for s in ans.get("steps", ())]
    required = case.required
    claims = errors = 0

    def claim(test):
        nonlocal claims, errors
        claims += 1
        errors += int(not test)

    unsupported = wrong_time = 0
    for row in facts:
        supported = (
            row["id"]
            and row["source"] == "synthetic"
            and row["units"] == dict(roles="samples", joint="rounds", time="s")
        )
        unsupported += int(not supported)
        start, end = (a, b)
        if row["query"] == "window":
            burst = case.failures[0]
            start, end = case.start + burst[0], case.start + burst[-1] + 1
        match = (row["start"], row["end"]) == (start, end)
        wrong_time += int(not match)
        claim(match)
        for role in ["gateway", "ref1", "ref2"]:
            step = 1 if role == "gateway" else case.step
            slots = range(start - case.start, end - case.start)
            samples = [
                case.pattern(role, i) if case.mode != "missing_block" or i < 60 else None
                for i in slots
                if i % step == 0
            ]
            counts = {
                "planned": len(samples),
                "reply": sum(type(v) is int for v in samples),
                "timeout": samples.count("timeout"),
                "unreachable": samples.count("unreachable"),
                "missing": samples.count(None),
                "unavailable": samples.count("offline"),
            }
            for k, v in counts.items():
                claim(row["roles"][role][k] == v)
        claim(row["joint"] == case.expect)
        dated = row["query"] == "events" and not case.abstain
        expected = (
            [
                (
                    case.start + g[0],
                    case.start + g[-1],
                    len(g),
                    (len(g) - 1) * case.step,
                    len(g) * case.step,
                )
                for g in case.failures
            ]
            if dated
            else []
        )
        periods = [(p["first"], p["last"], p["rounds"], p["span"], p["nominal"]) for p in row["groups"]]
        claim(periods == expected)
        wrong_time += int(periods != expected)
        expected_gateway = (
            (
                [case.start + 45, case.start + 55]
                if case.mode == "original"
                else [case.start + 16]
                if case.mode == "negative"
                else []
            )
            if dated
            else []
        )
        claim([p["at"] for p in row["gateway_events"]] == expected_gateway)
    expected_state = "insufficient" if case.abstain else "success"
    correct = ans["state"] == expected_state and bool(facts) and not errors
    return dict(
        case=case.name,
        step=case.step,
        path=actions,
        required=required,
        expected_state=expected_state,
        state=ans["state"],
        calls=ans.get("calls", 0),
        ms=elapsed,
        checks=claims,
        wrong=errors,
        correct=correct,
        wrong_time=wrong_time,
        unreferenced=unsupported,
        unchanged=unchanged,
        compliant=actions == required,
        needed=sum(a in actions for a in required),
        abstained=case.abstain and correct,
    )


with tempfile.TemporaryDirectory() as tmp:
    records = [evaluate(Path(tmp) / ("%.3d.db" % n), c) for n, c in enumerate(cases())]


def total(name):
    return sum(row[name] for row in records)


metrics = dict(
    cases=len(records),
    correct=total("correct"),
    path=total("compliant"),
    checks=total("checks"),
    errors=total("wrong"),
    required=sum(len(r["required"]) for r in records),
    needed=total("needed"),
    abstentions=total("abstained"),
    expected_abstentions=sum(c.abstain for c in cases()),
    avg_calls=round(mean(r["calls"] for r in records), 3),
    mean_ms=round(mean(r["ms"] for r in records), 3),
    wrong_time=total("wrong_time"),
    unreferenced=total("unreferenced"),
    unexpected_io=len(forbidden),
    failures=[r["case"] for r in records if not all(r[k] for k in ("correct", "unchanged", "compliant"))],
)
print(
    json.dumps(
        dict(
            seed=SEED,
            method="synthetic temporary SQLite, actual archive and rule loop, no model",
            metrics=metrics,
            records=records,
        ),
        indent=2,
    )
)
if (
    metrics["failures"]
    or forbidden
    or (metrics["correct"], metrics["checks"], metrics["needed"], metrics["abstentions"])
    != (63, 2596, 118, 6)
):
    sys.exit(1)
