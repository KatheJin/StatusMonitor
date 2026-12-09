"""Preview and evaluate frozen synthetic cases with a durable, bounded request ledger."""
import argparse
import asyncio
from collections import Counter
from contextlib import closing
from hashlib import sha256
import hmac
import json
import math
import os
from pathlib import Path
import sqlite3
import sys

from reporting.diagnostics import diagnostic
from reporting import rag
from reporting.evaluation import FIXTURE, dataset, metrics, score, synthetic
from reporting.grounded import VERSION, encoded
from reporting.investigation import OUTPUT_CONTRACT, PROMPT
from reporting.presentation import display, format_options, selected_format


async def preview(model, mode, budget, exclude, include=(), *, with_rag=False):
    suite = dataset()
    ids = [case["id"] for case in suite["cases"]]
    if (set(exclude) | set(include)) - set(ids) or (include and exclude) or len(set(include)) != len(include):
        raise ValueError("Invalid case selection.")
    cases = [key for key in ids if key not in exclude and (not include or key in include)]
    if not 1 <= budget <= len(cases):
        raise ValueError("Budget outside selected scope.")
    requests = {}
    for key in cases:
        source = ["synthetic", suite["version"], key]
        requests[key] = await diagnostic(synthetic(key), "preview", model, source, 1, with_rag=with_rag)
    contract = {
        "version": "synthetic-batch-v2", "mode": mode, "model": model,
        "prompt_version": PROMPT, "output_contract_version": OUTPUT_CONTRACT, "evidence_version": VERSION,
        "suite": suite["version"], "budget": budget, "held_out": suite["held_out"],
        "fixture": sha256(FIXTURE.read_bytes().replace(b"\r\n", b"\n")).hexdigest(),
        "oracle": sha256(FIXTURE.with_name("diagnostic-oracles-v1.json").read_bytes()
                         .replace(b"\r\n", b"\n")).hexdigest(),
        "cases": [[key, item["approval_sha256"]] for key, item in requests.items()],
    }
    if with_rag:
        contract.update(with_rag=True,prompt_version=rag.PROMPT,output_contract_version=rag.OUTPUT_CONTRACT)
    return dict(contract=contract, approval_sha256=sha256(encoded(contract)).hexdigest(),
                requests=requests, external_requests=0)


def journal(path, *, readonly=False, new=False):
    path = Path(path).resolve()
    if path.is_relative_to(Path(__file__).resolve().parents[1]):
        raise ValueError("Choose a private journal outside the checkout.")
    if new:
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("xb"):
            pass
    access = "ro" if readonly else "rw"
    db = sqlite3.connect(path.as_uri() + "?mode="+access, uri=True, isolation_level="IMMEDIATE")
    if not readonly:
        db.execute("PRAGMA synchronous=FULL")
    return db


def initialize(db, plan):
    with db:
        db.execute("BEGIN IMMEDIATE")
        tables = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if not tables:
            db.execute("CREATE TABLE batch(contract TEXT NOT NULL, digest TEXT NOT NULL)")
            db.execute("CREATE TABLE cases(id TEXT PRIMARY KEY, result TEXT, counts TEXT, outcome TEXT NOT NULL)")
            db.execute("INSERT INTO batch VALUES (?,?)",
                       (json.dumps(plan["contract"]), plan["approval_sha256"]))
        elif tables != {"batch", "cases"} or db.execute("SELECT contract,digest FROM batch").fetchall() != [
                (json.dumps(plan["contract"]), plan["approval_sha256"])]:
            raise ValueError("Journal does not match this preview.")


def reserve(db, case, budget):
    # Commit before the first possible network write. An unreceipted reservation stays spent.
    with db:
        db.execute("BEGIN IMMEDIATE")
        return insert_reservation(db, case, budget)


def insert_reservation(db, case, budget, *, intent=None):
    """Insert within the caller's reservation transaction, after any monetary checks."""
    if not db.in_transaction:
        raise ValueError("A reservation transaction is required.")
    return bool(db.execute(
        "INSERT INTO cases(id,outcome,result) SELECT ?, 'unconfirmed', ? "
        "WHERE (SELECT count(*) FROM cases) < ? ON CONFLICT(id) DO NOTHING",
        (case, None if intent is None else json.dumps(intent, allow_nan=False), budget)).rowcount)


