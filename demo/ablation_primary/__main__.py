"""Offline unless the operator explicitly executes live-batch. No default live destination override."""

import argparse
from contextlib import closing
from decimal import Decimal, InvalidOperation
import json
from pathlib import Path
import sqlite3
from subprocess import SubprocessError
import sys
from tempfile import TemporaryDirectory

from demo.ablation.requests import digest, wire
from demo.ablation.prepare import blob
from demo.ablation_primary import executor, journal, plan as allocation
from demo.ablation_v2 import review, study


def materials(plan, db, coverage):
    summary = journal.account(db)
    if summary["pending"] and not summary["stop"]:
        raise ValueError("Reader packets open only at completion or a terminal safety stop")
    quarantined = {row[0] for row in db.execute("SELECT slot FROM calls WHERE issue IS NOT NULL")}
    eligible = [s for s in plan.slots if s["slot"] not in quarantined]
    results = study.report(plan.folder, {"slots": eligible}, db)
    # All 84 dispositions remain in the denominator, including a receipt of dubious identity.
    by_event_arm = {(r["group"], r["arm"]): r for r in results}
    dispositions = []
    for row in db.execute("SELECT event_group,arm,state,issue FROM calls ORDER BY ordinal"):
        result = by_event_arm.get((row["event_group"], row["arm"]), {})
        evaluation = result.get("evaluation", {})
        dispositions.append(
            dict(
                group=row["event_group"],
                arm=row["arm"],
                state=row["state"],
                issue=row["issue"],
                raw_available=bool(evaluation.get("raw")),
                contract=evaluation.get("contract"),
                errors=evaluation.get("errors"),
                manual_review=evaluation.get("manual_review"),
                fallback=evaluation.get("fallback"),
            )
        )
    selected = [r for r in results if coverage == "full" or r["group"] in plan.sampled]
    name = "readers-v2-primary-" + digest(wire(selected))[:12]
    root = plan.folder.parent
    if not (root / name).exists() and any(r.get("evaluation") for r in selected):
        # Publish only a complete edition; a crash cannot leave an official-looking partial kit.
        with TemporaryDirectory(dir=root) as tmp:
            stage = Path(tmp)
            (stage / "preview-v1/grader").mkdir(parents=True)
            for rel in ("preview-v1/local-inputs.json", "preview-v1/grader/answers.json"):
                (stage / rel).write_bytes(blob(root / rel))
            created = review.export(stage / "preview-v2", selected, allocation.RELEASE, "primary")
            review.grades(stage / created)
            try:
                (stage / created).rename(root / name)
            except OSError:
                if not (root / name).is_dir():
                    raise
    if (root / name).exists():
        if json.loads(blob(root / name / "operator/seal.json"))["study"] != allocation.RELEASE:
            raise ValueError("Reader edition belongs to another study")
        review.grades(root / name)
    else:
        name = None
    return dict(
        edition=name,
        coverage=coverage,
        automated_events=21,
        allocated_slots=allocation.REQUESTS,
        dispositions=dispositions,
        ledger=summary,
    )


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    for name in ("preview", "init-journal", "status", "live-batch", "kit"):
        p = sub.add_parser(name)
        p.add_argument("directory", type=Path)
        if name == "live-batch":
            p.add_argument("--batch", type=int, choices=range(1, 8), required=True)
            p.add_argument("--approve-manifest", required=True)
            p.add_argument("--max-total-requests", type=int, choices=[allocation.REQUESTS], required=True)
            p.add_argument("--max-total-usd", type=Decimal, required=True)
        if name == "kit":
            p.add_argument("--coverage", choices=("full", "stratified"), required=True)
    args = cli.parse_args(argv)
    try:
        plan = allocation.load(args.directory)
        if args.command == "preview":
            result = allocation.preview(plan)
        elif args.command == "live-batch":
            result = executor.live(
                plan, args.batch, args.approve_manifest, args.max_total_requests, args.max_total_usd
            )
        else:
            path = journal.location()
            if args.command == "init-journal":
                journal.initialize(path, plan)
            with closing(journal.connect(path, plan, readonly=True)) as db:
                db.execute("BEGIN")
                result = materials(plan, db, args.coverage) if args.command == "kit" else journal.account(db)
        print(json.dumps(result, indent=2, allow_nan=False))
        return 2 if args.command == "live-batch" and result["result"] != "batch_complete" else 0
    except (ValueError, InvalidOperation, sqlite3.Error, OSError, SubprocessError) as exc:
        # Only our own fixed ValueError messages are operator diagnostics; suppress filesystem/SQL details.
        print(
            json.dumps(
                {"result": "stopped", "reason": str(exc) if type(exc) is ValueError else type(exc).__name__}
            ),
            file=sys.stderr,
        )
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
