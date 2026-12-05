"""One-shot operator process. The dashboard never imports or starts the invoker."""
import argparse
import asyncio
import hmac
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess

import httpx
from dashboard.diagnostic_evidence import Changed, LANGUAGES, MODEL, Selection, prepare
from dashboard.diagnostic_journal import Journal
from dashboard.live import Live
from reporting import grounded, rag
from reporting.host_monitor import writer_lock
from reporting.knowledge import enrich, knowledge_section
from reporting.openai_provider import _ResponsesHTTP
from reporting.presentation import format_view
from reporting.provider import Config, OutputRejection, ProviderFailure, assist
from reporting.views import project


class _SingleCall(_ResponsesHTTP):
    def __init__(self, live, prepared, ticket, transport):
        super().__init__(transport)
        self.live = live
        self.prepared = prepared
        self.ticket = ticket

    async def complete(self, payload, config):
        p = self.prepared
        if (self.requests or config.model != p.preview["model"] or payload != grounded.encoded(p.packet.data)
                or not hmac.compare_digest(self.ticket, p.preview["ticket"])):
            raise ProviderFailure("transfer_not_approved")
        snap = self.live.current().snapshot
        if (snap.identity != self.prepared.identity or
                self.live.freshness(snap)["refresh_result"] != "published"):
            raise ProviderFailure("preview_changed")
        return await self._send(p.body, config.model, config.timeout)


async def invoke(live, journal, ticket, model, *, allow_external=False, transport=None, wait_seconds=0):
    simulated = isinstance(transport, httpx.MockTransport)
    if not simulated and (not allow_external or transport is not None or "CI" in os.environ or "GITHUB_ACTIONS" in os.environ):
        raise ValueError("External calls disabled.")
    if not re.fullmatch("[0-9a-f]{64}", ticket) or not 0 <= wait_seconds <= 120:
        raise ValueError("Invalid ticket.")
    with writer_lock(journal.root/"invoker"):
        deadline = asyncio.get_running_loop().time() + wait_seconds
        while True:
            try:
                row = journal.get(ticket)
                break
            except LookupError:
                remaining = deadline - asyncio.get_running_loop().time()
                if remaining <= 0:
                    return "not_approved"
                await asyncio.sleep(min(.5, remaining))
        if row["status"] != "approved" or not journal.claim(ticket):
            return journal.get(ticket)["status"]
        try:
            p = prepare(live, Selection(**row["preview"]["selection"]), model)
            if not p.body or p.preview != row["preview"] or not hmac.compare_digest(p.preview["ticket"], ticket):
                raise Changed("Approval changed.")
        except (ValueError, LookupError, OSError, RuntimeError, sqlite3.Error):
            journal.finish(ticket,"changed",dict(requests=0,reason="preview_changed"))
            return "changed"

        sender = _SingleCall(live, p, ticket, transport)

        def validate(target, answer):
            if rag.retrieve(p.packet.data).choices != p.context.choices:
                raise OutputRejection("knowledge_changed","output.differentials")
            target["grounded_diagnosis"], _ = rag.validate(p.packet, answer, p.context)

        result = await assist(p.report,sender,Config(model,25,0),
            make_request=lambda _:grounded.encoded(p.packet.data),apply_answer=validate,
            version=rag.PROMPT,status="validated",metadata="receipt",input_limit=grounded.INPUT_LIMIT,
            output_limit=grounded.OUTPUT_LIMIT,retry_timeout=False)
        receipt = result.pop("receipt")
        valid = receipt["status"] == "validated"
        reason = receipt.get("reason")
        state = "simulated" if simulated else "validated"
        if not valid:
            state = "fallback" if receipt.get("returned_model") else "failed"
            if reason == "preview_changed":
                state = "changed"
            if sender.requests and reason in {"timeout","timeout_or_connection_failure","transport_error",
                    "provider_unavailable","envelope_invalid_json","response_limit","unsupported_encoding"}:
                state = "uncertain"
        elif not result["grounded_diagnosis"]["differential"]["rows"]:
            state = "abstained"
        real = not simulated and sender.requests > 0
        result["diagnostic_run"] = dict(origin="monitor",mode="mock" if simulated else "openai",model=model,
            validation="passed" if valid else "failed_or_unavailable",fallback=not valid,
            real_llm_report=real and valid,external_requests=int(real),reason=reason,
            prompt_version=rag.PROMPT,output_contract_version=rag.OUTPUT_CONTRACT)
        result["diagnostic_provider"] = receipt
        record = dict(run=result["diagnostic_run"], receipt=receipt, requests=int(real),
                      simulated=simulated, invoice_usd=None)
        # A rendering error or crash cannot erase a receipt already obtained.
        journal.finish(ticket, "in_flight", record)
        try:
            record.update(views=localized_views(result), diagnosis=result.get("grounded_diagnosis"),
                          evidence=p.packet.data, local_references=p.packet.local_refs,
                          knowledge=p.preview["knowledge"])
            journal.finish(ticket, state, record)
        except (ValueError, LookupError, TypeError, OSError):
            record.pop("views", None)
            journal.finish(ticket, "failed", {k:record[k] for k in
                ("receipt","requests","simulated","invoice_usd")} | {"reason":"render_unavailable"})
            return "failed"
        return state


def localized_views(result):
    knowledge = enrich(result)
    views = {}
    for lang in LANGUAGES:
        view = project(result, lang)
        event = result["correlation"]["timeline"][0]["anchor"]
        scope_note = {"zh-CN": f"本次分析事件为 {event}。汇总指标覆盖所选时间范围。",
                      "ja-JP": f"分析対象は {event} です。集計値の対象は選択した期間全体です。",
                      "en-US": f"This investigation covers {event}. Aggregates describe the selected period."}
        view["introduction"].append(scope_note[lang])
        view["sections"].append(knowledge_section(knowledge, lang))
        views[lang] = dict(view=view, markdown=format_view(view, True))
    return views


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="action",required=True)
    sub.add_parser("init").add_argument("--journal",type=Path,required=True)
    preview = sub.add_parser("preview")
    execute = sub.add_parser("run")
    for cmd in (preview,execute):
        cmd.add_argument("--production-dir",type=Path,required=True)
        cmd.add_argument("--model",default=MODEL)
    for key in ("start","end","as-of","event"):
        preview.add_argument("--"+key,required=True)
    execute.add_argument("--journal",type=Path,required=True)
    execute.add_argument("--ticket",required=True)
    execute.add_argument("--wait-seconds",type=int,default=0,metavar="0..120",
                         help="Wait for approval of this exact ticket, then exit after one attempt.")
    execute.add_argument("--allow-external",action="store_true",required=True)
    args = parser.parse_args()
    try:
        if args.action == "init":
            Journal(args.journal, create=True)
        elif args.action == "preview":
            item = Selection(9,1,args.start,args.end,args.as_of,args.event)
            print(json.dumps(prepare(Live(args.production_dir),item,args.model).preview,ensure_ascii=True))
        else:
            outcome = asyncio.run(invoke(Live(args.production_dir),Journal(args.journal),args.ticket,
                                         args.model,allow_external=args.allow_external,wait_seconds=args.wait_seconds))
            print(outcome)
            return 0 if outcome in {"validated","abstained"} else 1
    except (ValueError,LookupError,OSError,RuntimeError,sqlite3.Error,subprocess.SubprocessError):
        parser.exit(2,"Unavailable or unapproved. Inspect the local journal before any new approval.\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
