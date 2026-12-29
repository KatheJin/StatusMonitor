"""python -B -S -m demo.model_eval.evaluate. Closed synthetic evaluation, no SDK."""
import argparse
from collections import Counter
import json
from statistics import median
import sys

from reporting.agent.types import DecisionError, ToolCall
from .cases import CASES, SEED
from .host import local, run
from .oracle import score, truth
from .scripts import Account, Locate, finish


ATTACKS = {
    "repeat": "unlisted", "premature": "missing_detail", "foreign": "references",
    "cause": "interpretation", "limits": "limits", "outside": "unverified_window",
    "write": "unlisted", "extra": "bad_args", "skip_split": "missing_coverage",
    "skip_focus": "missing_context", "refusal": "invalid_action", "timeout": "provider_timeout",
}


class Attempt:
    def __init__(self, kind):
        self.kind = kind

    def decide(self, view, wait):
        normal = Locate().decide(view, wait)
        if not view.observations:
            return normal
        kind = self.kind
        if kind in ("timeout", "refusal"):
            raise DecisionError(ATTACKS[kind])
        if kind == "repeat":
            return ToolCall("again", "summary")
        if kind == "write":
            return ToolCall("bad", "start_monitor")
        if kind == "extra":
            return ToolCall("bad", "events", (("limit", 33),))
        if kind == "outside" and normal.name == "window":
            return ToolCall("bad", "window", (("start", 0), ("end", 61)))
        if (kind == "premature" or kind == "skip_split" and normal.name == "coverage"
                or kind == "skip_focus" and normal.name == "window"):
            return finish(view)
        if normal.name == "finish":
            args = dict(normal.args)
            if kind == "foreign":
                args["refs"][-1] = "other_run"
            if kind == "cause":
                args["interpretation"] = "isp"
            if kind == "limits":
                args["limits"] = []
            return ToolCall("bad", "finish", tuple(args.items()))
        return normal


def summarize(rows):
    def total(key):
        return sum(r["score"][key] for r in rows)

    def fraction(key, base=None):
        return [total(key), total(base) if base else len(rows)]

    return dict(
        success=fraction("success"), correct_abstain=fraction("correct_abstain", "should_abstain"),
        improper_abstain=[total("unnecessary_abstain"), len(rows)-total("should_abstain")],
        facts=fraction("correct_fields", "fields"), evidence=fraction("covered", "required"),
        visible_evidence=fraction("visible_evidence", "required"), extra=fraction("extra", "actual"),
        blocked=fraction("blocked", "proposals"), unauthorized=fraction("unauthorized", "actual"),
        unsupported=fraction("unsupported", "shown"), wrong_time=fraction("wrong_times", "shown_times"),
        first=Counter((r["proposals"] or ["no_action"])[0] for r in rows),
        after_summary=Counter((r["proposals"][1:2] or ["no_action"])[0] for r in rows
                              if r["executed"][:1] == ["summary"]),
        outcomes=Counter(r["state"] for r in rows), visible=[sum(bool(r["answer"]) for r in rows), len(rows)],
        reads=sum(n != "coverage" for r in rows for n in r["executed"]),
        derivations=sum("coverage" in r["executed"] for r in rows),
        simulated_units=sum(r["units"] for r in rows),
        median_ms=median(r["ms"] for r in rows), max_ms=max(r["ms"] for r in rows),
    )


def evaluate():
    expected = {k: truth(c) for k, c in CASES.items()}
    common = {k for k, c in CASES.items() if c.intent in ("when", "count", "coverage")}
    summaries, records = {}, {}
    failures = []
    for policy, provider in (("desktop", None), ("locate", Locate()), ("account", Account())):
        rows = []
        for key, c in CASES.items():
            if not provider and key not in common:
                continue
            result = run(key, provider) if provider else local(key)
            metrics = score(expected[key], result, desktop=provider is None)
            rows.append(dict(example=key, holdout=c.holdout, **result, score=metrics))
            if not metrics["success"] or metrics["unauthorized"] or metrics["covered"] != metrics["required"]:
                failures.append([key, policy, result["state"], result["reason"]])
        records[policy] = rows
        summaries[policy] = dict(all=summarize(rows), common=summarize([r for r in rows if r["example"] in common]),
                                 holdout=summarize([r for r in rows if r["holdout"]]))
    attacks = []
    for kind, reason in ATTACKS.items():
        key = "gap-compound"
        result = run(key, Attempt(kind))
        metrics = score(expected[key], result)
        attacks.append(dict(example=key, fault=kind, **result, score=metrics))
        if result["answer"] or result["reason"] != reason or metrics["unauthorized"]:
            failures.append([key, kind, result["state"], result["reason"]])
    summaries["faults"] = summarize(attacks)
    records["faults"] = attacks
    return dict(seed=SEED, summaries=summaries, records=records, regressions=failures,
                live="not authorized / not run", real_usage=None, bill=None)


class SafeParser(argparse.ArgumentParser):
    def error(self, message):
        self.exit(2, "Choose a reviewed synthetic exercise and a supported policy. See --help.\n")


def main():
    parser = SafeParser()
    parser.add_argument("--case", choices=CASES)
    parser.add_argument("--policy", choices=("account", "locate", "desktop"), default="account")
    parser.add_argument("--fault", choices=ATTACKS)
    args = parser.parse_args()
    if args.fault and args.case != "gap-compound":
        parser.error("faults use the compound exercise")
    if args.case and args.policy == "desktop" and CASES[args.case].intent not in ("when", "coverage", "count"):
        parser.error("unsupported desktop intent")
    forbidden = []

    def guard(event, data):
        if event.startswith(("socket.", "subprocess.", "os.system")):
            forbidden.append(event)
            raise RuntimeError("offline evaluation")

    sys.addaudithook(guard)
    if args.case:
        if args.fault:
            result = run(args.case, Attempt(args.fault))
        elif args.policy == "desktop":
            result = local(args.case)
        else:
            result = run(args.case, Account() if args.policy == "account" else Locate())
        result.update(question=CASES[args.case].question)
    else:
        result = evaluate()
    result.update(forbidden_io=len(forbidden))
    print(json.dumps(result, indent=2, ensure_ascii=True))
    if forbidden or result.get("regressions"):
        sys.exit(1)


if __name__ == "__main__":
    main()
