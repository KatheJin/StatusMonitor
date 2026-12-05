"""Synthetic ablation plumbing. No production database, released ledger, key or paid transport."""
import asyncio
from contextlib import closing
import csv
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
import json

import httpx
import pytest

from demo.ablation import journal, prepare, readers, requests
from demo.ablation.collect import PROTOCOL, study_plan
from demo.ablation.readers import agreement, kit, summarize
from demo.faultlab.run import freeze
from demo.faultlab.assessment import make_bundle
from demo.faultlab.evaluate import reference
from reporting.openai_provider import _ResponsesHTTP
from reporting.retrieval import Index

DAY=date(2026,12,5)


@pytest.fixture
def bundle():
    t=datetime(2026,12,5,tzinfo=timezone.utc)
    def iso(s):
        return (t+timedelta(seconds=s)).isoformat()
    streams={"observer":[],"target":[],"witness":[]}
    for n,s in enumerate((-2,2,4,6,10),1):
        for metric,extra in (("cycle",{}),("http_complete",dict(status=503,error=None,ms=12)),
                             ("committed",dict(check=n,delay_ms=3))):
            streams["observer"].append(dict(at=iso(s),metric=metric,cycle=n,**extra))
        streams["target"].append(dict(at=iso(s),metric="cpu",cores=.42,interval=.5))
        streams["witness"].append(dict(at=iso(s),metric="direct",status=503))
    return make_bundle(streams,dict(baseline=iso(-4),start=iso(0),release=iso(8),end=iso(12)))


def ctx(b):
    return requests.context(b,Index.load(today=DAY))


def answer(b):
    findings=reference(b)
    return dict(summary="An observed response.",observations=[],unanswered=["Primary cause."],abstain=findings["abstain"],
                investigations=[{**r,"rationale":"A comparison is warranted.","action":"Check both paths.",
                                 "outcome_one":"Aligned.","outcome_two":"Divergent.","knowledge":[]} for r in findings["claims"]])


def test_matched_reversed_rounds():
    protocol=json.loads(PROTOCOL.read_bytes())
    a,b=protocol["orders"]
    assert b==a[::-1] and len(set(a))==11
    p=json.loads((prepare.HERE/"protocol.json").read_bytes())
    out=study_plan(p,b,protocol["timing"])
    assert [r["label"] for r in out["scenarios"]]==list(b)
    assert out["short_seconds"]==14 and out["long_seconds"]==132
    with pytest.raises(ValueError):
        study_plan(p,b[:-1],{})


def test_full_evidence_and_factorial_information_boundary(bundle):
    context=ctx(bundle)
    assert readers.expand(context["evidence"])==bundle
    bodies=[json.loads(requests.request(context,a)) for a in requests.ARMS]
    payloads=[json.loads(p["input"]) for p in bodies]
    assert all(x["evidence"]==payloads[0]["evidence"] for x in payloads)
    assert payloads[1]["knowledge"]==payloads[3]["knowledge"] and payloads[1]["knowledge"]
    assert payloads[2]["compatible_plans"]==payloads[3]["compatible_plans"]
    assert set(payloads[0])=={"vocabulary","evidence"}
    assert "knowledge" not in payloads[2] and "compatible_plans" not in payloads[1]
    assert all(not p["store"] and p["model"]==requests.MODEL and p["reasoning"]=={"effort":"low"} and p["max_output_tokens"]==1536 for p in bodies)
    assert "ground-truth" not in str(payloads) and "scenario" not in str(payloads)
    # Legal competing hypotheses are offered even when the observed outcome is a 503.
    assert {"slow_http","http_503","timeout"} <= {p["pattern"] for p in context["menu"]}
    assert not any(set(m)&{"supporting","contrary","certainty","label"} for m in context["menu"])


def test_fixed_control_uses_same_menu_without_truth(bundle):
    c=ctx(bundle)
    assert requests.fixed_knowledge_plan(c["menu"])==requests.fixed_knowledge_plan(c["menu"][::-1])
    assert requests.local_controls(bundle,c)["knowledge_rule"]["candidate"] in c["menu"]


def test_private_prose_and_semantic_fallback_independent(bundle):
    raw=answer(bundle); context=ctx(bundle)
    raw["summary"]="An invented root cause that a human must grade."
    verdict,public=requests.verify(json.dumps(raw),bundle,context)
    assert verdict["valid"] and raw["summary"] not in str(public)
    raw["investigations"][0]["scope"]="shared-host"
    verdict,fallback=requests.verify(json.dumps(raw),bundle,context)
    assert "wrong_attribution" in verdict["errors"] and fallback==requests.local_controls(bundle,context)["deterministic"]
    raw["observations"]=[dict(text="Made up.",evidence=["E99999"])]
    assert "observation_reference" in requests.verify(json.dumps(raw),bundle,context)[0]["errors"]
    assert requests.verify("broken",bundle,context)[0]["errors"]=={"structure":1}


