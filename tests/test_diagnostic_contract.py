"""Contract tests use the existing frozen stimuli and an in-process HTTP transport."""
import asyncio
from contextlib import closing
import json

import httpx
import pytest

from reporting.diagnostics import diagnostic
from reporting import batch
from reporting.evaluation import synthetic
from reporting.grounded import DiagnosticMock, OUTPUT_CONTRACT, PROMPT, encoded, packet
from reporting.openai_provider import approval, body_for
from reporting.provider import Config


MODEL = "gpt-5.4-mini-2026-03-17"
PRIVATE = "https://do-not-persist.invalid/private"


@pytest.fixture(autouse=True)
def archived_v3_validation(monkeypatch):
    """Replay the archived consumer against test responses; live requests always use v4."""
    from reporting import diagnostics, grounded
    monkeypatch.setattr(diagnostics, "PROMPT", PROMPT)
    monkeypatch.setattr(diagnostics, "OUTPUT_CONTRACT", OUTPUT_CONTRACT)
    monkeypatch.setattr(diagnostics, "validate", lambda p, a: (grounded.validate(p, a), []))
    monkeypatch.setattr(diagnostics, "schema", lambda _: grounded.SCHEMA)


def simulate(edit, case="mixed-path", *, requested=MODEL):
    source = ["synthetic","diagnostics-eval-v1",case]
    report = synthetic(case)
    wire = encoded(packet(report).data)
    reply = asyncio.run(DiagnosticMock().complete(wire,Config("mock")))
    answer = json.loads(reply.content)
    edit(answer)
    def handler(request):
        assert request.headers["authorization"]=="Bearer fixture-only"
        envelope = dict(status="completed",model=MODEL,service_tier="default",
                        usage=dict(input_tokens=100,output_tokens=50,input_tokens_details=dict(cached_tokens=0)),
                        output=[dict(type="message",role="assistant",status="completed",
                                     content=[dict(type="output_text",text=json.dumps(answer))])])
        return httpx.Response(200,json=envelope)
    return asyncio.run(diagnostic(report,"openai",requested,source,1,approval(body_for(wire,requested),source,1),
                                  transport=httpx.MockTransport(handler)))


@pytest.mark.parametrize("case",["steady","slow-ok","timeout-no-path","busy-link-only","disk-wait","overlap",
                                 "sleep-gap","injection","two-events"])
def test_composition_survives_display_wrappers_and_changes_of_focus(case):
    def edit(a):
        a["summary"] = [f" ［ {k} ］ " for k in reversed(a["summary"])]
        a["confirmed"] = [f"[{k}]" for k in reversed(a["confirmed"])]
        a["recommended_checks"].reverse()
        a["candidates"].reverse()
        for c in a["candidates"]:
            c["id"]="  "+c["id"]+" "
            c["layout"]="assessment_first"
            c["supporting"].reverse()
    r=simulate(edit,case)
    run=r["diagnostic_run"]
    assert run["validation"]=="passed" and run["external_requests"]==0
    assert run["output_contract_version"]==OUTPUT_CONTRACT and run["prompt_version"]==PROMPT
    assert run["structured_validity"] and "［" not in r["grounded_diagnosis"]["summary"]
    assert all(c["explanation"].startswith("当前判断为") for c in r["grounded_diagnosis"]["candidates"])


@pytest.mark.parametrize("edit,code,path,shape",[
    (lambda a:a.update(summary=["E99"]), "unknown_evidence","summary",True),
    (lambda a:a.update(summary=["[E1］"]), "alias_format","summary",True),
    (lambda a:a.update(summary=["E1","[E1]"]), "duplicate_evidence","summary",True),
    (lambda a:a.update(summary=[]), "summary_scope","summary",True),
    (lambda a:a["confirmed"].pop(), "fact_coverage","confirmed",True),
    (lambda a:a.update(missing=[PRIVATE]), "missing_evidence_mismatch","missing",True),
    (lambda a:a.update(alternatives=[]), "alternatives_mismatch","alternatives",True),
    (lambda a:a.update(recommended_checks=[]), "checks_mismatch","recommended_checks",True),
    (lambda a:a.update(limitation=PRIVATE), "uncertainty_mismatch","limitation",True),
    (lambda a:a["candidates"].clear(), "relation_coverage","candidates",True),
    (lambda a:a["candidates"][0].update(contradictory=[]), "contradictory_mismatch","candidates[0].contradictory",True),
    (lambda a:a["candidates"][0].update(supporting=[]), "supporting_mismatch","candidates[0].supporting",True),
    (lambda a:a["candidates"][0].update(id="H7"), "unknown_or_duplicate_relation","candidates[0].id",True),
    (lambda a:a["candidates"][0].update(candidate=PRIVATE), "candidate_mismatch","candidates[0].candidate",True),
    (lambda a:a["candidates"][0].update(certainty="confirmed"), "uncertainty_mismatch","candidates[0].certainty",True),
    (lambda a:a["candidates"][0].update(layout=PRIVATE), "schema_enum","output.candidates[0].layout",False),
    (lambda a:a.update(summary=PRIVATE), "schema_type","output.summary",False),
    (lambda a:a.pop("missing"), "schema_missing_field","output.missing",False),
    (lambda a:a.update({PRIVATE:PRIVATE}), "schema_extra_field","output",False),
])
def test_safe_first_failure_is_independent_of_complete_billing(edit,code,path,shape):
    r=simulate(edit)
    run, receipt = r["diagnostic_run"],r["diagnostic_provider"]
    assert run["fallback"] and run["structured_validity"] is shape
    assert run["reason"]==receipt["reason"]==code and receipt["validation_failure"]["path"]==path
    assert "grounded_diagnosis" not in r and PRIVATE not in json.dumps(r)
    assert receipt["usage"]==dict(input_tokens=100,output_tokens=50,known_cost_usd=.0003,complete=True)
    if code=="contradictory_mismatch":
        detail=receipt["validation_failure"]
        assert detail["expected_count"]==1 and detail["actual_count"]==0
        assert detail["missing_expected"]==packet(synthetic("mixed-path")).data["relations"][0]["contradictory"]


def test_rejected_model_keeps_actual_model_receipt():
    r=simulate(lambda a:None,requested="gpt-other")
    m=r["diagnostic_provider"]
    assert m["reason"]=="unexpected_model" and m["returned_model"]==MODEL
    assert m["usage"]["complete"] and m["usage"]["known_cost_usd"]==.0003


def test_journal_retains_grounding_diff_without_received_text(tmp_path):
    def edit(a):
        a["candidates"].reverse()
        a["candidates"][0]["contradictory"]=[]
    bad=simulate(edit,"two-events")
    detail=bad["diagnostic_provider"]["validation_failure"]
    assert detail["relation_id"]=="H2" and detail["path"]=="candidates[0].contradictory"
    async def prepared(*args):
        return bad
    ids=[c["id"] for c in batch.dataset()["cases"] if c["id"]!="two-events"]
    plan=asyncio.run(batch.preview(MODEL,"mock",1,ids))
    path=tmp_path/"isolated.db"
    with closing(batch.journal(path,new=True)) as db:
        summary=asyncio.run(batch.execute(db,plan,None,invoke=prepared))
    with closing(batch.journal(path,readonly=True)) as db:
        result=json.loads(db.execute("select result from cases").fetchone()[0])
    assert summary["failure_counts"]=={"contradictory_mismatch":1}
    assert result["diagnostic_provider"]["validation_failure"]==detail
    assert result["diagnostic_provider"]["usage"]["complete"] and "grounded_diagnosis" not in result
