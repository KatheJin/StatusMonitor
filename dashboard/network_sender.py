"""BYOK setup and independent one-ticket sender. Web requests never supply credentials."""
import argparse
import asyncio
from contextlib import ExitStack
import getpass
import os
import re
import sqlite3
import subprocess
import sys
import time

import httpx

from dashboard import network_key
from dashboard.network_product import ProductJournal, SavedHistory, directories, prepare
from reporting.grounded import encoded
from reporting.host_monitor import writer_lock
from reporting.network_plan import publish
from reporting.openai_provider import _ResponsesHTTP
from reporting.provider import OutputRejection, ProviderFailure


async def consume(journal, history, ticket, credential, *, transport=None):
    simulated = isinstance(transport,httpx.MockTransport)
    if not re.fullmatch("[0-9a-f]{64}",ticket) or (not simulated and
            (os.name != "nt" or transport is not None or "CI" in os.environ or "GITHUB_ACTIONS" in os.environ)):
        raise ValueError("Sender disabled")
    with ExitStack() as stack:
        try:
            stack.enter_context(writer_lock(journal.root/"invoker"))
        except OSError:
            if journal.claim(ticket):
                journal.finish(ticket,"busy",dict(requests=0,reason="sender_busy"))
            return journal.get(ticket)["status"]
        if not journal.claim(ticket):
            return journal.get(ticket)["status"]
        approved = journal.get(ticket)["preview"]
        sender = _ResponsesHTTP(transport)
        receipt = dict(mode="mock" if simulated else "openai",model=approved["model"],requests=0,
                       input_tokens=None,output_tokens=None,estimated_usd=None,latency_ms=None,root_cause="unknown")
        try:
            preview, local, options = prepare(history, **approved["selection"])
            if preview != approved or preview["ticket"] != ticket or not preview["max_requests"]:
                raise ValueError("Stale approval")
        except (LookupError,ValueError,OSError,RuntimeError,sqlite3.Error):
            journal.finish(ticket,"changed",receipt | {"reason":"preview_changed"})
            return "changed"
        started = time.monotonic()
        try:
            reply = await sender._send(encoded(preview["body"]),preview["model"],preview["timeout_seconds"],credential=credential)
            receipt.update(requests=0 if simulated else sender.requests,input_tokens=reply.input_tokens,
                           output_tokens=reply.output_tokens,estimated_usd=reply.cost_usd,
                           latency_ms=round(1000*(time.monotonic()-started)),returned_model=reply.model)
            journal.finish(ticket,"in_flight",receipt)
            if reply.error or reply.model != preview["model"]:
                state = "fallback"
                receipt["reason"] = reply.error or "unexpected_model"
            else:
                plan = publish(reply.content,local,options)
                state = plan["state"]
                receipt.update(plan=plan, facts=local["bundle"]["facts"], references=local["local_refs"])
        except OutputRejection as exc:
            state = "fallback"
            receipt["reason"] = exc.code
        except ProviderFailure as exc:
            state = "uncertain" if sender.requests and exc.reason in {
                "timeout","transport_error","connect_failure","response_limit","envelope_invalid_json",
                "unsupported_encoding","response_envelope"} else "failed"
            receipt.update(requests=0 if simulated else sender.requests, reason=exc.reason,
                           latency_ms=round(1000*(time.monotonic()-started)))
        journal.finish(ticket,state,receipt)
        return state


def main():
    cli = argparse.ArgumentParser(description=__doc__)
    commands = cli.add_subparsers(dest="action",required=True)
    commands.add_parser("configure")
    commands.add_parser("forget")
    commands.add_parser("consume").add_argument("--ticket",required=True)
    args=cli.parse_args()
    if os.name != "nt" or "CI" in os.environ or "GITHUB_ACTIONS" in os.environ:
        cli.exit(2,"Windows operator session required.\n")
    journal_dir, secret_dir, history_dir = directories()
    try:
        if args.action=="configure":
            if not sys.stdin.isatty():
                cli.exit(2,"Use an interactive console with hidden input.\n")
            ProductJournal(journal_dir,create=not journal_dir.exists())
            network_key.save(secret_dir,getpass.getpass("OpenAI API key (hidden): "))
            print("BYOK configured for this Windows account. No network request made.")
        elif args.action=="forget":
            from dashboard.diagnostic_journal import private_root
            (private_root(secret_dir,allowed_files=network_key.FILES)/"openai.dpapi").unlink(missing_ok=True)
            print("Product credential removed.")
        else:
            state=asyncio.run(consume(ProductJournal(journal_dir),SavedHistory(history_dir),args.ticket,
                                      lambda:network_key.load(secret_dir)))
            print(state)
    except (ValueError,LookupError,RuntimeError,OSError,sqlite3.Error,subprocess.SubprocessError):
        cli.exit(2,"Product credential, history or approval unavailable. Check the private journal.\n")


if __name__ == "__main__":
    main()
