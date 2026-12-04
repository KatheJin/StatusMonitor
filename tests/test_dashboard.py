from contextlib import closing
from datetime import timedelta
import asyncio
import sqlite3

import pytest
from fastapi.testclient import TestClient

from dashboard.api import BASE, create_app
from dashboard.data import Snapshot
from dashboard.demo import END, populate
from dashboard.service import Workspace
from reporting.evidence import Scope

HEAD = {"X-Dashboard-Client":"dashboard-v1"}


@pytest.fixture(scope="module")
def workspace(tmp_path_factory):
    path, host, paths = populate(tmp_path_factory.mktemp("dashboard"))
    return Workspace(Snapshot(path), host, paths)


@pytest.fixture
def api(workspace):
    with TestClient(create_app(workspace),base_url="http://127.0.0.1:8765",client=("127.0.0.1",1000),headers=HEAD) as c:
        yield c


def params(minutes=60, monitor=1, revision=2):
    return dict(monitor=monitor,revision=revision,start=(END-timedelta(minutes=minutes)).isoformat(),end=END.isoformat())


def test_workspace_and_stats(api):
    meta=api.get(BASE+"/workspace").json()
    assert meta["version"]=="dashboard-v1" and meta["source"]=="demo" and meta["data"]["read_only"]
    s=api.get(BASE+"/summary",params=params()).json()["data"]
    assert s["checks"]["automatic"]==56 and s["checks"]["down"]==4
    assert s["checks"]["availability"]==52/56 and s["sampling"]["coverage"]==56/60
    assert s["latency"]["valid_successes"]==52 and s["latency"]["p95_ms"]>500
    assert s["shadow"]["scored"]==54 and s["shadow"]["eligible"]==56
    assert [row["score"] for row in s["series"][-2:]]==[None,None]
    assert s["incidents"]["overlapping"]==1 and not s["paths"]
    assert s["host_archive"]["cadence_seconds"]==30 and s["host_archive"]["internal_gaps"]==1


def test_empty_and_paths(api):
    s=api.get(BASE+"/summary",params=params(monitor=3,revision=1)).json()["data"]
    assert s["checks"]["availability"] is s["latency"]["p50_ms"] is s["shadow"]["coverage"] is None
    assert not s["series"]
    edge=api.get(BASE+"/summary",params=params(monitor=2,revision=1)).json()["data"]
    endpoints=edge["paths"][0]["endpoints"]
    assert set(endpoints)=={"target","control"} and endpoints["target"]["latest"]["timings"]["dns_ms"] is None


def test_pagination_and_references(api):
    q={**params(),"limit":2}
    first=api.get(BASE+"/timeline",params=q).json()["data"]
    nextpage=api.get(BASE+"/timeline",params={**q,"cursor":first["next"]}).json()["data"]
    assert not {e["anchor"] for e in first["items"]}&{e["anchor"] for e in nextpage["items"]}
    for e in first["items"]:
        assert e["anchor"] in first["evidence"]
        for c in e["candidates"]:
            assert all(k in first["evidence"] for k in c["supporting"]+c["contradictory"])
    assert api.get(BASE+"/timeline",params={**q,"cursor":"unknown"}).status_code==422
    assert api.get(BASE+"/timeline",params={**q,"start":(END-timedelta(hours=2)).isoformat(),
                                           "cursor":first["next"]}).status_code==422


@pytest.mark.parametrize("lang",["zh-CN","ja-JP","en-US"])
def test_local_report_and_conditional_rag(workspace,lang):
    scope=Scope(1,2,END-timedelta(minutes=13),END-timedelta(minutes=12))
    result=asyncio.run(workspace.diagnosis(scope,lang,"mock"))
    r=result["report"]
    assert r["diagnostic_run"]["external_requests"]==0 and not r["diagnostic_run"]["real_llm_report"]
    assert not r["diagnostic_run"]["fallback"] and r["knowledge"]["status"]=="matched"
    assert any(c["code"]=="network_contention" for c in r["correlation"]["timeline"][0]["candidates"])
    assert r["knowledge"]["references"] and r["grounded_diagnosis"]["differential"]["rows"]
    assert result["view"]["lang"]==lang and result["markdown"].startswith("# ")
    assert r["dashboard_source"]=="demo" and r["version"]=="monitor-report-v1"
    assert {"zh-CN":"合成演示数据","ja-JP":"合成デモデータ","en-US":"Synthetic demo data"}[lang] in result["markdown"]


@pytest.mark.parametrize("query",[
    {"start":"2026-12-04T10:00:00"}, {"revision":44}, {"monitor":3},
    {"end":"2027-01-01T00:00Z"}, {"host_archive":"unapproved"}, {"url":"unapproved"}
])
def test_reject_bad_scope(api,query):
    r=api.get(BASE+"/summary",params={**params(),**query})
    assert r.status_code in {400,404,422}
    assert "unapproved" not in r.text


def test_http_boundary(api):
    for headers in ({"Origin":"https://other.invalid"},{"Host":"other.invalid"},{"Sec-Fetch-Site":"cross-site"},
                    {"X-Dashboard-Client":""},{"Origin":"http://localhost:8765"}):
        assert api.get(BASE+"/workspace",headers=headers).status_code==403
    for method in ("POST","DELETE","PATCH","OPTIONS"):
        assert api.request(method,BASE+"/workspace").status_code==405
    assert api.get(BASE+"/workspace?unknown=1").status_code==400
    assert api.get(BASE+"/diagnosis",params={**params(),"mode":"openai"}).status_code==422
    assert api.get(BASE+"/workspace").headers["Cache-Control"]=="no-store"
    assert api.get("/openapi.json").status_code==404


def test_kb_and_unavailable_sources(api,workspace,tmp_path):
    for lang in ("zh-CN","ja-JP","en-US"):
        rows=api.get(BASE+"/knowledge",params=dict(lang=lang,q="K-HOST")).json()["data"]
        assert rows and all(row["id"].startswith("K-HOST@") and row["sources"] for row in rows)
    assert api.get(BASE+"/knowledge?q=nomatch123").json()["data"]==[]
    bad=Workspace(workspace.snapshot,tmp_path/"absent",{(1,2):[tmp_path/"absent"]})
    result=bad.overview(Scope(1,2,END-timedelta(minutes=1),END))
    assert result["host_archive"]["status"]=="archive_absent"
    assert result["paths"][0]["status"]=="unavailable_or_scope_mismatch"


def test_snapshot_is_read_only(workspace):
    with closing(workspace.snapshot.open()) as db, pytest.raises(sqlite3.OperationalError):
        db.execute("UPDATE monitors SET active=0")