def test_token_and_spend_limits(bundle):
    body=requests.request(ctx(bundle),"vanilla")
    assert prepare.counts(body,lambda t:[1])==131
    with pytest.raises(ValueError,match="input cap"):
        prepare.counts(body,lambda t:[1]*16000)
    b=prepare.budget({"slots":[{"estimated_input_tokens":500,"bytes":1000,"arm":"rag"}]})
    assert Decimal(b["estimate_at_512_output_usd"])==Decimal(".002679")
    assert Decimal(b["absolute_uncached_bound_usd"])==prepare.WORST_USD


def new_ledger(tmp_path,body,n=2):
    tmp_path=tmp_path.resolve()
    (tmp_path/"requests").mkdir()
    slots=[]
    for i in range(n):
        slot=str(i)
        (tmp_path/"requests"/(slot+".json")).write_bytes(body)
        slots.append(dict(slot=slot,sha256=requests.digest(body)))
    m={"slots":slots}
    directory=tmp_path/"live"
    journal.initialize(directory,m,"testseal")
    return directory,m


def envelope(text):
    return httpx.Response(200,json=dict(model=requests.MODEL,status="completed",service_tier="default",
        usage=dict(input_tokens=110,output_tokens=12,input_tokens_details=dict(cached_tokens=0)),
        output=[dict(type="message",role="assistant",status="completed",content=[dict(type="output_text",text=text)])]))


def test_receipt_persists_when_semantics_fail_and_resume_never_repays(tmp_path,bundle):
    body=requests.request(ctx(bundle),"rag")
    directory,m=new_ledger(tmp_path,body)
    sender=_ResponsesHTTP(httpx.MockTransport(lambda req:envelope("invalid JSON")))
    with closing(journal.connect(directory,"testseal")) as db:
        asyncio.run(journal.execute(db,tmp_path,m,1,Decimal("1"),sender))
    journal.initialize(directory,m,"testseal")
    with closing(journal.connect(directory,"testseal")) as db:
        got=asyncio.run(journal.execute(db,tmp_path,m,1,Decimal("1"),sender))
        assert got["confirmed_responses"]==1 and got["known_input_tokens"]==110
        assert db.execute("SELECT raw FROM calls WHERE slot='0'").fetchone()[0]=="invalid JSON"
        got=asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),sender))
        assert got["confirmed_responses"]==2 and sender.requests==2


def test_ambiguous_receipt_stops_resumption(tmp_path,bundle):
    directory,m=new_ledger(tmp_path,requests.request(ctx(bundle),"constrained"))
    def timeout(req):
        raise httpx.ReadTimeout("fixture",request=req)
    sender=_ResponsesHTTP(httpx.MockTransport(timeout))
    with closing(journal.connect(directory,"testseal")) as db:
        got=asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),sender))
        assert got["states"]=={"uncertain":1,"pending":1} and got["known_cost_subtotal_usd"] is None
        with pytest.raises(ValueError,match="Uncertain"):
            asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),sender))
    assert sender.requests==1


def test_durable_reservation_and_digest_guard(tmp_path,bundle):
    directory,m=new_ledger(tmp_path,requests.request(ctx(bundle),"vanilla"))
    with closing(journal.connect(directory,"testseal")) as db:
        assert not journal.reserve(db,"0",1,prepare.WORST_USD-Decimal(".000001"))
        assert journal.reserve(db,"0",1,prepare.WORST_USD)
    with closing(journal.connect(directory,"testseal")) as db:
        with pytest.raises(ValueError,match="Uncertain"):
            asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),None))
    (tmp_path/"requests"/"0.json").write_bytes(b"changed")
    with closing(journal.connect(directory,"testseal")) as db:
        db.execute("UPDATE calls SET status='pending' WHERE slot='0'")  # isolated test fixture
        with pytest.raises(ValueError,match="matches"):
            asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),None))


