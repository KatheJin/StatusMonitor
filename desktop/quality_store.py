"""One writer, bounded minute blocks, rollups independent of the raw tier."""
from contextlib import closing
from datetime import datetime
from hashlib import sha256
import json
import math
import re
import shutil
from time import time
import zlib
import time as time_module

from desktop import monitor as m
from desktop import quality as q
from desktop.quality_stats import Totals, bad, summarize

DAY = 86400
RAW, EVIDENCE, TREND = 6*3600, 7*DAY, 30*DAY


def pack(value):
    return zlib.compress(json.dumps(value,separators=(",",":"),allow_nan=False).encode(), 3)


def unpack(data):
    decoder = zlib.decompressobj()
    block = decoder.decompress(data, 2**20)
    if not decoder.eof or decoder.unused_data:
        raise ValueError("block")
    return json.loads(block.decode("utf-8"))


def schema(db):
    db.execute("CREATE TABLE IF NOT EXISTS q_profile(id TEXT PRIMARY KEY REFERENCES sessions(id) "
               "ON DELETE CASCADE, cohort TEXT, config TEXT, latest REAL, seeds BLOB, evidence_until INTEGER)")
    db.execute("CREATE TABLE IF NOT EXISTS q_timing(id TEXT PRIMARY KEY REFERENCES sessions(id) "
               "ON DELETE CASCADE, setup_ms REAL, active REAL, drain_ms REAL)")
    db.execute("CREATE TABLE IF NOT EXISTS q_live(id TEXT REFERENCES sessions(id) ON DELETE CASCADE,"
               "slot INTEGER, at REAL, incidents BLOB, PRIMARY KEY(id,slot))")
    db.execute("CREATE INDEX IF NOT EXISTS q_live_age ON q_live(at)")
    db.execute("CREATE TABLE IF NOT EXISTS q_refresh(id TEXT REFERENCES sessions(id) ON DELETE CASCADE,"
               "ms INTEGER, bytes INTEGER)")
    for name in ("q_minute","q_raw"):
        db.execute(f"CREATE TABLE IF NOT EXISTS {name}(id TEXT REFERENCES sessions(id) ON DELETE CASCADE,"
                   "slot INTEGER, at REAL, incident INTEGER, data BLOB, PRIMARY KEY(id,slot))")
        db.execute(f"CREATE INDEX IF NOT EXISTS {name}_age ON {name}(incident,at)")
    db.execute("CREATE INDEX IF NOT EXISTS q_time ON q_minute(at)")


def prune(db, now):
    db.execute("DELETE FROM q_live WHERE at<?",(now-DAY-60,))
    db.execute("DELETE FROM q_raw WHERE incident=0 AND at<?",(now-RAW,))
    db.execute("DELETE FROM q_raw WHERE incident=1 AND at<?",(now-EVIDENCE,))
    db.execute("DELETE FROM q_minute WHERE at<?",(now-TREND,))
    # Free entire SQLite pages for reuse; keep a reserve for the next transaction.
    size = db.execute("PRAGMA page_size").fetchone()[0]
    for _ in range(12):
        pages = db.execute("PRAGMA page_count").fetchone()[0]-db.execute("PRAGMA freelist_count").fetchone()[0]
        if pages*size < m.CAP-4*1024**2:
            break
        if db.execute("DELETE FROM q_raw WHERE rowid IN (SELECT rowid FROM q_raw WHERE at<? "
                      "ORDER BY incident,at LIMIT 128)",(now-180,)).rowcount:
            continue
        if db.execute("DELETE FROM points WHERE seq IN (SELECT seq FROM points WHERE at<? "
                      "ORDER BY seq LIMIT 512)",(now-DAY,)).rowcount:
            continue
        if not db.execute("DELETE FROM q_minute WHERE rowid IN (SELECT rowid FROM q_minute WHERE at<? "
                          "ORDER BY at LIMIT 512)",(now-180,)).rowcount:
            db.execute("DELETE FROM points WHERE seq IN (SELECT seq FROM points ORDER BY seq LIMIT 256)")


def register(db, key, config, pin, start):
    spec = {k:v for k,v in config.items() if k != "consent"}
    group = dict(spec, route=q.route_key(pin))
    del group["seconds"]
    cohort = sha256(json.dumps(group,sort_keys=True).encode()).hexdigest()
    prior = db.execute("SELECT seeds FROM q_profile WHERE cohort=? AND latest>? AND seeds IS NOT NULL "
                       "ORDER BY latest DESC LIMIT 1",(cohort,start-EVIDENCE)).fetchone()
    db.execute("INSERT INTO q_profile VALUES(?,?,?,?,?,?)",
               (key,cohort,json.dumps(spec),start,prior[0] if prior else None,-1))


