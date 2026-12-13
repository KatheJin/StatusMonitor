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
    mon.clear()
    with closing(m.connect(path)) as db:
        for table in ("q_minute","q_raw","q_profile"):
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
