"""Deterministic UTC observations in a disposable, isolated SQLite database."""
from contextlib import closing
from datetime import datetime, timedelta, timezone
import math
from collections import deque

from dashboard.data import create
from ml.features import Check, extract_at
from shadow.scoring import load_model, predict
from reporting.host_history import open_writer, append, stamp
from reporting.network_path import VERSION, STAGES, archive, save, validate_plan, vantage
from reporting.signals import signal

END = datetime(2026, 12, 4, 12, tzinfo=timezone.utc)
START = END - timedelta(hours=6)
NIC = "nic-123456abcdef"


def populate(directory):
    path = directory / "observations.db"
    with closing(create(path, "demo", START, END)) as db:
        db.executemany("INSERT INTO monitors VALUES (?,?,?,?)", [
            (1,"Checkout API",2,1), (2,"Edge gateway",1,1), (3,"Inventory service",1,0)])
        db.executemany("INSERT INTO scopes VALUES (?,?,?,?)", [(1,2,1,None),(1,1,None,None),(2,1,None,None),(3,1,None,None)])
        model = load_model("fixed","v1",None,None)
        history = deque(maxlen=16)
        for i in range(360):
            at = START + timedelta(minutes=i, seconds=10)
            for monitor in (1,2):
                revision = 1 if monitor == 2 or i < 32 else 2
                if monitor == 1 and 319 <= i <= 322:
                    continue
                status = 503 if monitor==1 and i in (313,314,315,352) else 200
                ms = round(92 + 13*math.sin(i*.43) + 7*math.cos(i*2.63) + (i%7)*1.3, 2)
                if monitor==1 and i in (307,308,332,333,347):
                    ms += 460 + i%61
                authorized = monitor==1 and revision==2
                prediction = None
                score = threshold = None
                if authorized and i < 358:
                    check = Check(i*2+monitor,monitor,int(at.timestamp()*1_000_000),"automatic",
                                  revision,status==200,status,ms,None)
                    outcome = predict(model,extract_at(check,history))
                    history.append(check)
                    prediction, score, threshold = outcome.status, outcome.score, model.threshold
                db.execute("INSERT INTO checks VALUES (?,?,?,?,?,?,?,?,?,?,?)",
                           (i*2+monitor,monitor,revision,stamp(at),int(status==200),status,ms,None,prediction,score,threshold))
        db.execute("INSERT INTO incidents VALUES (1,1,2,?,?)",
                   (stamp(START+timedelta(minutes=315,seconds=10)),stamp(START+timedelta(minutes=318,seconds=10))))
        for metric, value in (("statusmonitor-worker/up",1),("statusmonitor-api/up",1),("statusmonitor-ai/up",1),
                              ("statusmonitor-ai/statusmonitor_ai_model_ready",1),("statusmonitor-ai/statusmonitor_ai_backlog",2)):
            db.execute("INSERT INTO runtime VALUES (?,?,?)",(metric,value,stamp(END-timedelta(seconds=8))))
        db.commit()
    host = directory / "host.db"
    with closing(open_writer(host)) as db:
        for slot in range(720):
            i = slot // 2
            if 319 <= i <= 322:
                continue
            at = START + timedelta(seconds=slot*30+5)
            busy = i in (307,308,332,333,347)
            samples = [signal("cpu","host",at,at,91 if busy else 26+8*math.sin(i)),
                       signal("available_memory","host",at,at,(5+math.sin(i/20)/3)*1024**3),
                       signal("write_latency","disk-total",at,at,32 if busy else 2+i%4,30),
                       signal("disk_write","disk-total",at,at,(2+i%4)*1024**2,30),
                       signal("rx",NIC,at,at,115_000_000 if busy else (3+i%5)*1024**2,30),
                       signal("tx",NIC,at,at,(1+i%3)*1024**2,30),
                       signal("rx_capacity",NIC,at,at,1_000_000_000),signal("link_up",NIC,at,at,1)]
            append(db,samples,at,30)
    paths = directory / "path.db"
    plan = dict(version=VERSION, monitor=2, revision=1, vantage=vantage(), endpoints={
        "target":dict(zone="loopback",url="http://127.0.0.1/"),"control":dict(zone="loopback",url="http://127.0.0.2/")})
    with closing(archive(paths, plan, validate_plan(plan))) as db:
        for i in range(360):
            for role in plan["endpoints"]:
                end = START + timedelta(minutes=i, seconds=5 if role=="target" else 6)
                timings = dict.fromkeys(STAGES)
                timings.update(tcp_ms=1.5,first_byte_ms=9.2,elapsed_ms=11.)
                save(db,role,dict(started=stamp(end-timedelta(milliseconds=11)),ended=stamp(end),observed=stamp(end),
                                  outcome="http_ok",status=200,reason=None,adapter=None,timings=timings))
    return path, host, {(2,1):[paths]}
