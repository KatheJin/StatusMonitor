"""Disposable synthetic archives for browser and aggregation tests. No collectors or listeners."""
from contextlib import closing
from datetime import datetime
import json
from pathlib import Path
import sys
from tempfile import TemporaryDirectory
from types import SimpleNamespace

from desktop import monitor, quality_store as store, timeline

ORIGIN = datetime(2026, 5, 4, 18, 10).timestamp()
SPEC = dict(scope="quality", seconds=0, cadence=2, hostStep=10, refs=["192.0.2.20","198.51.100.30"],
            custom="", site="", https=False, label="Demo", budget=7200)


def seed(db, path, epoch, duration, pattern, identifier):
    key = f"{identifier:032x}"
    db.execute("INSERT INTO sessions VALUES(?,?,'quality','Demo',2,0,7200,0,'stopped',?)",
               (key,epoch,epoch+duration))
    store.register(db,key,SPEC,(1,"gateway","fixture"),epoch)
    db.commit()
    writer = store.Writer(db,key,SPEC,epoch,path)
    batch = []
    for slot in range(duration):
        for i,role in enumerate(("gateway","ref1","ref2")):
            if i and slot%2:
                continue
            value = pattern(role,slot)
            if value is None:
                continue
            reply = isinstance(value,int)
            batch.append(dict(role=role,slot=slot,at=epoch+slot,ended=epoch+slot+.01,
                              status="reply" if reply else value,rtt=value if reply else None))
        if slot%10 == 0:
            batch.append(dict(role="host",slot=slot,at=epoch+slot,ended=epoch+slot+.01,status="host",
                              interval=10,values={"cpu":17+slot%7,"available_memory":2**32},interfaces=[]))
    writer(batch,len(batch))
    return key


def delayed(role, slot):
    target = ("gateway","ref1","ref2").index(role)
    if slot == (32,38,46)[target]:
        return 140+target*31
    return 2 + target*3 + (slot*7+target)%5


def quiet(role, slot):
    if role != "gateway" and 26 <= slot < 46:
        return "timeout" if slot != 40 else "unreachable"
    return 2+slot%3 if role=="gateway" else 6+(slot*5+(role=="ref1"))%7


def main():
    with TemporaryDirectory() as directory:
        path = Path(directory)/"series.db"
        monitor.setup(path)
        with closing(monitor.connect(path)) as db:
            # Simulate expired samples in one synthetic archive. Preserve only
            # the minute summaries, including one non-centred delay spike.
            old = seed(db,path,ORIGIN-1800,900,lambda role,i: delayed(role,i-180),5)
            with db:
                db.execute("DELETE FROM q_raw WHERE id=?", (old,))
            seed(db,path,ORIGIN,4320,lambda role,i: delayed(role,i%780),1)
            seed(db,path,ORIGIN+5100,1200,lambda role,i: quiet(role,i%420),2)
            seed(db,path,ORIGIN+7200,60,delayed,3)
            seed(db,path,ORIGIN+7500,60,quiet,4)
        mon=SimpleNamespace(path=path,error=None,running=lambda:False)
        print(json.dumps([timeline.series(mon),store.current(mon)]),flush=True)
        for line in sys.stdin:
            print(json.dumps(store.history(mon,**json.loads(line))),flush=True)


if __name__=="__main__":
    main()