def authorize(plan, approval, limit):
    mode = plan["contract"]["mode"]
    if mode not in {"mock", "openai"} or (limit is not None and limit < 1):
        raise ValueError("Invalid run configuration.")
    if mode == "openai" and ("CI" in os.environ or "GITHUB_ACTIONS" in os.environ or
                             not hmac.compare_digest(approval or "", plan["approval_sha256"])):
        raise ValueError("Live run disabled or transfer not approved.")


async def execute(db, plan, approval, limit=None, *, invoke=diagnostic):
    contract = plan["contract"]
    mode = contract["mode"]
    authorize(plan, approval, limit)
    initialize(db, plan)
    n = 0
    by_id = {c["id"]: c for c in dataset()["cases"]}
    for case, digest in contract["cases"]:
        if limit is not None and n >= limit:
            break
        if not reserve(db, case, contract["budget"]):
            continue
        n += 1
        result = await invoke(synthetic(case), mode, contract["model"],
                              ["synthetic", contract["suite"], case], 1, digest,
                              **({"with_rag":True} if contract.get("with_rag") else {}))
        run = result["diagnostic_run"]
        outcome = "fallback" if run["fallback"] else "validated"
        try:
            graded = json.dumps(score(by_id[case], result, mode))
        except (KeyError, TypeError, ValueError, IndexError):
            # Keep the original provider receipt even when the local grader cannot evaluate it.
            graded = None
            outcome = "evaluation_error"
        with db:
            db.execute("UPDATE cases SET outcome=?, result=?, counts=? WHERE id=?",
                       (outcome, json.dumps(result, allow_nan=False), graded, case))
        if outcome == "evaluation_error" or run.get("reason") in {"authentication", "permission_denied", "key_unavailable",
                                 "quota_exhausted", "model_unavailable", "rate_limit"}:
            break
    return summary(db)