def capture(root,b):
    reg=json.loads(PROTOCOL.read_bytes())
    registration=freeze(root/"registration.json",reg)
    rounds=[]
    corpus=prepare.HERE.parents[1]/"knowledge/manifest.json"
    sources={f:requests.digest((prepare.HERE/f).read_bytes().replace(b"\r\n",b"\n")) for f in ("assessment.py","evaluate.py","criteria.json")}
    sources["knowledge/manifest.json"]=requests.digest(corpus.read_bytes().replace(b"\r\n",b"\n"))
    for number,order in enumerate(reg["orders"],1):
        folder=root/f"round-{number}"
        folder.mkdir()
        sched=study_plan(json.loads((prepare.HERE/"protocol.json").read_bytes()),order,reg["timing"])
        hashes={"frozen-protocol.json":freeze(folder/"frozen-protocol.json",dict(profile="full",kind="real_time_isolated",
                    project=f"synthetic-{number}",protocol=sched,source_hashes=sources))}
        scores=[]; ledger=[]
        for i,label in enumerate(order):
            identity=f"{100*number+i:016x}"
            ledger.append(dict(action="inject",case=identity,at="2026-12-05T00:00Z",scenario=label,config={"expect":["intended-but-unseen"]}))
            scores.append(dict(case=identity,scenario=label,release="2026-12-05T00:01Z",recovered_at=None,findings={},measurements={}))
            hashes[identity+".json"]=freeze(folder/(identity+".json"),b)
        raw=b"\n".join(requests.wire(r) for r in ledger)
        (folder/"ground-truth.ndjson").write_bytes(raw)
        hashes["ground-truth.ndjson"]=requests.digest(raw)
        for name,data in (("results.json",scores),("observations.json",{})):
            hashes[name]=freeze(folder/name,data)
        rounds.append(dict(round=number,manifest=freeze(folder/"manifest.json",{"sha256":hashes})))
    freeze(root/"acquisition.json",dict(version=reg["version"],registration=registration,rounds=rounds))


def test_full_synthetic_freeze_and_no_paid_oracle(tmp_path,bundle,monkeypatch):
    capture(tmp_path,bundle)
    monkeypatch.setattr(prepare,"tokenizer",lambda:lambda t:t.split())
    plan,sha=prepare.prepare(tmp_path)
    assert plan["planned"]==88 and set(plan["per_arm"].values())=={22}
    assert prepare.prepare(tmp_path)==(plan,sha)
    release=tmp_path/"test-release.json"; release.write_text(json.dumps({"manifest_sha256":sha}))
    monkeypatch.setattr(prepare,"RELEASE",release)
    dest,m,_=prepare.sealed(tmp_path)
    assert len({v["group"] for v in m["slots"]})==22
    for i in range(0,88,4):
        four=m["slots"][i:i+4]
        assert len({s["group"] for s in four})==len({s["evidence_sha256"] for s in four})==1
        assert {s["arm"] for s in four}==set(requests.ARMS)
    assert all("intended-but-unseen" not in f.read_text(encoding="utf-8") for f in (dest/"requests").iterdir())
    f=next((dest/"requests").iterdir()); f.write_bytes(b"changed after preview")
    with pytest.raises(ValueError,match="request changed"):
        prepare.sealed(tmp_path)


def test_reject_reused_round_and_tampered_acquisition(tmp_path,bundle):
    capture(tmp_path,bundle)
    file=tmp_path/"acquisition.json"; a=json.loads(file.read_bytes())
    a["rounds"][1]["manifest"]=a["rounds"][0]["manifest"]; file.write_text(json.dumps(a))
    with pytest.raises(ValueError,match="seal"):
        prepare.acquisition(tmp_path)


def reader_fixture(root,b):
    dest=root/"preview"; dest.mkdir()
    (dest/"grader").mkdir(); freeze(dest/"grader"/"answers.json",["OPERATOR-ONLY"])
    c=requests.context(b,Index.load(today=DAY))
    group="private-event-group"
    freeze(dest/"local-inputs.json",{group:dict(evidence=c["evidence"],controls=requests.local_controls(b,c),cards=c["cards"])})
    slots=[dict(group=group,arm=a,slot=str(i)) for i,a in enumerate(requests.ARMS)]
    rec={s["slot"]:dict(slot=s["slot"],status="pending") for s in slots}
    return dest,{"slots":slots},rec


def test_blinding_stages_unknowns_and_disagreement(tmp_path,bundle):
    dest,m,rows=reader_fixture(tmp_path,bundle)
    before=kit(dest,m,rows,tmp_path/"before","digest")
    assert before["eligible_responses"]==before["human_ratings"]==before["blind_comparisons"]==0
    assert summarize(tmp_path/"before")["status"]=="awaiting_readers"
    rows["0"].update(status="received",raw=json.dumps(answer(bundle)),reason=None,input_tokens=600,
                     output_tokens=120,latency_ms=27,cost=".001")
    output=tmp_path/"after"
    stats=kit(dest,m,rows,output,"digest")
    assert stats["reader_packets"]==9 and stats["blind_comparisons"]==4
    key=json.loads((output/"operator/key.json").read_bytes())
    for reader,mapping in key.items():
        readerdir=output/reader
        packets=json.loads((readerdir/"reports.json").read_bytes())
        assert all(set(row)=={"id","output","evidence"} for row in packets)
        assert "OPERATOR-ONLY" not in str(packets) and "private-event-group" not in str(packets)
        with (readerdir/"preferences.csv").open(encoding="utf-8-sig",newline="") as fp:
            entries=list(csv.DictReader(fp))
        for entry in entries:
            left=mapping[entry["id"]][2]
            # First reader likes the model; second prefers the independent control.
            entry.update(choice="left" if (left=="vanilla")==(reader=="reader-1") else "right",
                         why="Synthetic disagreement",actionable_delta="Distinguishing comparison")
        with (readerdir/"preferences.csv").open("w",encoding="utf-8-sig",newline="") as fp:
            writer=csv.DictWriter(fp,fieldnames=entries[0].keys()); writer.writeheader(); writer.writerows(entries)
    verdict=summarize(output)
    assert verdict["preference_agreement"]["paired"]==4 and verdict["preference_agreement"]["agreement"]==0
    assert len(verdict["before_after"]["disagreement"])==4
    assert agreement([])["kappa"] is None
    assert agreement([("same","same")])["kappa"] is None
    assert agreement([("a","a"),("b","b")])["kappa"]==1

