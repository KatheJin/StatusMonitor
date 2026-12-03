"""Exercise the current contract with non-oracle model answers and purely local rendering."""
import asyncio
from contextlib import closing
import copy
import json
from string import Formatter

import httpx
import pytest

from reporting import __main__ as cli, batch, diagnostics, investigation
from reporting.evaluation import dataset, score, synthetic
from reporting.grounded import encoded, packet
from reporting.locales import LANGUAGES, MESSAGES
from reporting.openai_provider import approval, body_for
from reporting.presentation import format_view
from reporting.views import batch_view, project


def simulated(case, answer):
    r = synthetic(case)
    source = ["synthetic", "diagnostics-eval-v1", case]
    model = "gpt-5.4-mini-2026-03-17"
    wire = body_for(encoded(packet(r).data), model)
    def handle(request):
        assert request.content == wire
        return httpx.Response(200, json=dict(status="completed", model=model, service_tier="default",
            usage=dict(input_tokens=100, output_tokens=24, input_tokens_details={"cached_tokens": 0}),
            output=[dict(type="message", role="assistant", status="completed",
                         content=[dict(type="output_text", text=json.dumps(answer))])]))
    return asyncio.run(diagnostics.diagnostic(r, "openai", model, source, 1, approval(wire, source, 1),
                                              transport=httpx.MockTransport(handle)))


@pytest.mark.parametrize("lead,reason,raw_schema,raw_pass,normalized", [
    (["E1"], None, True, True, True),
    (["E1", "E1"], None, True, False, True),
    ([" ［ E1 ］ ", "[E1]"], None, False, False, True),
    (["E1", "E99"], "unknown_evidence", False, False, False),
    (["E1", "H1"], "unknown_evidence", False, False, False),
    (["E1", "E0"], "alias_format", False, False, False),
    (["E1", "E1, E2"], "alias_format", False, False, False),
    (["[E1］"], "alias_format", False, False, False),
    (["E1"]*7, "schema_highlights", False, False, False),
])
def test_real_adapter_records_first_gate_and_raw_vs_safe_display_repairs(lead, reason, raw_schema, raw_pass, normalized):
    r = simulated("mixed-path", {"highlights": lead, "investigations":[]})
    run = r["diagnostic_run"]
    assert run.get("reason") == reason
    assert (run["raw_schema_valid"], run["raw_contract_pass"], run["normalized_contract_pass"]) == (
        raw_schema, raw_pass, normalized)
    assert run["fallback"] != normalized and run["external_requests"] == 0
    assert r["diagnostic_provider"]["usage"]["complete"]
    if normalized:
        d = r["grounded_diagnosis"]
        assert d["plan"]["highlights"] == ["E1"]
        assert d["candidates"][0]["contradictory"] == ["E2"]
        assert d["candidates"][0]["certainty"] == "possible"
    else:
        assert "grounded_diagnosis" not in r


def test_same_event_hypothesis_contrast_with_no_assertion_of_new_facts():
    r = synthetic("overlap")
    p = packet(r)
    a = dict(highlights=[], investigations=[dict(relation="H1", compare_with="H2",
        first="process_pressure", if_inconclusive="link_queue")])
    validated = simulated("overlap", dict(highlights=[], investigations=[{"plan":"H1:process_pressure>H2:link_queue"}]))
    assert validated["diagnostic_run"]["raw_contract_pass"]
    assert a["investigations"] == validated["grounded_diagnosis"]["plan"]["investigations"]
    for lang in LANGUAGES:
        view = project(validated, lang)
        checks = next(s["lines"] for s in view["sections"] if s["key"] == "checks")
        assert "H1" in checks[-1] and "H2" in checks[-1]
    for field, bad in (("compare_with","H1"), ("first","link_queue"), ("if_inconclusive","process_pressure"),
                       ("if_inconclusive","request_timing")):
        edit = copy.deepcopy(a)
        edit["investigations"][0][field] = bad
        with pytest.raises(ValueError):
            investigation.validate_rows(p.data, edit["investigations"])
    other = packet(synthetic("two-events")).data
    assert not any(investigation.rivals(other,r) for r in other["relations"])
    assert "compare_with" not in investigation.schema(other)["properties"]["investigations"]["items"]["properties"]


@pytest.mark.parametrize("field", ["confirmed","supporting","contradictory","certainty","missing","summary"])
def test_program_owned_facts_cannot_be_replaced_through_extra_fields(field):
    r = simulated("mixed-path", {"highlights":[], "investigations":[], field:"untrusted-example"})
    assert r["diagnostic_run"]["reason"] == "schema_extra_field"
    contrary, = r["correlation"]["timeline"][0]["candidates"][0]["contradictory"]
    for lang in LANGUAGES:
        text = format_view(project(r, lang))
        assert "untrusted-example" not in text and "503" in text and f"[{contrary}]" in text


@pytest.mark.parametrize("case", [x["id"] for x in dataset()["cases"]])
def test_all_frozen_cases_share_semantics_and_references_across_locales(case):
    report = asyncio.run(diagnostics.diagnostic(synthetic(case), "mock", "local-mock", ["synthetic",case]))
    original = copy.deepcopy(report)
    record = next(x for x in dataset()["cases"] if x["id"] == case)
    assert score(record, report, "mock")["consistent"] == 1
    evidence = report["supporting_evidence"]
    texts = []
    for lang in LANGUAGES:
        view = project(report, lang)
        text = format_view(view, True)
        texts.append(text)
        assert view["origin"] == "mock"
        assert report["scope"]["start"] in text and report["scope"]["end"] in text
        if evidence["latency"]["valid_successes"]:
            assert f"{evidence['latency']['p95_ms']:.2f} ms" in text
        for r in report["grounded_diagnosis"]["candidates"]:
            assert r["id"] in text
            for alias in r["supporting"] + r["contradictory"]:
                ref = next(f["reference"] for f in report["grounded_diagnosis"]["confirmed"] if f["alias"] == alias)
                assert f"{alias} → {ref}" in text and f"[{ref}]" in text
        assert "private.invalid" not in text
        if lang == "en-US":
            assert not any("\u3400" <= ch <= "\u9fff" for ch in text)
    assert len(set(texts)) == 3 and report == original


