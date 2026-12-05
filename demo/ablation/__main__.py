"""Preparation commands never read a key. Live is a distinct, digest-bound, offline-by-default operation."""
import argparse
from contextlib import closing
from decimal import Decimal
import json
from pathlib import Path

from demo.ablation.journal import connect, dispatch, initialize, location, pending_status, verify_slots
from demo.ablation.prepare import budget, prepare, sealed
from demo.ablation.readers import kit, outcome_summary, records, summarize


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest="action",required=True)
    for action in ("prepare","preview","init-journal","status","kit","live"):
        cmd=sub.add_parser(action)
        cmd.add_argument("directory",type=Path)
        if action=="kit":
            cmd.add_argument("--edition",required=True,choices=("preflight","after-pilot","after-study"))
        if action=="live":
            cmd.add_argument("--approve-manifest",required=True)
            cmd.add_argument("--max-total-requests",type=int,required=True)
            cmd.add_argument("--max-total-usd",type=Decimal,required=True)
    sub.add_parser("readers").add_argument("edition_directory",type=Path)
    args=parser.parse_args(argv)
    if args.action=="readers":
        report=summarize(args.edition_directory)
    elif args.action=="prepare":
        plan,sha=prepare(args.directory)
        report={"preview_sha256":sha,**plan}
    elif args.action=="live":
        report=dispatch(args.directory,args.approve_manifest,args.max_total_requests,args.max_total_usd)
    else:
        dest,manifest,seal=sealed(args.directory)
        if args.action=="preview":
            report={"approved_artifact_sha256":seal,**budget(manifest)}
        else:
            directory=location()
            if args.action=="init-journal":
                initialize(directory,manifest,seal)
            with closing(connect(directory,seal)) as db:
                verify_slots(db,manifest)
                if args.action=="kit":
                    rows={r["slot"]:dict(r) for r in db.execute("SELECT * FROM calls")}
                    report=kit(dest,manifest,rows,dest.parent/("readers-"+args.edition),seal)
                elif args.action=="status":
                    rows={r["slot"]:dict(r) for r in db.execute("SELECT * FROM calls")}
                    _,outputs=records(dest,manifest,rows)
                    report={**pending_status(db),"by_method":outcome_summary(manifest,rows,outputs)}
                else:
                    report=pending_status(db)
    print(json.dumps(report,indent=2,allow_nan=False))


if __name__=="__main__":
    main()
