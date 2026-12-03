"""Generate an independent, read-only monitoring report."""
import argparse
import asyncio
from datetime import datetime
import json
import sys

import psycopg

from reporting.evidence import Scope, collect
from reporting.provider import Config, MockProvider, assist
from reporting.report import build, render
from reporting.runtime import observation


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monitor",type=int,required=True)
    parser.add_argument("--revision",type=int,required=True)
    parser.add_argument("--start",required=True,help="Inclusive ISO 8601 timestamp with offset")
    parser.add_argument("--end",required=True,help="Exclusive ISO 8601 timestamp with offset")
    parser.add_argument("--format",choices=("text","json"),default="text")
    parser.add_argument("--prometheus",action="store_true",help="Read a fresh snapshot from loopback port 9090")
    parser.add_argument("--detector-state",choices=("running","stopped"),help="Optional operator observation")
    parser.add_argument("--detector-observed-at",help="Offset timestamp for the operator observation")
    parser.add_argument("--mock-provider",action="store_true")
    args=parser.parse_args(argv)
    try:
        scope=Scope(args.monitor,args.revision,datetime.fromisoformat(args.start),datetime.fromisoformat(args.end))
        evidence=collect(scope)
        at=datetime.fromisoformat(evidence["scope"]["snapshot_at"])
        runtime=observation(at,args.prometheus,args.detector_state,
                            datetime.fromisoformat(args.detector_observed_at) if args.detector_observed_at else None)
        report=build(evidence,runtime)
        if args.mock_provider:
            report=asyncio.run(assist(report,MockProvider(),Config("local-mock")))
        else:
            report["provider"]={"status":"offline","attempts":0}
    except (ValueError,OverflowError,psycopg.Error) as exc:
        category="database_error" if isinstance(exc,psycopg.Error) else "invalid_scope_or_unsupported_data"
        print(json.dumps(dict(status="incomplete",reason=category)))
        return 2
    print(json.dumps(report,ensure_ascii=True,allow_nan=False) if args.format=="json" else render(report))
    return 0


if __name__=="__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