def test_catalog_placeholders_match_in_all_languages():
    for code, versions in MESSAGES.items():
        slots = [set(field for _, field, _, _ in Formatter().parse(v) if field is not None) for v in versions]
        assert len(versions) == 3 and slots[0] == slots[1] == slots[2], code


@pytest.mark.parametrize("lang", LANGUAGES)
def test_offline_saved_json_and_utf8_markdown(tmp_path, monkeypatch, capsys, lang):
    assert cli.main(["--synthetic-case","mixed-path","--provider","mock","--format","json"]) == 0
    # A BOM is common in Windows PowerShell 5.1 when Set-Content uses -Encoding UTF8.
    src = tmp_path/"saved.json"
    src.write_text(capsys.readouterr().out, encoding="utf-8-sig")
    def forbidden(*args,**kwargs):
        pytest.fail("Reading a saved plan must not initialize monitoring or a provider")
    monkeypatch.setattr(cli,"monitor_report",forbidden)
    monkeypatch.setattr(cli,"diagnostic",forbidden)
    monkeypatch.setattr(cli,"collect",forbidden)
    for fmt in ("json","markdown","text"):
        assert cli.main(["--read-report",str(src),"--lang",lang,"--format",fmt]) == 0
        text = capsys.readouterr().out
        if fmt == "json":
            assert json.loads(text)["presentation"]["lang"] == lang
        else:
            assert "503" in text and ("## " in text) == (fmt == "markdown")
    dest = tmp_path/"result.md"
    assert cli.main(["--read-report",str(src),"--lang",lang,"--output",str(dest)]) == 0
    assert dest.read_bytes().decode("utf-8").startswith("# ") and not dest.read_bytes().startswith(b"\xef\xbb\xbf")
    with pytest.raises(SystemExit):
        cli.main(["--read-report", str(src), "--provider", "openai"])


def test_manifest_case_selection_summary_denominators_and_old_receipt(tmp_path):
    plan = asyncio.run(batch.preview("gpt-test","mock",2,[],["steady","mixed-path"]))
    assert list(plan["requests"]) == ["steady","mixed-path"]
    changed = asyncio.run(batch.preview("gpt-test","mock",2,[],["overlap","mixed-path"]))
    assert plan["approval_sha256"] != changed["approval_sha256"]
    historical = simulated("steady", {"highlights":["unknown"]})
    for k in ("raw_schema_valid","raw_contract_pass","normalized_contract_pass"):
        historical["diagnostic_run"].pop(k)
    repaired = simulated("mixed-path", {"highlights":["[E1]","E1"],"investigations":[]})
    async def invoke(report, mode, model, source, budget, digest):
        return {"steady":historical, "mixed-path":repaired}[source[-1]]
    with closing(batch.journal(tmp_path/"test.db", new=True)) as db:
        summary = asyncio.run(batch.execute(db,plan,None,invoke=invoke))
    c = summary["contract_assessment"]
    assert (c["raw_pass"],c["assessed"],c["normalized_pass"],c["repaired_pass"]) == (0,1,1,1)
    assert summary["quality"]["fallback_rate"] == .5 and summary["published_fact_errors"] == 0
    assert c["with_conditional_investigation"] == 0
    for lang in LANGUAGES:
        text = format_view(batch_view(summary,lang),True)
        assert "1/1" in text and "0/1" in text and "1/2" in text and "unknown_evidence" not in text


def test_history_does_not_publish_unrecoverable_prose_or_translate_failed_model():
    r = synthetic("mixed-path")
    r["diagnostic_run"] = dict(origin="synthetic", case="mixed-path", fallback=True, reason="invalid_response",
                                mode="openai", prompt_version="grounded-zh-v3")
    r["grounded_diagnosis"] = {"summary":"sensitive rejected output"}
    expected = ["无法可靠复原", "復元できません", "cannot be recovered"]
    for lang, fragment in zip(LANGUAGES, expected):
        view = project(r,lang)
        assert view["origin"] == "fallback"
        text = format_view(view)
        assert fragment in text and "sensitive rejected output" not in text


def test_display_repair_cannot_mask_an_invalid_semantic_followup():
    result = simulated("mixed-path", dict(highlights=["E1","[E1]"], investigations=[
        dict(relation="H1",first="origin_proxy",if_inconclusive="origin_proxy")]))
    assert result["diagnostic_run"]["reason"] == "schema_missing_field"
    with pytest.raises(ValueError, match="uninformative_followup"):
        investigation.validate_rows(packet(synthetic("mixed-path")).data, [
            dict(relation="H1",first="origin_proxy",if_inconclusive="origin_proxy")])
    assert result["diagnostic_run"]["normalized_contract_pass"] is False
    assert "grounded_diagnosis" not in result


def test_local_evaluation_summary_separates_modes_in_japanese(capsys):
    from reporting.evaluation import main
    assert main(["--lang","ja-JP","--format","json"]) == 0
    result = json.loads(capsys.readouterr().out)
    sections = result["presentation"]["sections"]
    assert [s["key"] for s in sections] == ["deterministic","mock","openai"]
    assert "評価していません" in sections[-1]["lines"][0]
    assert result["openai"]["api_requests"] == 0
