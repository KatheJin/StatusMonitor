from contextlib import closing
from datetime import datetime, timedelta, timezone
import os
import sqlite3
import subprocess

import pytest
from fastapi.testclient import TestClient

from dashboard.api import BASE, create_app
from dashboard.data import Snapshot
from dashboard.live import Live, WINDOW, copy_host, refresh
from reporting.evidence import Scope
from reporting.host_history import append, open_writer
from reporting.signals import signal
from scripts.dashboard_live_fixture import create_fixture

NOW = datetime.now(timezone.utc).replace(microsecond=0)


def client(root):
    return TestClient(create_app(Live(root)),base_url="http://127.0.0.1:8765",
                      client=("127.0.0.1",1000),headers={"X-Dashboard-Client":"dashboard-v1"})


def seed(root, end=NOW):
    return refresh(root,lambda path:create_fixture(path,end),now=end)


@pytest.mark.skipif(os.name != "nt", reason="checks Windows file ACL inheritance")
def test_publication_preserves_destination_acl(tmp_path):
    def powershell(script):
        subprocess.run(["powershell.exe","-NoProfile","-NonInteractive","-Command",
                        "$ErrorActionPreference='Stop'\n"+script],cwd=tmp_path,check=True,timeout=15)

    powershell("""
    $d=(Get-Location).Path
    $acl=[Security.AccessControl.DirectorySecurity]::new()
    $acl.SetAccessRuleProtection($true,$false)
    $sid=[Security.Principal.WindowsIdentity]::GetCurrent().User
    $acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new(
        $sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow'))
    [IO.Directory]::SetAccessControl($d,$acl)
    """)
    (tmp_path/"reference").touch()
    verify = """
    $reference=[IO.File]::GetAccessControl('reference').GetSecurityDescriptorSddlForm('Access')
    foreach($name in 'production.db','refresh.json') {
        $acl=[IO.File]::GetAccessControl($name)
        if($acl.GetSecurityDescriptorSddlForm('Access') -ne $reference) { exit 1 }
    }
    """
    for cutoff in (NOW-timedelta(minutes=3), NOW):
        assert seed(tmp_path, cutoff) == "published"
        powershell(verify)


def params(end=NOW):
    return dict(monitor=9,revision=1,start=(end-timedelta(hours=1)).isoformat(),end=end.isoformat())


def test_empty_live_state_and_scope(tmp_path):
    with client(tmp_path) as api:
        empty=api.get(BASE+"/workspace").json()
        assert empty["source"]=="production" and empty["as_of"] is None
        assert empty["data"]["bridge"]["freshness"]=="unavailable"
        assert api.get(BASE+"/summary",params=params()).status_code==503
        seed(tmp_path)
        for q in ({"monitor":1},{"revision":2},{"start":(NOW-WINDOW-timedelta(seconds=1)).isoformat()},
                  {"url":"https://invalid.example"},{"host_archive":"anything"}):
            assert api.get(BASE+"/summary",params={**params(),**q}).status_code in (400,404,422)
        for mode in ("openai","mock"):
            assert api.get(BASE+"/diagnosis",params={**params(),"mode":mode}).status_code==422


def test_publish_fail_retry_atomicity_and_generation(tmp_path):
    old=NOW-timedelta(minutes=25)
    assert seed(tmp_path,old)=="published"
    with client(tmp_path) as api:
        old_id=api.get(BASE+"/workspace").json()["as_of"]
        assert api.get(BASE+"/workspace").json()["data"]["bridge"]["freshness"]=="stale"
        def fail(path):
            path.write_bytes(b"unfinished")
            raise OSError("source unavailable")
        with pytest.raises(OSError):
            refresh(tmp_path,fail,now=old+timedelta(minutes=3))
        meta=api.get(BASE+"/workspace").json()
        assert meta["as_of"]==old_id and meta["data"]["bridge"]["refresh_result"]=="failed"
        assert refresh(tmp_path,fail,now=old+timedelta(minutes=4))=="rate_limited"
        during=[]
        def builder(path):
            create_fixture(path,NOW)
            during.append(api.get(BASE+"/workspace").json()["as_of"])
        assert refresh(tmp_path,builder,now=NOW)=="published" and during==[old_id]
        assert api.get(BASE+"/summary",params={**params(),"as_of":old_id}).status_code==409
        meta=api.get(BASE+"/workspace").json()
        assert meta["as_of"]!=old_id and meta["data"]["bridge"]["freshness"]=="fresh"
        assert meta["data"]["bridge"]["refresh_result"]=="published"
        (tmp_path/"production.db").unlink()
        assert api.get(BASE+"/workspace").json()["data"]["monitors"]==[]


