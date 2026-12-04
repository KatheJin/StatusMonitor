"""Generate an independent, read-only monitoring report."""
import argparse
import asyncio
from datetime import datetime
import json
import os
from pathlib import Path
import sqlite3
import sys

import psycopg

from reporting.evidence import Scope, collect
from reporting.provider import Config, MockProvider, assist
from reporting.report import build
from reporting.presentation import display, format_options, selected_format
from reporting.runtime import history, observation
from reporting.signals import read_capture
from reporting.host_history import default_path, read_history
from reporting.narrative import NarrativeMock, explain
from reporting.diagnostics import diagnostic


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--monitor",type=int)
    parser.add_argument("--revision",type=int)
    parser.add_argument("--start",help="Inclusive ISO 8601 timestamp with offset")
    parser.add_argument("--end",help="Exclusive ISO 8601 timestamp with offset")
    parser.add_argument("--synthetic-case",help="Frozen evaluation case; no database access")
    parser.add_argument("--read-report", type=Path, help="Render a trusted local report JSON without collecting or calling a provider")
    parser.add_argument("--provider",choices=("offline","mock","openai","preview"),default="offline")
    parser.add_argument("--model",help="OpenAI model ID; defaults to STATUSMONITOR_OPENAI_MODEL")
    parser.add_argument("--approve-transfer",help="Approval digest from the exact transfer preview")
    parser.add_argument("--max-requests",choices=(1,2),type=int,default=1)
    format_options(parser)
    parser.add_argument("--knowledge", action="store_true", help="Append local, reviewed runbook suggestions")
    parser.add_argument("--rag", action="store_true", help="Generate a knowledge-grounded differential; external mode is synthetic only")
    parser.add_argument("--prometheus",action="store_true",help="Read a fresh snapshot from loopback port 9090")
    parser.add_argument("--detector-state",choices=("running","stopped"),help="Optional operator observation")
    parser.add_argument("--detector-observed-at",help="Offset timestamp for the operator observation")
    parser.add_argument("--mock-provider",action="store_true")
    sources=parser.add_mutually_exclusive_group()
    sources.add_argument("--evidence-file", help="Local monitor-evidence-v1 capture")
    sources.add_argument("--host-history", help="Private local host archive (default: auto-discover)")
    sources.add_argument("--no-host-history", action="store_true", help="Skip local archive discovery")
    parser.add_argument("--route",choices=("unknown","local","external","isolated"),default="unknown",
                        help="Operator-verified route of this Monitor and revision")
    parser.add_argument("--path-adapter",help="Verified physical adapter pseudonym for this external route")
    parser.add_argument("--path-history",action="append",default=[],type=Path,help="Private, scope-bound network archive (up to two vantages)")
    parser.add_argument("--mock-explanation",action="store_true")
    args=parser.parse_args(argv)
    fmt=selected_format(args,parser)
    if args.path_history and (len(args.path_history)>2 or args.synthetic_case or args.read_report or
                              args.provider in {"preview","openai"}):
        parser.error("Path archives require a local monitoring report and at most two vantages.")
    if args.rag and (args.knowledge or args.provider=="offline" or
                     args.provider in {"openai","preview"} and not args.synthetic_case):
        parser.error("Use --rag with mock or an explicitly selected synthetic provider case.")
    if args.knowledge and args.provider in {"openai","preview"}:
        parser.error("Knowledge lookup is local only; choose offline or mock.")
    if args.read_report:
        if (args.provider != "offline" or any((args.monitor is not None, args.revision is not None,
                args.start, args.end, args.synthetic_case, args.prometheus, args.detector_state,
                args.detector_observed_at, args.mock_explanation, args.mock_provider, args.host_history,
                args.evidence_file, args.path_adapter, args.route != "unknown", args.approve_transfer, args.model))):
            parser.error("Saved reports can only be rendered locally.")
        try:
            with args.read_report.open("rb") as handle:
                raw = handle.read(16*1024*1024+1)
            if len(raw) > 16*1024*1024:
                raise ValueError()
            record = json.loads(raw.decode("utf-8-sig"))
            if record.get("version") != "monitor-report-v1":
                raise ValueError()
            record.pop("knowledge",None)  # Resolve current reviews and revocations on explicit lookup.
            display(record, fmt, args.output, lang=args.lang, with_knowledge=args.knowledge)
        except (OSError, ValueError, TypeError, KeyError, IndexError, AttributeError, RecursionError):
            parser.exit(2, "Cannot render this local report. Check its version, size and destination.\n")
        return 0
    if args.provider=="preview" and (args.output or args.format=="markdown"):
        parser.error("Transfer previews are JSON only.")
    if args.provider!="offline" and (args.mock_provider or args.mock_explanation):
        parser.error("Choose one provider interface.")
    if args.approve_transfer and args.provider!="openai":
        parser.error("Transfer approval requires the openai provider.")
    if args.provider in {"openai","preview"} and not (args.model or os.getenv("STATUSMONITOR_OPENAI_MODEL")):
        parser.error("Supply the model ID.")
    if args.synthetic_case and any((args.monitor is not None,args.revision is not None,args.start,args.end,
             args.prometheus,args.evidence_file,args.host_history,args.detector_state,args.detector_observed_at,args.path_adapter,args.route!="unknown")):
        parser.error("Synthetic cases cannot be combined with monitoring sources.")
    if not args.synthetic_case and not all((args.monitor,args.revision,args.start,args.end)):
        parser.error("Supply a complete monitoring scope or a synthetic case.")
    try:
        if args.synthetic_case:
            from reporting.evaluation import synthetic
            report=synthetic(args.synthetic_case)
            source=["synthetic","diagnostics-eval-v1",args.synthetic_case]
        else:
            report=monitor_report(args)
            source=["monitor",args.monitor,args.revision,report["scope"]["start"],report["scope"]["end"]]
        if args.mock_provider:
            report=asyncio.run(assist(report,MockProvider(),Config("local-mock")))
        else:
            report["provider"]={"status":"offline","attempts":0}
        if args.mock_explanation:
            report=asyncio.run(explain(report,NarrativeMock(),Config("local-mock")))
        if args.provider!="offline":
            model="local-mock" if args.provider=="mock" else args.model or os.getenv("STATUSMONITOR_OPENAI_MODEL")
            report=asyncio.run(diagnostic(report,args.provider,model,source,args.max_requests,args.approve_transfer,
                                          with_rag=args.rag))
        else:
            legacy=report.get("explanation_provider",report["provider"])
            fallback=any(m.get("status")=="deterministic_fallback" for m in (legacy,report["provider"]))
            report["diagnostic_run"]=dict(mode="legacy_mock" if args.mock_provider or args.mock_explanation else "offline",
                model=legacy.get("model"),prompt_version=legacy.get("prompt_version"),evidence_version=None,
                validation="not_applicable" if legacy["status"]=="offline" else legacy["status"],
                fallback=fallback,real_llm_report=False,external_requests=0)
            report["diagnostic_run"]["origin"]=source[0]
            if args.synthetic_case:
                report["diagnostic_run"]["case"]=args.synthetic_case
    except (ValueError,OverflowError,psycopg.Error) as exc:
        category="database_error" if isinstance(exc,psycopg.Error) else "invalid_scope_or_unsupported_data"
        print(json.dumps(dict(status="incomplete",reason=category)))
        return 2
    try:
        display(report,"json" if args.provider=="preview" else fmt,args.output,lang=args.lang,with_knowledge=args.knowledge)
    except OSError:
        parser.exit(2,"Report output unavailable. Choose a new writable private file.\n")
    return 3 if args.provider in {"mock","openai"} and report["diagnostic_run"]["fallback"] else 0