def summary(db):
    contract, digest = db.execute("SELECT contract,digest FROM batch").fetchone()
    contract = json.loads(contract)
    if sha256(encoded(contract)).hexdigest() != digest:
        raise ValueError("Journal manifest mismatch.")
    records = {k: (state, json.loads(raw) if raw else None, json.loads(grade) if grade else None)
               for k, state, raw, grade in db.execute("SELECT id,outcome,result,counts FROM cases")}
    counts, held = Counter(), Counter()
    items, delays = [], []
    usage = {"input_tokens": [], "output_tokens": [], "known_cost_usd": []}
    contracts = Counter()
    known_requests = 0
    unknown = 0
    for key, _ in contract["cases"]:
        state, result, graded = records.get(key, ("pending", None, None))
        item = {"case": key, "state": state}
        if result is not None:
            if graded is not None:
                graded = Counter(graded)
                counts.update(graded)
                if key in contract["held_out"]:
                    held.update(graded)
            run = result["diagnostic_run"]
            if run.get("raw_contract_pass") is not None:
                contracts["assessed"] += 1
                contracts["raw_schema_pass"] += int(run.get("raw_schema_valid") is True)
                contracts["raw_pass"] += int(run["raw_contract_pass"])
                contracts["normalized_pass"] += int(run["normalized_contract_pass"])
                contracts["repaired_pass"] += int(run["normalized_contract_pass"] and not run["raw_contract_pass"])
                item["contract"] = {k:run.get(k) for k in ("raw_schema_valid","raw_contract_pass",
                                                           "normalized_contract_pass","repairs")}
            diagnosis = result.get("grounded_diagnosis", {})
            if not run["fallback"] and "plan" in diagnosis:
                contracts["published_plans"] += 1
                plans = diagnosis["plan"]["investigations"]
                branches = [row for row in diagnosis.get("differential", {}).get("rows", []) if row["next"]]
                contracts["with_conditional_investigation"] += int(bool(plans or branches))
                contracts["with_same_event_contrast"] += int(any(row.get("compare_with","none") != "none"
                    for row in plans) or any(row["first"]["hypothesis"] != row["next"]["hypothesis"] for row in branches))
            receipt = result.get("diagnostic_provider", {})
            item.update(reason=run.get("reason"), quality=metrics(graded) if graded is not None else None,
                        external_requests=run["external_requests"], usage=receipt.get("usage"))
            known_requests += run["external_requests"]
            if run["external_requests"]:
                delays.extend(receipt.get("attempt_latency_ms", []))
                for field in usage:
                    usage[field].append(receipt.get("usage", {}).get(field))
        elif state == "unconfirmed":
            unknown += 1
        items.append(item)
    ambiguous = unknown if contract["mode"] == "openai" else 0
    def total(values):
        return None if ambiguous or None in values else sum(values)
    delays.sort()
    prompts = {row[1]["diagnostic_run"].get("prompt_version") for row in records.values() if row[1]}
    return dict(mode=contract["mode"], model=contract["model"], cases=items,
                prompt_version=contract.get("prompt_version") or (prompts.pop() if len(prompts)==1 else None),
                output_contract_version=contract.get("output_contract_version"),
                failure_counts=dict(Counter(i["reason"] for i in items if i.get("reason"))),
                budget=contract["budget"], reserved=len(records), unconfirmed=unknown,
                completed=sum(v[1] is not None for v in records.values()),
                selected=len(items), quality=metrics(counts), held_out=metrics(held),
                contract_assessment=dict(contracts),
                published_fact_errors=counts["published"]-counts["consistent"],
                confirmed_external_requests=known_requests, possible_additional_requests=ambiguous,
                usage={k: total(v) for k, v in usage.items()},
                known_cost_subtotal_usd=sum(v for v in usage["known_cost_usd"] if v is not None),
                api_latency_ms={k: delays[math.ceil(len(delays)*q)-1] if delays else None
                                for k, q in (("p50", .5), ("p95", .95))})


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action", required=True)
    for action in ("preview", "run", "summary", "show"):
        sub = actions.add_parser(action)
        if action != "preview":
            sub.add_argument("--journal", required=True, type=Path)
        if action in ("preview", "run"):
            sub.add_argument("--mode", choices=("mock", "openai"), default="mock")
            sub.add_argument("--model", required=True)
            sub.add_argument("--rag",action="store_true",help="Use the knowledge differential contract")
            sub.add_argument("--budget", required=True, type=int)
            selection = sub.add_mutually_exclusive_group()
            selection.add_argument("--exclude", action="append", default=[])
            selection.add_argument("--include", action="append", default=[], help="Select one frozen case (repeatable)")
        if action == "run":
            sub.add_argument("--new", action="store_true", help="Create a new journal exclusively; omit on resume")
            sub.add_argument("--approve-transfer")
            sub.add_argument("--limit-this-run", type=int)
        if action in ("summary", "show", "run"):
            format_options(sub)
        if action == "show":
            sub.add_argument("--case", required=True)
            sub.add_argument("--knowledge",action="store_true",help="Resolve local runbooks without changing the journal")
    args = parser.parse_args(argv)
    try:
        if args.action == "run":
            fmt = selected_format(args,parser) if args.format or args.output else "json"
        if args.action == "show":
            fmt = selected_format(args,parser)
            with closing(journal(args.journal, readonly=True)) as db:
                row = db.execute("SELECT outcome,result FROM cases WHERE id=?", (args.case,)).fetchone()
                if not row:
                    raise ValueError("Case has no reservation.")
                result = {"case": args.case, "state": row[0], "report": json.loads(row[1]) if row[1] else None}
            display(result,fmt,args.output,kind="case",lang=args.lang,with_knowledge=args.knowledge)
            return 0
        elif args.action == "summary":
            fmt = selected_format(args,parser)
            with closing(journal(args.journal, readonly=True)) as db:
                result = summary(db)
            display(result,fmt,args.output,kind="batch",lang=args.lang)
        else:
            plan = asyncio.run(preview(args.model, args.mode, args.budget, args.exclude, args.include,with_rag=args.rag))
            if args.action == "preview":
                result = plan
            else:
                authorize(plan,args.approve_transfer,args.limit_this_run)
                with closing(journal(args.journal, new=args.new)) as db:
                    result = asyncio.run(execute(db, plan, args.approve_transfer, args.limit_this_run))
                display(result,fmt,args.output,kind="batch",lang=args.lang)
    except (OSError, ValueError, sqlite3.Error, KeyError, TypeError, RuntimeError):
        parser.exit(2, "Batch incomplete. Check the scope, approval and private journal. Resume with the same journal.\n")
    if args.action == "preview":
        print(json.dumps(result, ensure_ascii=True, allow_nan=False))
    if args.action in ("summary", "run") and any(c["state"] != "validated" for c in result["cases"]):
        return 3
    return 0


if __name__ == "__main__":
    if not sys.stdout.isatty():
        sys.stdout.reconfigure(encoding="utf-8")
    sys.exit(main())
