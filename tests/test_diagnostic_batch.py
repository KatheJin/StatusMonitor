import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3

import pytest

from reporting import batch
from reporting.diagnostics import diagnostic


MODEL = "gpt-5.4-mini-2026-03-17"


def plan(mode="mock", budget=15, excluded=()):
    return asyncio.run(batch.preview(MODEL, mode, budget, excluded))


def test_manifest_and_saved_results_resume(tmp_path):
    preview = plan()
    assert list(preview["requests"]) == [case["id"] for case in batch.dataset()["cases"]]
    assert all(p["external_requests"] == 0 and p["max_requests"] == 1 and p["body"]["store"] is False
               for p in preview["requests"].values())
    path = tmp_path / "mock.db"
    with closing(batch.journal(path, new=True)) as db:
        first = asyncio.run(batch.execute(db, preview, None, limit=3))
        assert first["reserved"] == first["completed"] == 3
    with pytest.raises(FileExistsError):
        batch.journal(path, new=True)
    with closing(batch.journal(path)) as db:
        complete = asyncio.run(batch.execute(db, preview, None))
        assert complete["selected"] == complete["reserved"] == complete["completed"] == 15
        assert complete["quality"]["fact_consistency"] == complete["quality"]["reference_accuracy"] == 1
        assert complete["quality"]["unsupported_claim_rate"] == complete["quality"]["fallback_rate"] == 0
        assert complete["held_out"]["counts"]["published"] == 3
        assert complete["confirmed_external_requests"] == 0 and complete["api_latency_ms"]["p95"] is None
        assert asyncio.run(batch.execute(db, preview, None)) == complete
        stored, = db.execute("SELECT result FROM cases WHERE id='mixed-path'").fetchone()
        assert json.loads(stored)["grounded_diagnosis"]
        with pytest.raises(ValueError):
            asyncio.run(batch.execute(db, plan(budget=14, excluded=["mixed-path"]), None))
    assert plan("openai")["approval_sha256"] != preview["approval_sha256"]


def test_interruption_cannot_repeat_even_with_concurrent_reservers(tmp_path):
    path = tmp_path/"lab.db"
    p = plan("openai", budget=3)
    with closing(batch.journal(path,new=True)) as db:
        batch.initialize(db,p)
    def reserve(_):
        with closing(batch.journal(path)) as db:
            return batch.reserve(db,"steady",3)
    with ThreadPoolExecutor(4) as pool:
        assert sum(pool.map(reserve,range(8))) == 1
    with closing(batch.journal(path)) as db:
        out = batch.summary(db)
        assert out["unconfirmed"] == out["possible_additional_requests"] == 1
        assert out["usage"]["known_cost_usd"] is None and out["quality"]["fact_consistency"] is None
        assert batch.reserve(db,"mixed-path",3)
        assert batch.reserve(db,"injection",3)
        assert not batch.reserve(db,"fourth",3)


def test_interrupted_dispatch_and_failed_result_are_retained(tmp_path):
    p = plan(budget=3)
    calls=[]
    async def interrupt(report,mode,model,source,*args):
        calls.append(source[-1])
        raise KeyboardInterrupt()
    async def fail(report,mode,model,source,*args):
        calls.append(source[-1])
        value = await diagnostic(report,"mock",model,source)
        value["diagnostic_run"].update(fallback=True,reason="invalid_response",structured_validity=False)
        return value
    with closing(batch.journal(tmp_path/"mock",new=True)) as db:
        with pytest.raises(KeyboardInterrupt):
            asyncio.run(batch.execute(db,p,None,invoke=interrupt))
        out=asyncio.run(batch.execute(db,p,None,invoke=fail))
        assert len(calls)==len(set(calls))==3
        assert out["completed"]==2 and out["reserved"]==3
        assert out["cases"][0]["state"]=="unconfirmed" and out["cases"][1]["reason"]=="invalid_response"
        assert out["quality"]["fallback_rate"]==1 and out["quality"]["fact_consistency"] is None


def test_live_gate_and_accounting_with_injected_local_receipt(tmp_path,monkeypatch):
    p = plan("openai", budget=3)
    async def receipt(report,mode,model,source,*args):
        out=await diagnostic(report,"mock",model,source)
        out["diagnostic_run"]["external_requests"]=1  # billing arithmetic only
        meta=out["diagnostic_provider"]
        meta["usage"]=dict(input_tokens=748,output_tokens=179,known_cost_usd=.0013665,complete=True)
        meta["attempt_latency_ms"]=[4515]
        return out
    with closing(batch.journal(tmp_path/"simulated-live",new=True)) as db:
        for key in ("GITHUB_ACTIONS","CI"):
            monkeypatch.delenv(key,raising=False)
        with pytest.raises(ValueError):
            asyncio.run(batch.execute(db,p,"wrong",invoke=receipt))
        monkeypatch.setenv("CI","true")
        with pytest.raises(ValueError):
            asyncio.run(batch.execute(db,p,p["approval_sha256"],invoke=receipt))
        monkeypatch.delenv("CI")
        out=asyncio.run(batch.execute(db,p,p["approval_sha256"],invoke=receipt))
        assert out["confirmed_external_requests"]==3 and out["api_latency_ms"]["p95"]==4515
        assert out["usage"]["input_tokens"]==2244 and out["usage"]["known_cost_usd"]==pytest.approx(.0040995)


def test_missing_resume_file_and_foreign_db(tmp_path):
    with pytest.raises(sqlite3.OperationalError):
        batch.journal(tmp_path/"missing")
    with closing(sqlite3.connect(tmp_path/"foreign")) as db:
        db.execute("create table unrelated(x)")
        with pytest.raises(ValueError):
            batch.initialize(db,plan())


def test_grading_error_preserves_result_and_stops_dispatch(tmp_path, monkeypatch):
    def broken(*args):
        raise ValueError("invalid")
    monkeypatch.setattr(batch,"score",broken)
    with closing(batch.journal(tmp_path/"mock",new=True)) as db:
        out=asyncio.run(batch.execute(db,plan(),None))
        assert out["reserved"]==out["completed"]==1
        assert out["cases"][0]["state"]=="evaluation_error" and out["cases"][0]["quality"] is None
        assert json.loads(db.execute("SELECT result FROM cases").fetchone()[0])["diagnostic_provider"]