class Writer:
    def __init__(self, db, key, spec, start, path):
        self.db,self.key,self.spec,self.start,self.path = db,key,spec,start,path
        seeds,self.until = db.execute("SELECT seeds,evidence_until FROM q_profile WHERE id=?",(key,)).fetchone()
        recent = unpack(seeds) if seeds else {}
        self.baselines = {k:q.Baseline(recent.get(k,())) for k in q.ECHOES}
        self.last_prune = -1

    def arm(self, schedule):
        self.start = schedule.start
        with self.db:
            self.db.execute("UPDATE sessions SET start=? WHERE id=?", (self.start,self.key))
            self.db.execute("UPDATE q_profile SET latest=? WHERE id=?", (self.start,self.key))
            self.db.execute("INSERT INTO q_timing(id,setup_ms) VALUES(?,?)",(self.key,schedule.setup_ms))

    def __call__(self, batch, spent):
        by_minute = {}
        for row in batch:
            if row["role"] in self.baselines:
                self.baselines[row["role"]].mark(row)
            by_minute.setdefault(row["slot"]//60*60,[]).append(row)
        db,key = self.db,self.key
        # Windows wall time may lag the monotonic schedule by a timer tick.
        # Keep unmodified observations but cover the last committed slot in [start,end).
        latest = max(max(r["ended"],self.start+r["slot"]+.001) for r in batch)
        if self.spec["seconds"]:
            latest = min(latest,self.start+self.spec["seconds"])
        with db:
            db.execute("BEGIN IMMEDIATE")
            if max(by_minute) > self.last_prune:
                if shutil.disk_usage(self.path.parent).free < m.CAP:
                    raise m.End("storage")
                m.prune(db, latest)
                self.last_prune = max(by_minute)
            for slot, new in sorted(by_minute.items()):
                old = db.execute("SELECT data,incident FROM q_raw WHERE id=? AND slot=?",(key,slot)).fetchone()
                rows = (unpack(old[0]) if old else [])+new
                anomaly = any(bad(r) or r["status"] in ("offline","reconfirm") for r in rows)
                if anomaly and self.until < slot+60:
                    self.until = slot+60
                    db.execute("UPDATE q_raw SET incident=1 WHERE id=? AND slot BETWEEN ? AND ?",
                               (key,slot-60,slot+60))
                keep = int(slot <= self.until or bool(old and old[1]))
                stamp = self.start+slot
                summary = summarize(rows,self.spec,self.start,slot,slot+60)
                if summary["incidents"]:
                    db.execute("INSERT OR REPLACE INTO q_live VALUES(?,?,?,?)",
                               (key,slot,stamp,pack(summary["incidents"])))
                db.execute("INSERT OR REPLACE INTO q_raw VALUES(?,?,?,?,?)",(key,slot,stamp,keep,pack(rows)))
                db.execute("INSERT OR REPLACE INTO q_minute VALUES(?,?,?,?,?)",
                           (key,slot,stamp,int(anomaly),pack(summary)))
            seeds = pack({k:list(b.values) for k,b in self.baselines.items()})
            db.execute("UPDATE q_profile SET seeds=?,latest=max(latest,?),evidence_until=? WHERE id=?",
                       (seeds,latest,self.until,key))
            db.execute("UPDATE sessions SET spent=? WHERE id=?",(spent,key))


def include(at, day, begin, finish):
    dt = datetime.fromtimestamp(at)
    return (day=="all" or (dt.weekday()>=5)==(day=="weekend")) and (
        begin <= dt.hour < finish if begin < finish else dt.hour >= begin or dt.hour < finish)


def timeline_point(series, at, until, roles, stride, source, session):
    """Use true session boundaries. Never shift a minute into another wall-time bin."""
    previous = series[-1] if series else None
    if (not previous or previous["session"] != session or previous["until"] != at
            or previous["source"] != source or until - previous["at"] > stride):
        series.append(dict(bucket=len(series), at=at, session=session, source=source,
                           peak={}, lanes={}))
    point = series[-1]
    point["until"] = until
    for role, block in roles.items():
        if role not in q.ECHOES:
            continue
        lane = point["lanes"].setdefault(role, dict(expected=0, valid=0, reply=0, timeout=0,
            unreachable=0, missing=0, unavailable=0, spikes=0))
        counts = block["counts"]
        valid = sum(counts.get(k, 0) for k in q.VALID)
        recorded = sum(counts.values())
        for key in q.VALID:
            lane[key] += counts.get(key, 0)
        lane["valid"] += valid
        lane["expected"] += block["n"]
        lane["missing"] += max(0, block["n"] - recorded)
        lane["unavailable"] += recorded - valid
        lane["spikes"] += block.get("spikes", 0)
        if block.get("rtt"):
            point["peak"][role] = max(point["peak"].get(role, 0), max(x for x, _ in block["rtt"]))


def seconds(series, rows, spec, epoch, left, right, session):
    index = {(r["role"], r["slot"]): r for r in rows}
    rates = q.lanes(spec)
    for slot in range(math.floor(left), math.ceil(right)):
        roles = {}
        for role in q.ECHOES:
            if role not in rates:
                continue
            due = slot >= left and slot % rates[role] == 0
            row = index.get((role, slot)) if due else None
            roles[role] = dict(n=int(due), counts={row["status"]:1} if row else {},
                spikes=int(bool(row and row.get("spike"))),
                rtt=[(row["rtt"],1)] if row and row["status"] == "reply" else [])
        timeline_point(series, epoch+max(slot,left), epoch+min(slot+1,right), roles, 1, "raw", session)


def history(mon, key="", start=None, end=None, day="all", begin=0, finish=24, single=False):
    if (mon is None or not isinstance(key,str) or not re.fullmatch("[a-f0-9]{32}",key)
            or day not in ("all","weekday","weekend") or type(single) is not bool
            or type(begin) is not int or type(finish) is not int
            or any(v is not None and type(v) not in (int,float) for v in (start,end))
            or not 0 <= begin < 24 or not 0 <= finish <= 24 or begin==finish):
        raise ValueError("quality_window")
    with closing(m.connect(mon.path)) as db:
        selected = db.execute("SELECT cohort,config,s.start,s.end FROM q_profile p JOIN sessions s USING(id) "
                              "WHERE p.id=?",(key,)).fetchone()
        if not selected:
            raise ValueError("no_session")
        group,config,origin,stop = selected
        spec = json.loads(config)
        end = end if end is not None else stop or time()
        start = start if start is not None else max(origin,end-900)
        if not (0<=start<end<=time()+60 and end-start<=TREND+DAY):
            raise ValueError("time")
        # Cache only a single immutable, closed time window on its owning Monitor.
        # Running reports can change at any instant. Never reuse them for exports.
        cacheable = single and stop is not None and isinstance(mon,m.Monitor) and not mon.running()
        if cacheable:
            token = (key,start,end,day,begin,finish,mon.path.stat().st_mtime_ns,
                     time_module.tzname,time_module.daylight)
            saved = getattr(mon,"last_report",None)
            if saved and saved[0] == token:
                return saved[1]
        totals = Totals(spec)
        runs = db.execute("SELECT id,start,COALESCE(end,?),state FROM sessions JOIN q_profile USING(id) "
                          "WHERE cohort=? AND start<? AND (end IS NULL OR end>?) ORDER BY start",
                          (end,group,end,start)).fetchall()
        series, boundaries, sessions = [],[],[]
        stride = max(60,math.ceil((end-start)/600/60)*60)
        detail = end - start <= 600
        for sid,epoch,last,state in runs:
            if single and sid != key:
                continue
            lo,hi = max(0,start-epoch), min(end,last)-epoch
            if hi<=lo:
                continue
            sessions.append(dict(id=sid,fromTime=epoch+lo,toTime=epoch+hi,state=state))
            for pos in range(int(lo//60)*60,math.ceil(hi),60*256):
                # Bound read transactions so a month-long query never locks out the writer.
                top = min(pos+60*256,math.ceil(hi))
                blocks = dict(db.execute("SELECT slot,data FROM q_minute WHERE id=? AND slot>=? AND slot<?",
                                         (sid,pos,top)).fetchall())
                for slot in range(pos,top,60):
                    stamp = epoch+slot
                    if not include(max(start,stamp),day,begin,finish):
                        continue
                    left,right = max(lo,slot),min(hi,slot+60)
                    rows = None
                    source = "minute"
                    if slot not in blocks:
                        source = "missing"
                        block = summarize([],spec,epoch,left,right)
                    elif left>slot or right<slot+60:
                        raw = db.execute("SELECT data FROM q_raw WHERE id=? AND slot=?",(sid,slot)).fetchone()
                        if raw:
                            rows = unpack(raw[0])
                            block = summarize(rows,spec,epoch,left,right)
                        else:
                            if left==slot and epoch+right>=last and last<end+0.001 and state!="running":
                                # A closed session can end partway through its final block.
                                # The stored rollup has no measurements beyond that boundary.
                                block = unpack(blocks[slot])
                                for role,step in q.lanes(spec).items():
                                    data=block["roles"][role]
                                    data["n"]=math.ceil((right-slot)/step)
                                    trimmed=[]
                                    for a,b,at,until in data["gaps"]:
                                        if a<right:
                                            last_due=min(b,slot+(data["n"]-1)*step)
                                            trimmed.append([a,last_due,at,epoch+last_due])
                                    data["gaps"]=trimmed
                                block["votes"]["uncertain"]=max(0,block["votes"].get("uncertain",0)-
                                    (60//spec["cadence"]-math.ceil((right-slot)/spec["cadence"])))
                                block["incidents"]=[[a,min(b,math.ceil(right)-1),t,min(u,last)]
                                                    for a,b,t,u in block["incidents"] if a<right]
                            else:
                                # Never leak out-of-window evidence from a rounded minute.
                                boundaries.append(stamp)
                                source = "excluded"
                                block = summarize([],spec,epoch,left,right)
                    else:
                        block = unpack(blocks[slot])
                    legacy = "losses" not in block.get("diagnostic", {})
                    if rows is None and source == "minute" and (detail or legacy):
                        old = db.execute("SELECT data FROM q_raw WHERE id=? AND slot=?", (sid,slot)).fetchone()
                        if old:
                            rows = unpack(old[0])
                            if legacy:
                                block = summarize(rows,spec,epoch,left,right)
                    totals.add(block,sid,max(start,stamp))
                    if detail and rows is not None:
                        seconds(series, rows, spec, epoch, left, right, len(sessions))
                    else:
                        timeline_point(series, epoch+left, epoch+right, block["roles"], stride, source, len(sessions))
        raw_from,raw_to = db.execute("SELECT min(at),max(at) FROM q_raw WHERE id=?",(key,)).fetchone()
        inactive = []
        cursor = start
        for session in sessions:
            if cursor < session["fromTime"]:
                inactive.append([cursor,session["fromTime"]])
            cursor = max(cursor,session["toTime"])
        if cursor < end:
            inactive.append([cursor,end])
        from desktop.quality_diagnosis import LANGUAGES, narrative
        report = dict(totals.finish(),sessions=sessions,inactive=inactive,series=series,step=1 if series and all(p["source"]=="raw" for p in series) else stride,config=spec,
                    start=start,end=end,day=day,begin=begin,finish=finish,excluded=len(boundaries),
                    rawFrom=raw_from,rawTo=raw_to)
        report["diagnosis"] = {lang:narrative(report,lang) for lang in LANGUAGES}
        if cacheable and mon.path.stat().st_mtime_ns == token[6]:
            with mon.lock:
                if not mon.running() and mon.path.stat().st_mtime_ns == token[6]:
                    mon.last_report = token,report
        return report


def current(mon):
    if mon is None:
        raise ValueError("unavailable")
    with closing(m.connect(mon.path)) as db:
        row = db.execute("SELECT s.id,s.start,s.scope,s.state,p.config,s.end FROM sessions s LEFT JOIN "
                         "q_profile p USING(id) ORDER BY s.rowid DESC LIMIT 1").fetchone()
        result = dict(running=mon.running(),problem=mon.error)
        if not row:
            return result
        key,start,scope,state,config,stop = row
        result.update(key=key,start=start,scope=scope,state=state,end=stop)
        if not config:
            return result
        spec = json.loads(config)
        midnight = datetime.now().replace(hour=0,minute=0,second=0,microsecond=0).timestamp()
        count,seconds,latest,tail = 0,0,None,None
        events = db.execute("SELECT id,slot,at,incidents FROM q_live WHERE at>=? AND id IN "
                            "(SELECT id FROM q_profile WHERE cohort=(SELECT cohort FROM q_profile WHERE id=?)) "
                            "ORDER BY at",(midnight-60,key)).fetchall()
        for sid,slot,stamp,data in events:
            for a,b,t,u in unpack(data):
                if u < midnight:
                    continue
                a = max(a,math.ceil(midnight-stamp)+slot)
                if tail != (sid,a-1):
                    count += 1
                    latest = max(t,midnight)
                seconds += b-a+1
                tail = (sid,b)
        samples = dict.fromkeys(q.lanes(spec))
        blocks = db.execute("SELECT slot,data FROM q_minute WHERE id=? ORDER BY slot DESC LIMIT 2",(key,)).fetchall()
        valid = 0
        for slot,data in reversed(blocks):
            for role,summary in unpack(data)["roles"].items():
                if role in q.ECHOES:
                    valid += sum(summary["counts"].get(k,0) for k in q.VALID)
                if "last" in summary:
                    samples[role] = summary["last"]
        first = blocks[-1][0] if blocks else 0
        observed_until = stop if stop is not None else db.execute(
            "SELECT latest FROM q_profile WHERE id=?", (key,)).fetchone()[0]
        scheduled = sum(max(0, math.ceil((observed_until-start-first)/step))
                        for k,step in q.lanes(spec).items() if k in q.ECHOES)
        result.update(recentCoverage=min(valid/scheduled,1) if scheduled else None,
                      addresses={k:v for k,v in q.targets(spec).items() if k in ("ref1","ref2","custom")})
        result.update(label=spec["label"],rehearsal=spec.get("rehearsal",False),
                      incidents=count,duration=seconds,latest=latest,samples=samples)
        return result
