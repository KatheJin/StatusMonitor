from contextlib import closing
from types import SimpleNamespace
from time import time, sleep
from uuid import uuid4

import pytest

from desktop import monitor as m, quality_store as store, quality as q
from desktop.timeline import series

SPEC = dict(scope="quality",seconds=0,cadence=1,hostStep=5,refs=["1.1.1.1","8.8.8.8"],
            custom="",site="",https=False,consent=True,label="room",budget=10800)


def archive(db, path, epoch, label="room", rtt=20):
    key = uuid4().hex
    config = dict(SPEC,label=label)
    db.execute("INSERT INTO sessions VALUES(?,?, 'quality',?,1,0,10800,0,'running',NULL)",(key,epoch,label))
    store.register(db,key,config,(1,"gateway","pin"),epoch)
    db.commit()
    writer = store.Writer(db,key,config,epoch,path)
    rows = [dict(role=k,slot=i,at=epoch+i,ended=epoch+i+.02,status="reply",rtt=rtt)
            for k in q.ECHOES[:3] for i in range(60)]
    writer(rows,180)
    return key


def test_long_session_recovery_and_cross_session(tmp_path):
    path=tmp_path/"series.db"
    m.setup(path)
    now=time()
    with closing(m.connect(path)) as db,db:
        first=archive(db,path,now-9*86400)
        second=archive(db,path,now-150)
        archive(db,path,now-300,"other network")
        last=archive(db,path,now-61,rtt=60)
    mon=m.Monitor(path)
    assert series(mon)["current"]["state"]=="interrupted"
    assert store.current(mon)["samples"]["ref1"][2]==60
    view=store.history(mon,last,now-86400,now)
    assert [s["id"] for s in view["sessions"]]==[second,last]
    assert view["roles"]["ref1"]["spikes"]==60
    assert view["roles"]["ref1"]["valid"]==120
    with closing(m.connect(path)) as db:
        assert not db.execute("SELECT 1 FROM q_raw WHERE id=?",(first,)).fetchone()
        assert db.execute("SELECT 1 FROM q_minute WHERE id=?",(first,)).fetchone()
    assert store.history(mon,last,now-60,now-55)["roles"]["gateway"]["valid"]==5
    with pytest.raises(ValueError):
        store.history(mon,last,0,now)
    from desktop.quality_export import render
    for language in ("zh-CN","ja-JP","en-US"):
        html = render(view,language,False)
        assert b"<svg" in html and b"<script" not in html and b"room" not in html
        assert b"1.1.1.1" in html and last.encode() not in html
        csv = render(view,language,True)
        assert b"normalMean" in csv and b"room" not in csv
    from desktop.quality_export import samples
    query=dict(key=last,start=now-61,end=now,begin=0,finish=24,day="all",single=True)
    csv=samples(mon,query)
    assert len(csv.splitlines())==181 and b"baseline ms" in csv
    assert b"room" not in csv and last.encode() not in csv
    with pytest.raises(ValueError):
        samples(mon,dict(query,start=now-3601))
    prior=store.history(mon,first,now-10*86400,now)
    assert prior["roles"]["ref1"]["valid"]==180
    assert prior["roles"]["ref1"]["expected"]==180 and not prior["excluded"]
    mon.clear()
    with closing(m.connect(path)) as db:
        for table in ("q_minute","q_raw","q_profile","q_refresh","q_live","q_timing"):
            assert not db.execute("SELECT 1 FROM "+table).fetchone()


def test_isolated_lanes_and_manual_stop(tmp_path,monkeypatch):
    class Host:
        def sample(self,*args):
            return dict(values=dict(cpu=5),interfaces=[])
        def close(self):
            pass
    def echo(ip):
        assert ip=="127.0.0.1"
        return dict(echo="reply",rtt=1)
    monkeypatch.setattr(m,"echo",echo)
    mon=m.Monitor(tmp_path/"series.db",Host)
    key=mon.start(dict(SPEC,refs=[],seconds=60,budget=180))["session"]
    for _ in range(50):
        if store.current(mon)["samples"]["ref2"]:
            break
        sleep(.05)
    mon.stop.set()
    mon.thread.join(3)
    assert not mon.running()
    result=store.history(mon,key)
    assert result["config"]["rehearsal"] and result["roles"]["ref1"]["valid"]>=1
    assert series(mon)["current"]["state"]=="stopped"
    assert not result["votes"].get("clear")
    with closing(m.connect(mon.path)) as db:
        setup,active,drain=db.execute("SELECT setup_ms,active,drain_ms FROM q_timing").fetchone()
        assert setup>=0 and drain>=0 and active>0
        assert active==pytest.approx(mon.stop.requested-mon.schedule.origin)
        assert result["end"]-result["start"]==pytest.approx(active,abs=.00001)
    mon.clear()
    with closing(m.connect(mon.path)) as db:
        assert not db.execute("SELECT 1 FROM q_timing").fetchone()