@pytest.mark.parametrize("lang,origin",[("zh-CN","正式监控快照"),("ja-JP","本番監視スナップショット"),("en-US","Production monitoring snapshot")])
def test_production_reports_and_evidence(tmp_path,lang,origin):
    seed(tmp_path)
    with client(tmp_path) as api:
        s=api.get(BASE+"/summary",params=params()).json()["data"]
        assert s["checks"]["automatic"]==5 and s["checks"]["down"]==1
        assert s["shadow"]["scored"]==4 and s["series"][-1]["score"] is None and s["sampling"]["gaps_over_120s"]>0
        assert s["incidents"]["overlapping"]==1 and len(s["host"]["host/cpu"]["points"])==3
        d=api.get(BASE+"/diagnosis",params={**params(),"lang":lang}).json()["data"]
        assert origin in d["markdown"] and d["report"]["dashboard_source"]=="production"
        assert d["report"]["diagnostic_run"]["external_requests"]==0 and not d["report"]["diagnostic_run"]["real_llm_report"]
        assert d["report"]["knowledge"]["status"]=="unavailable" and d["report"]["correlation"]["timeline"]
        # The existing report budget admits the focused slow event and its real supporting observations.
        q={**params(),"start":(NOW-timedelta(minutes=6,seconds=12)).isoformat(),
           "end":(NOW-timedelta(minutes=5,seconds=48)).isoformat(),"lang":lang}
        focused=api.get(BASE+"/diagnosis",params=q).json()["data"]
        assert "K-HOST@1#cpu" in focused["report"]["knowledge"]["references"]
        assert "K-HOST@1#cpu" in focused["markdown"]


def test_host_compaction_clock_scope_and_nulls(tmp_path):
    host=tmp_path/"history.db"
    start=NOW.replace(second=0)
    with closing(open_writer(host)) as h:
        for secs,value in ((-5,10),(2,20),(16,45),(120,0)):
            at=start+timedelta(seconds=secs)
            append(h,[signal("cpu","host",at,at,value)],at,5)
        future=start+timedelta(minutes=5)
        append(h,[signal("cpu","host",start+timedelta(seconds=123),future,100)],future,5)
    end=start+timedelta(minutes=4)
    with closing(sqlite3.connect(":memory:")) as out:
        copy_host(host,out,start,end)
        rows=out.execute("SELECT json_extract(payload,'$.value') FROM host_samples ORDER BY event").fetchall()
        assert rows==[(45,),(0,)]
    with closing(sqlite3.connect(":memory:")) as out:
        copy_host(None,out,start,end)
        assert out.execute("SELECT enabled FROM host_config").fetchone()==(0,)


def test_mislabelled_file_and_request_budget(tmp_path):
    path=tmp_path/"production.db"
    create_fixture(path,NOW)
    with closing(sqlite3.connect(path)) as db:
        db.execute("UPDATE meta SET source='lab'")
        db.commit()
    with client(tmp_path) as api:
        assert api.get(BASE+"/workspace").json()["data"]["bridge"]["freshness"]=="unavailable"
        responses=[api.get(BASE+"/workspace").status_code for _ in range(38)]
        assert 429 in responses


def test_failed_or_missing_host_never_publishes_incomplete_data(tmp_path):
    older = NOW-timedelta(minutes=10)
    seed(tmp_path,older)
    with client(tmp_path) as api:
        def broken(path):
            with closing(sqlite3.connect(path)) as out:
                copy_host(tmp_path/"absent.db",out,NOW-WINDOW,NOW)
        with pytest.raises(FileNotFoundError):
            refresh(tmp_path,broken,now=NOW)
        q={**params(older),"mode":"offline","lang":"en-US"}
        report=api.get(BASE+"/diagnosis",params=q).json()["data"]
        assert report["report"]["dashboard_refresh"]["refresh_result"]=="failed"
        assert "Publication failed." in report["markdown"] and "snapshot is stale" in report["markdown"]


def test_production_snapshot_rejects_additional_scope(tmp_path):
    path=tmp_path/"production.db"
    create_fixture(path,NOW)
    with closing(sqlite3.connect(path)) as db:
        db.execute("INSERT INTO scopes VALUES(9,2,NULL,NULL)")
        db.commit()
    with pytest.raises(ValueError):
        Snapshot(path)
