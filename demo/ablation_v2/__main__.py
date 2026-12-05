"""Offline by default. Only live-pilot can contact the fixed provider for four engineering slots."""

import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path

from demo.ablation_v2 import protocol, study
from demo.ablation_v2.review import export, grades


def main(argv=None):
    cli = argparse.ArgumentParser(description=__doc__)
    sub = cli.add_subparsers(dest="command", required=True)
    for name in ("prepare", "preview", "init-journal", "status", "review-v1", "live-pilot", "kit"):
        cmd = sub.add_parser(name)
        cmd.add_argument("directory", type=Path)
        if name == "live-pilot":
            cmd.add_argument("--approve-manifest", required=True)
            cmd.add_argument("--max-total-requests", required=True, type=int, choices=[4])
            cmd.add_argument("--max-total-usd", required=True, type=Decimal)
        if name == "kit":
            cmd.add_argument("--cohort", required=True, choices=("pilot", "primary"))
    sub.add_parser("readers").add_argument("directory", type=Path)
    args = cli.parse_args(argv)
    root = args.directory
    if args.command == "readers":
        result = grades(root)
    elif args.command == "prepare":
        result = {"manifest_sha256": protocol.prepare(root)}
    elif args.command == "live-pilot":
        result = {
            "result": study.live(root, args.approve_manifest, args.max_total_requests, args.max_total_usd)
        }
    else:
        folder, m, seal = protocol.sealed(root)
        if args.command == "preview":
            result = {
                "manifest_sha256": seal,
                "model": m["model"],
                "output_cap": m["output_cap"],
                "budget": protocol.budget(m),
            }
        elif args.command == "review-v1":
            result = study.pilot_review(root, m)
        else:
            path = study.location()
            if args.command == "init-journal":
                study.initialize(path, m, seal)
            with closing(study.connect(path, m, seal, readonly=True)) as db:
                rows = study.report(folder, m, db)
            result = (
                {"edition": export(folder, rows, seal, args.cohort)}
                if args.command == "kit"
                else study.status(rows)
            )
    print(json.dumps(result, indent=2, allow_nan=False))
    if args.command == "live-pilot" and result["result"] != "pilot_complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()