def test_capacity_pressure_and_rolling_tiers(tmp_path,monkeypatch):
    path=tmp_path/"series.db"
    m.setup(path)
    now=time()
    with closing(m.connect(path)) as db,db:
        sid=archive(db,path,now-3600)
        # Exercise page pressure on the disposable fixture, never on a production store.
        import os
        for i in range(61,541):
            db.execute("INSERT INTO q_raw VALUES(?,?,?,?,?)",
                       (sid,i,now-4000+i,0,os.urandom(12000)))
        db.execute("INSERT INTO q_raw VALUES(?,?,?,?,?)",(sid,570,now-3500,1,b"evidence"))
        before=db.execute("SELECT count(*) FROM q_raw").fetchone()[0]
        monkeypatch.setattr(m,"CAP",8*1024**2)
        m.prune(db,now)
        assert db.execute("SELECT count(*) FROM q_raw").fetchone()[0]<before
        assert db.execute("SELECT data FROM q_raw WHERE slot=570").fetchone()[0]==b"evidence"
        m.prune(db,now+8*86400)
        assert db.execute("SELECT count(*) FROM q_raw").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM q_minute").fetchone()[0]==1
        m.prune(db,now+31*86400)
        assert db.execute("SELECT count(*) FROM q_minute").fetchone()[0]==0


def test_evidence_surrounds_event_and_stays_separate(tmp_path):
    path=tmp_path/"series.db"
    m.setup(path)
    start=time()-190
    with closing(m.connect(path)) as db,db:
        sid=archive(db,path,start)
        writer=store.Writer(db,sid,SPEC,start,path)
        writer([dict(role="gateway",slot=i,at=start+i,ended=start+i+.08,status=state,rtt=rtt)
                for i,state,rtt in [(60,"offline",None),(61,"reply",20),(120,"reply",20)]],181)
        assert db.execute("SELECT slot FROM q_raw WHERE incident=1 ORDER BY slot").fetchall()==[(0,),(60,),(120,)]
    view=store.history(SimpleNamespace(path=path),sid,start,start+121)
    assert view["roles"]["gateway"]["noReply"]==0 and view["incidents"]==1
    assert view["roles"]["gateway"]["events"][0]["recovery"]==start+61
    from datetime import datetime
    current=store.current(SimpleNamespace(path=path,error=None,running=lambda:False))
    if datetime.fromtimestamp(start+60).date()==datetime.now().date():
        assert current["incidents"]==1 and current["duration"]==1


def test_precise_windows_and_local_filters():
    from datetime import datetime
    monday=datetime(2026,12,14,19,10).timestamp()
    saturday=datetime(2026,12,12,11,10).timestamp()
    assert store.include(monday,"weekday",19,20)
    assert not store.include(monday,"weekday",20,19)
    assert store.include(saturday,"weekend",11,12)
    assert not store.include(saturday,"weekday",11,12)
    assert store.include(saturday,"all",20,19)