def test_strict_structure_is_distinct_from_semantic_and_human_ratings(bundle):
    a=answer(bundle)
    a["investigations"][0]["scope"]="wrong-component"
    assert requests.schema_valid(json.dumps(a),requests.schema())
    assert not requests.verify(json.dumps(a),bundle,ctx(bundle))[0]["valid"]
    a["investigations"][0]["supporting"]=[True]
    assert not requests.schema_valid(json.dumps(a),requests.schema())


def test_independent_totals_rejection_and_missing_receipts(tmp_path,bundle):
    dest,m,rows=reader_fixture(tmp_path,bundle)
    rows["0"].update(status="received",raw="broken",reason=None,input_tokens=80,output_tokens=8,cost=None,latency_ms=10)
    rows["1"].update(status="uncertain")
    _,outputs=readers.records(dest,m,rows)
    stats=readers.outcome_summary(m,rows,outputs)
    assert stats["vanilla"]["raw_schema_pass"]=={"n":0,"d":1,"rate":0}
    assert stats["vanilla"]["fallback"]["rate"]==1 and stats["vanilla"]["effective_selection"]["rate"]==0
    assert outputs["private-event-group","vanilla"]["raw"]=="broken"
    assert stats["rag"]["semantic_pass"]["d"]==0 and stats["rag"]["cost_unknown_slots"]==1
    assert stats["vanilla"]["cost_unknown_slots"]==1 and stats["vanilla"]["known_cost_usd"] is None


def test_rejected_provider_no_retries_and_no_public_prose(tmp_path,bundle):
    directory,m=new_ledger(tmp_path,requests.request(ctx(bundle),"vanilla"))
    sender=_ResponsesHTTP(httpx.MockTransport(lambda req:httpx.Response(401,json={"error":{"code":"invalid_api_key"}})))
    with closing(journal.connect(directory,"testseal")) as db:
        result=asyncio.run(journal.execute(db,tmp_path,m,2,Decimal("1"),sender))
    assert result["states"]=={"provider_rejected":1,"pending":1}
    assert result["confirmed_responses"]==0 and sender.requests==1


def test_packet_rejects_metadata_smuggling(bundle):
    bundle["unavailable"]={"observer":"untrusted value"}
    with pytest.raises(ValueError,match="unavailable instruments"):
        requests.compact(bundle)


def test_reader_fact_rates_keep_opportunities_and_disagreement(tmp_path,bundle):
    dest,manifest,rows=reader_fixture(tmp_path,bundle)
    root=tmp_path/"ratings-kit"
    kit(dest,manifest,rows,root,"digest")
    key=json.loads((root/"operator/key.json").read_bytes())
    for reader,mapping in key.items():
        path=root/reader/"ratings.csv"
        with path.open(encoding="utf-8-sig",newline="") as f:
            forms=list(csv.DictReader(f))
        item=next(r for r in forms if mapping[r["id"]][1:]==["deterministic","published"])
        item.update({k:"0" for k in readers.COUNTS})
        item.update(observations="2",observation_errors="1" if reader=="reader-1" else "0",
                    insufficient="no",abstained="no",appropriate_abstention="na",novelty="none")
        with path.open("w",encoding="utf-8-sig",newline="") as f:
            writer=csv.DictWriter(f,fieldnames=forms[0].keys())
            writer.writeheader()
            writer.writerows(forms)
    result=summarize(root)
    rates=result["graded"]["reader-1/deterministic/published"]
    assert rates["fact_error_rate"]=={"n":1,"d":2,"rate":0.5}
    assert rates["unsupported_cause_rate"]=={"n":0,"d":0,"rate":None}
    assert result["individually_graded"]==2 and len(result["disagreements"])==1
