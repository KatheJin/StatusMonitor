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
from reporting.runtime import history, observation
from reporting.signals import read_capture
from reporting.narrative import NarrativeMock, explain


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
    parser.add_argument("--evidence-file", help="Local monitor-evidence-v1 capture")
    parser.add_argument("--route",choices=("unknown","local","external","isolated"),default="unknown",
                        help="Operator-verified route of this Monitor and revision")
    parser.add_argument("--path-adapter",help="Verified physical adapter pseudonym for this external route")
    parser.add_argument("--mock-explanation",action="store_true")
    args=parser.parse_args(argv)
    try:
        scope=Scope(args.monitor,args.revision,datetime.fromisoformat(args.start),datetime.fromisoformat(args.end))
        evidence=collect(scope)
        at=datetime.fromisoformat(evidence["scope"]["snapshot_at"])
        runtime=observation(at,args.prometheus,args.detector_state,
                            datetime.fromisoformat(args.detector_observed_at) if args.detector_observed_at else None)
        signals=[]
        capture_status="not_requested"
        if args.evidence_file:
            try:
                signals=read_capture(args.evidence_file)
                capture_status="loaded"
            except (OSError,ValueError,RecursionError):
                capture_status="invalid_or_unavailable"
        if args.prometheus:
            retained,runtime["historical_scrapes"]=history(evidence)
            signals.extend(retained)
        report=build(evidence,runtime,signals,args.route,args.path_adapter,capture_status)
        if args.mock_provider:
            report=asyncio.run(assist(report,MockProvider(),Config("local-mock")))
        else:
            report["provider"]={"status":"offline","attempts":0}
        if args.mock_explanation:
            report=asyncio.run(explain(report,NarrativeMock(),Config("local-mock")))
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