def test_routes_require_window_and_never_accept_targets(tmp_path,monkeypatch):
    from desktop.engine import DesktopRuns,application,BASE
    from fastapi.testclient import TestClient
    (tmp_path/"ui").mkdir()
    monkeypatch.setattr("desktop.engine.ROOT",tmp_path)
    runs=DesktopRuns(tmp_path/"network.db")
    runs.monitor=m.Monitor(tmp_path/"series.db")
    with closing(m.connect(runs.monitor.path)) as db,db:
        sid=archive(db,runs.monitor.path,time()-70)
    url="http://127.0.0.1:18770"
    headers={"X-Status-Window":"a"*64,"X-Dashboard-Client":"dashboard-v1"}
    with TestClient(application(runs,18770,"a"*64,{}),base_url=url,client=("127.0.0.1",4444)) as client:
        for endpoint in ("live","quality?key="+sid):
            route=BASE+"/network-"+endpoint
            assert client.get(route).status_code==403
            assert client.get(route,headers=headers).status_code==200
            assert client.post(route,headers=headers).status_code==405
        assert client.get(route+"&ip=1.1.1.1",headers=headers).status_code==400
    runs.monitor.close()
    runs.pool.shutdown()


def test_interrupted_last_slot_survives_coarse_wall_clock(tmp_path):
    path=tmp_path/"series.db"
    m.setup(path)
    start=time()-100
    with closing(m.connect(path)) as db,db:
        sid=archive(db,path,start)
        writer=store.Writer(db,sid,SPEC,start,path)
        writer([dict(role="ref1",slot=60,at=start+59.988,ended=start+59.988,status="reply",rtt=20)],181)
    mon=m.Monitor(path)
    session=series(mon)["current"]
    assert session["state"]=="interrupted"
    assert 60<session["end"]-start<60.01
    report=store.history(mon,sid)
    assert report["roles"]["ref1"]["valid"]==61
    assert report["roles"]["ref1"]["last"][0]==start+59.988
    mon.close()


def test_process_exit_preserves_committed_rows_without_rearming(tmp_path):
    import subprocess
    import sys
    from pathlib import Path
    from desktop.quality_export import samples

    path=tmp_path/"series.db"
    code="""
import os,sys,time
from desktop import monitor as m,quality_store as store
class Host:
    def sample(self,*args):
        return dict(values=dict(cpu=12),interfaces=[dict(up=True)])
    def close(self):
        pass

def echo(ip):
    assert ip=='127.0.0.1'
    return dict(echo='reply',rtt=1)
m.echo=echo
mon=m.Monitor(sys.argv[1],Host)
sid=mon.start(dict(scope='quality',seconds=60,cadence=1,hostStep=5,refs=[],custom='',site='',https=False,
                   consent=True,label='',budget=180))['session']
for _ in range(100):
    time.sleep(.1)
    if store.history(mon,sid)['roles']['ref1']['valid']>=3:
        if sys.argv[2]=='abrupt':
            os._exit(23)
        mon.close()
        assert not mon.running()
        sys.exit(0)
raise RuntimeError('fixture timeout')
"""
    for mode,code_expected,state in (("abrupt",23,"interrupted"),("normal",0,"stopped")):
        child=subprocess.run([sys.executable,"-B","-c",code,str(path),mode],
                             cwd=Path(__file__).resolve().parents[1],timeout=20)
        assert child.returncode==code_expected
        mon=m.Monitor(path)
        session=series(mon)["current"]
        assert session["state"]==state and not mon.running()
        query=dict(key=session["id"],start=session["start"],end=session["end"],
                   day="all",begin=0,finish=24,single=True)
        assert store.history(mon,**query)["roles"]["ref1"]["valid"]>=3
        assert samples(mon,query).count(b",ref1,")>=3
        mon.close()
    with closing(m.connect(path)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()==("ok",)
        assert db.execute("PRAGMA foreign_key_check").fetchall()==[]


def test_closed_report_reuse_is_scoped_and_clear_invalidates(tmp_path):
    path = tmp_path/"series.db"
    m.setup(path)
    at = time()-180
    with closing(m.connect(path)) as db,db:
        key=archive(db,path,at)
        db.execute("UPDATE sessions SET state='stopped',end=? WHERE id=?",(at+60,key))
    mon=m.Monitor(path)
    first=store.history(mon,key,at,at+60,single=True)
    assert store.history(mon,key,at,at+60,single=True) is first
    assert store.history(mon,key,at,at+60,single=False) is not first
    assert store.history(mon,key,at+20,at+30,single=True)["roles"]["ref1"]["valid"]==10
    mon.clear()
    assert mon.last_report is None
    with pytest.raises(ValueError):
        store.history(mon,key,at,at+60,single=True)