def monitor_report(args):
    scope=Scope(args.monitor,args.revision,datetime.fromisoformat(args.start),datetime.fromisoformat(args.end))
    evidence=collect(scope)
    at=datetime.fromisoformat(evidence["scope"]["snapshot_at"])
    runtime=observation(at,args.prometheus,args.detector_state,
                        datetime.fromisoformat(args.detector_observed_at) if args.detector_observed_at else None)
    signals=[]
    capture_status="not_requested"
    archive=None
    if args.evidence_file:
        try:
            signals=read_capture(args.evidence_file)
            capture_status="loaded"
        except (OSError,ValueError,RecursionError):
            capture_status="invalid_or_unavailable"
    elif not args.no_host_history:
        path=args.host_history or default_path()
        if path is not None:
            try:
                signals,archive=read_history(path,evidence)
            except (OSError,sqlite3.Error,ValueError,OverflowError,RecursionError):
                archive={"status":"invalid_or_unavailable"}
            capture_status=archive["status"]
    if args.prometheus:
        retained,runtime["historical_scrapes"]=history(evidence)
        signals.extend(retained)
    paths=[]
    for archive_path in args.path_history:
        from reporting.path_history import read_paths
        try:
            samples, details=read_paths(archive_path,evidence)
            if any(p.get("vantage")==details["vantage"] for p in paths):
                raise ValueError("Duplicate vantage.")
            signals.extend(samples)
            paths.append(details)
        except (OSError,sqlite3.Error,TypeError,KeyError,ValueError,OverflowError,IndexError,RecursionError):
            paths.append({"version":"network-path-v1","status":"unavailable_or_scope_mismatch"})
    report=build(evidence,runtime,signals,args.route,args.path_adapter,capture_status)
    if archive is not None:
        report["correlation"]["host_archive"]=archive
    if paths:
        from reporting.path_history import comparisons
        report["correlation"]["path_archives"]=paths
        report["correlation"]["path_comparisons"]=comparisons(paths)
    return report


if __name__=="__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
