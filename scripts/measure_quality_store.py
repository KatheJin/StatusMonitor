"""Reproducible SQLite retention test. No network or installed paths."""
from contextlib import closing
from pathlib import Path
from random import Random
from tempfile import TemporaryDirectory
from time import perf_counter,time
from types import SimpleNamespace

from desktop import monitor as m, quality_store as store, quality as q
from desktop.quality_stats import summarize


def measure(days=32):
    with TemporaryDirectory() as directory:
        path=Path(directory)/"series.db"
        m.setup(path)
        start=int(time())-days*86400
        key="c"*32
        spec=dict(scope="quality",label="fixture",seconds=0,refs=["1.1.1.1","8.8.8.8"],custom="9.9.9.9",
                  cadence=1,hostStep=5,site="",https=False,budget=14400)
        random=Random(23)
        with closing(m.connect(path)) as db,db:
            db.execute("INSERT INTO sessions VALUES(?,?,'quality','fixture',1,0,14400,0,'running',NULL)",(key,start))
            store.register(db,key,spec,q.REHEARSAL,start)
            # 60 distinct minute templates. Replay to exercise actual page allocation and cleanup.
            blocks=[]
            for n in range(60):
                rows=[]
                for i in range(60):
                    for role in q.ECHOES:
                        timeout = n==30 and 20<=i<24 and role!="gateway"
                        rtt=random.randrange(1,5) if role=="gateway" else random.randrange(15,32)
                        rows.append(dict(role=role,slot=i,at=start+i+random.random()/100,
                            ended=start+i+.04,elapsed=random.randrange(15,32),status="timeout" if timeout else "reply",
                            rtt=None if timeout else rtt,baseline=20,threshold=35,spike=False))
                    if not i%5:
                        rows.append(dict(role="host",slot=i,at=start+i,ended=start+i+.01,status="host",interval=5,
                            values=dict(cpu=random.random()*20,available_memory=random.randrange(2**31,2**33),
                                        read_latency=random.random()*5,write_latency=random.random()*5,
                                        rx=random.randrange(1000000),tx=random.randrange(100000)),
                            interfaces=[dict(up=True,rx=random.randrange(10**10),tx=random.randrange(10**10))]))
                blocks.append((store.pack(rows),store.pack(summarize(rows,spec,start,0,60))))
            # Use actual slots/times for each rollup. Raw templates only model storage size.
            for hour in range(days*24):
                for i,(raw,packed) in enumerate(blocks):
                    slot=hour*3600+i*60
                    block=store.unpack(packed)
                    for b in block["roles"].values():
                        b["last"][0]+=slot
                        for k in ("first","tail"):
                            if k in b:
                                b[k][0]+=slot
                                b[k][1]+=slot
                        for k in ("events","streaks"):
                            for row in b.get(k,[]):
                                for j in range(len(row)):
                                    row[j]+=slot
                    for e in block["incidents"]:
                        for j in range(4):
                            e[j]+=slot
                    if block["incidents"]:
                        db.execute("INSERT INTO q_live VALUES(?,?,?,?)",(key,slot,start+slot,store.pack(block["incidents"])))
                    db.execute("INSERT INTO q_minute VALUES(?,?,?,?,?)",(key,slot,start+slot,int(i==30),store.pack(block)))
                    db.execute("INSERT INTO q_raw VALUES(?,?,?,?,?)",(key,slot,start+slot,int(29<=i<=31),raw))
                m.prune(db,start+hour*3600+3600)
                db.commit()
                if hour+1 in (24,168,720,768):
                    print("day",(hour+1)//24,"bytes",path.stat().st_size,
                          "minutes",db.execute("SELECT count(*) FROM q_minute").fetchone()[0],
                          "raw",db.execute("SELECT count(*) FROM q_raw").fetchone()[0],flush=True)
                assert path.stat().st_size <= m.CAP
        if days>=30:
            end=start+days*86400
            began=perf_counter()
            result=store.history(SimpleNamespace(path=path),key,end-30*86400,end)
            print("30-day seconds",round(perf_counter()-began,3),"incidents",result["incidents"],
                  "coverage",result["roles"]["ref1"]["coverage"])
            assert result["incidents"]==720 and result["roles"]["ref1"]["coverage"]==1


if __name__=="__main__":
    measure()
