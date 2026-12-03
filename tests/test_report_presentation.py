import asyncio
from contextlib import closing
import json

import pytest

from reporting import __main__ as cli, batch
from reporting.diagnostics import diagnostic
from reporting.evaluation import synthetic
from reporting.presentation import render


def test_mock_and_offline_sections_and_utf8_export(tmp_path,capsys):
    args=["--synthetic-case","mixed-path"]
    target=tmp_path/"diagnosis.md"
    assert cli.main(args+["--provider","mock","--output",str(target)])==0
    assert capsys.readouterr().out==""
    md=target.read_bytes().decode("utf-8")
    assert md.startswith("# 合成案例") and "模拟诊断" in md and "E1 →" in md
    for section in ("总体运行状况","主要异常与时间线","可能原因与证据","诊断建议","证据缺口与结论限制"):
        assert "## "+section in md
    assert "反向证据" in md and "不可达" in md and "根因" in md
    with pytest.raises(SystemExit):
        cli.main(args+["--output",str(target)])
    assert target.read_text(encoding="utf-8")==md
    assert cli.main(args+["--format","text"])==0
    text=capsys.readouterr().out
    assert "确定性报告" in text and "合成案例" in text and "##" not in text
    assert cli.main(args+["--format","json"])==0
    raw=capsys.readouterr().out
    assert "证据" in raw and json.loads(raw)["diagnostic_run"]["origin"]=="synthetic"


def test_saved_case_and_batch_formats_are_read_only(tmp_path,capsys,monkeypatch):
    model="gpt-test"
    plan=asyncio.run(batch.preview(model,"mock",2,[]))
    path=tmp_path/"scratch.db"
    with closing(batch.journal(path,new=True)) as db:
        asyncio.run(batch.execute(db,plan,None,limit=1))
        assert batch.reserve(db,"slow-ok",2)
    before=path.read_bytes()
    def forbid(*args,**kwargs):
        pytest.fail("show/summary must never dispatch or rebuild a preview")
    monkeypatch.setattr(batch,"preview",forbid)
    args=["show","--journal",str(path),"--case","steady"]
    assert batch.main(args)==0
    assert "模拟诊断" in capsys.readouterr().out
    assert batch.main(args+["--format","json"])==0
    data=json.loads(capsys.readouterr().out)
    assert data["state"]=="validated" and data["case"]=="steady"
    target=tmp_path/"saved.md"
    assert batch.main(args+["--output",str(target)])==0
    assert target.read_bytes().decode("utf-8").startswith("# 合成案例")
    assert batch.main(["show","--journal",str(path),"--case","slow-ok"])==0
    assert "结果尚未确认" in capsys.readouterr().out
    assert batch.main(["summary","--journal",str(path),"--format","markdown"])==3
    assert "## 案例结果" in capsys.readouterr().out
    assert path.read_bytes()==before


def test_legacy_saved_run_has_accurate_authorship_and_never_renders_rejected_prose():
    r=asyncio.run(diagnostic(synthetic("mixed-path"),"mock","mock",["synthetic","mixed-path"]))
    r["diagnostic_run"].update(mode="openai",real_llm_report=True,external_requests=1,
                               model="gpt-test",prompt_version="grounded-zh-v2")
    assert "真实 LLM 诊断" in render(r)
    r["diagnostic_run"].update(fallback=True,validation="failed_or_unavailable",reason="invalid_response",
                               real_llm_report=False)
    r["grounded_diagnosis"]["summary"]="private invalid model text"
    text=render(r,markdown=True)
    assert "确定性回退报告" in text and "invalid_response" in text and "反向证据" in text
    assert "具体原因未知" in text
    assert "private invalid model text" not in text and "真实 LLM 诊断" not in text


def test_real_scope_rendering_keeps_unknowns_and_internal_metadata_private(monkeypatch,capsys):
    evidence=synthetic("empty")["supporting_evidence"]
    evidence["scope"]["untrusted_note"]="http://private.invalid"
    monkeypatch.setattr(cli,"collect",lambda scope:evidence)
    args=["--monitor","1","--revision","1","--start",evidence["scope"]["start"],
          "--end",evidence["scope"]["end"],"--no-host-history"]
    assert cli.main(args+["--format","markdown"])==0
    text=capsys.readouterr().out
    assert text.startswith("# Monitor") and "服务可用率未知" in text and "private.invalid" not in text


def test_isolated_control_is_visible_without_implying_internet_observation():
    r=synthetic("mixed-path")
    text=render(r)
    assert "同路径对照不可达" in text and "无法说明公网状态" in text
    assert "缺少同路径的独立对照" not in text


def test_old_journal_can_be_read_but_new_contract_cannot_resume_it(tmp_path):
    path=tmp_path/"old.db"
    p=asyncio.run(batch.preview("gpt-test","mock",1,[]))
    old={**p,"contract":{k:v for k,v in p["contract"].items() if k not in
                         ("output_contract_version","evidence_version","prompt_version")}}
    old["contract"]["version"]="synthetic-batch-v1"
    from hashlib import sha256
    from reporting.grounded import encoded
    old["approval_sha256"]=sha256(encoded(old["contract"])).hexdigest()
    with closing(batch.journal(path,new=True)) as db:
        batch.initialize(db,old)
        with pytest.raises(ValueError):
            asyncio.run(batch.execute(db,p,None))
        assert db.execute("select count(*) from cases").fetchone()==(0,)
        assert batch.summary(db)["output_contract_version"] is None
