"""Replay synthetic windows only, with no access to an installed profile."""
from contextlib import closing
from types import SimpleNamespace

import pytest

from desktop import monitor, quality_store as store, quality_export as export
from scripts.quality_preview import ORIGIN, seed, quiet, delayed


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "series.db"
    monitor.setup(path)
    with closing(monitor.connect(path)) as db:
        yield SimpleNamespace(path=path), db


def report(archive, pattern, duration=60):
    mon, db = archive
    key = seed(db,mon.path,ORIGIN,duration,pattern,1)
    return store.history(mon,key,ORIGIN,ORIGIN+duration,single=True)


def test_different_peaks_are_never_a_matched_incident(archive):
    view = report(archive,delayed)
    assert view["step"] == 1
    assert view["findings"]["simultaneous"] == 0
    assert not view["findings"]["loss"]["rounds"]
    for role in ("gateway","ref1","ref2"):
        assert view["roles"][role]["maximum"] >= 140
        assert view["roles"][role]["noReply"] == 0
        assert sum(p["lanes"][role]["spikes"] for p in view["series"])==1


def test_low_rtt_does_not_hide_paired_silence(archive):
    view = report(archive,quiet)
    for role,misses,total in (("gateway",0,60),("ref1",10,30),("ref2",10,30)):
        lanes = [p["lanes"][role] for p in view["series"]]
        assert sum(r["timeout"]+r["unreachable"] for r in lanes)==misses
        assert sum(r["valid"] for r in lanes)==total
        assert view["roles"][role]["maximum"] < 15
    assert "ref2" not in view["series"][26]["peak"]
    assert view["series"][27]["lanes"]["ref1"]["expected"] == 0
    run = view["findings"]["loss"]["longest"]["both"]
    assert (run["count"],run["span"],run["coverage"]) == (10,18,20)
    assert run["gateway"]["reply"] == 10
    assert run["outcomes"]["unreachable/unreachable"] == 1
    assert "同轮连续" in view["diagnosis"]["zh-CN"][0]
    for lang,lines in view["diagnosis"].items():
        assert "UTC" in lines[1]
        csv=export.render(view,lang,True).decode("utf-8-sig")
        assert "nominal coverage" in csv and "+00:00" in csv and "timeout,unreachable" in csv
        assert "Demo" not in csv and view["sessions"][0]["id"] not in csv
        assert b"#c34622" in export.render(view,lang,False)


@pytest.mark.parametrize("breaker", [None,"permission","limit","offline",7])
def test_boundaries_and_unknowns(archive,breaker):
    def sample(role,s):
        if role=="gateway":
            return None if s==60 else "timeout" if s==58 else 2
        if role=="ref2" and s==64:
            return breaker
        return "timeout" if 56<=s<=66 else 6
    view=report(archive,sample,120)
    loss=view["findings"]["loss"]
    assert [r["count"] for r in loss["runs"]["both"]]==[4,1]
    assert loss["groups"]["both"]==1
    assert loss["longest"]["both"]["gateway"]=={"reply":2,"missing":1,"timeout":1}
    assert view["series"][64]["lanes"]["ref2"]["missing"]==int(breaker is None)
    assert view["series"][64]["lanes"]["ref2"]["unavailable"]==int(isinstance(breaker,str))


def test_legacy_replay_and_partial_minute(archive):
    mon,db=archive
    key=seed(db,mon.path,ORIGIN,60,quiet,1)
    block=store.unpack(db.execute("SELECT data FROM q_minute").fetchone()[0])
    del block["diagnostic"]["losses"]
    with db:
        db.execute("UPDATE q_minute SET data=?",(store.pack(block),))
    assert store.history(mon,key)["findings"]["loss"]["rounds"]["both"]==10
    with db:
        db.execute("DELETE FROM q_raw")
    old=store.history(mon,key)
    assert "不同轮次" in export.render(old,"zh-CN",False).decode()
    assert old["step"]==60 and len(old["series"])==1
    assert old["roles"]["ref1"]["streak"]==10
    assert not old["findings"]["loss"]["runs"]
    assert old["findings"]["loss"]["unknown"]==1
    assert old["series"][0]["lanes"]["ref2"]["valid"]==30
    part=store.history(mon,key,ORIGIN+5,ORIGIN+28)
    assert part["excluded"]==1 and part["series"][0]["source"]=="excluded"
    assert not part["series"][0]["peak"]
    assert "0/0" not in part["diagnosis"]["zh-CN"][0]


def test_all_missed_two_sessions_and_outside(archive):
    mon,db=archive
    for i in range(2):
        key=seed(db,mon.path,ORIGIN+60*i,60,lambda *_:"timeout",i+1)
    view=store.history(mon,key,ORIGIN-5,ORIGIN+130)
    assert view["inactive"]==[[ORIGIN-5,ORIGIN],[ORIGIN+120,ORIGIN+130]]
    assert [r["count"] for r in view["findings"]["loss"]["runs"]["both"]]==[30,30]
    assert view["roles"]["ref1"]["maximum"] is None
    assert all(not p["peak"] for p in view["series"])
    assert sum(p["lanes"]["gateway"]["valid"] for p in view["series"])==120


def test_long_presets_and_export_bounds(archive):
    mon,db=archive
    key=seed(db,mon.path,ORIGIN,3900,quiet,1)
    key2=seed(db,mon.path,ORIGIN+4500,1200,delayed,2)
    query=dict(key=key,start=ORIGIN,end=ORIGIN+3900,begin=0,finish=24,day="all",single=True)
    full=store.history(mon,**query)
    assert full["roles"]["gateway"]["expected"]==3900
    assert sum(p["lanes"]["ref1"]["valid"] for p in full["series"])==1950
    assert full["step"]==60
    assert store.history(mon,key2,ORIGIN+4500,ORIGIN+5700)["roles"]["gateway"]["expected"]==1200
    with pytest.raises(ValueError,match="raw_window"):
        export.samples(mon,query)
    assert len(export.samples(mon,dict(query,start=ORIGIN+300)).splitlines())>3600
