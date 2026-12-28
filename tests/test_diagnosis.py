"""Selection and evidence tests against real temporary archives. No live profile or traffic."""
from contextlib import closing
from dataclasses import replace
import json
import sqlite3
import threading
from time import monotonic, sleep

import pytest

from demo.offline.archive import add, create, key
from demo.offline.client_fixture import A, B, minute
from desktop import diagnosis as d
from desktop.history_read import Archive
from reporting.agent.local import claims
from reporting.agent.types import Finish, RunBudget, ToolCall
from reporting.evidence_query import Counts, Pair, ROLES, Window, valid_pair


@pytest.fixture
def path(tmp_path):
    path = tmp_path / "series.db"
    create(path)
    return path


def seed(path, pattern=minute, *, no=1, at=A, duration=60, **options):
    with closing(sqlite3.connect(path)) as db, db:
        add(db, no, at, duration, pattern, **options)
    return dict(question="when", key=key(no), start=at, end=at+duration)


def actions(r):
    return [s["action"] for s in r["steps"]]


@pytest.mark.parametrize("change,reply,timeout,unknown", [
    (3, 11, 0, 0), (None, 10, 0, 1), ("offline", 10, 0, 1), ("timeout", 10, 1, 0)])
def test_minute_example(path, change, reply, timeout, unknown):
    data = seed(path, lambda r, s: change if (r,s) == ("gateway",16) else minute(r,s))
    before = path.read_bytes()
    result = d.analyze(path, data)
    assert result["state"] == "success"
    assert actions(result) == ["summary", "events"] + (["window"] if unknown else [])
    first, detail, *context = result["facts"]
    assert first["source"] == "synthetic" and first["joint"] == dict(
        rounds=11, reply=reply, timeout=timeout, unknown=unknown, unreachable=0)
    assert not first["groups"] and detail["groups"] == [dict(
        first=A+6, last=A+26, rounds=11, reply=reply, unknown=unknown, span=20, nominal=22)]
    assert first["roles"]["gateway"]["timeout"] == 2+timeout
    assert first["roles"]["gateway"]["missing"] == int(change is None)
    assert first["roles"]["gateway"]["unavailable"] == int(change == "offline")
    for role in ("ref1", "ref2"):
        assert first["roles"][role] == dict(planned=30, reply=19, timeout=10, unreachable=1,
                                            missing=0, unavailable=0)
    assert [e["at"]-A for e in detail["gateway_events"]] == ([16] if timeout else [])+[45,55]
    if context:
        assert (context[0]["start"], context[0]["end"]) == (A+6, A+27)
        assert context[0]["roles"]["gateway"]["planned"] == 21
    assert path.read_bytes() == before
    assert len({f["id"] for f in result["facts"]}) == result["calls"]
    count = d.analyze(path, dict(data, question="count"))
    assert actions(count) == ["summary"] and count["facts"][0]["id"] != first["id"]
    assert actions(d.analyze(path, dict(data, question="coverage"))) == ["summary"]
    assert "PRIVATE_LABEL" not in str(result) and data["key"] not in str(result)


@pytest.mark.parametrize("step", range(1,6))
def test_cross_day_scope_and_ties(path, step):
    base = B+.125
    first = 30 - 30 % step
    def pattern(role, slot):
        if role == "gateway":
            return 10
        if slot < 4 or slot >= 96:
            return "unreachable"
        return "timeout" if slot in (first, first+step, 60, 60+step) else 20
    data = seed(path, pattern, at=base, duration=120, cadence=step)
    result = d.analyze(path, dict(data, start=base+4, end=base+96))
    assert result["state"] == "success"
    groups = result["facts"][1]["groups"]
    assert [(p["first"]-base, p["last"]-base) for p in groups] == [(first,first+step),(60,60+step)]
    assert all((p["rounds"], p["span"], p["nominal"]) == (2,step,step*2) for p in groups)
    assert result["facts"][0]["roles"]["ref1"]["unreachable"] == 0
    w = Window("s1", 4, 96, ROLES, 1, 1)
    counts = tuple(Counts(k,2,2,0,0,0, observer="o1") for k in ROLES)
    pair = Pair(first,first+step,2,2,step,2*step)
    assert valid_pair(pair, counts, w, step)
    assert not valid_pair(pair, counts, w, step%5+1)
    assert not valid_pair(replace(pair, rounds=1), counts, w, step)


@pytest.mark.parametrize("mode", ["normal","one","separate"])
def test_zero_is_only_for_complete_observations(path, mode):
    def pattern(role, slot):
        if mode != "normal" and (role,slot) == ("ref1",2):
            return "timeout"
        if mode == "separate" and (role,slot) == ("ref2",4):
            return "unreachable"
        return 7
    result = d.analyze(path, seed(path, pattern))
    assert actions(result) == ["summary"]
    assert result["facts"][0]["joint"]["rounds"] == 0


@pytest.mark.parametrize("reason", ["minute","mixed","missing_block","boundary","empty","roles","incomplete","truncated"])
def test_abstain(path, reason):
    pattern = {"empty":lambda *_:None, "truncated":lambda *_:"timeout",
               "roles":lambda r,s: None if r=="ref2" else 3,
               "incomplete":lambda r,s: None if (r,s)==("ref2",6) else 3}.get(reason,minute)
    data = seed(path, pattern, duration=120, raw=reason not in ("minute","boundary"))
    if reason == "boundary":
        data["start"] += 1
    with closing(sqlite3.connect(path)) as db,db:
        if reason == "mixed":
            db.execute("DELETE FROM q_raw WHERE slot=60")
        if reason == "missing_block":
            db.execute("DELETE FROM q_minute WHERE slot=60")
    result = d.analyze(path, data)
    assert result["state"] == "insufficient"
    assert actions(result) == ["summary"] + (["events"] if reason=="truncated" else [])
    assert reason in result["limits"]
    assert all(f["joint"] is None and not f["groups"] for f in result["facts"])


def test_closed_scope_source_and_expiry(path):
    data = seed(path)
    other = seed(path, no=2, closed=False)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("UPDATE q_profile SET config=? WHERE id=?",
                   (json.dumps(dict(cadence=2,rehearsal=True)),key(1)))
    assert d.analyze(path, data)["facts"][0]["source"] == "loopback"
    for invalid in [other,dict(data,key=key(9)),dict(data,end=A+61),dict(data,end=A-1),
                    dict(data,roles=[]),dict(data,question="dns"),dict(data,sql="select")]:
        assert not d.analyze(path, invalid)["facts"]
    assert not d.analyze(path, data, current=lambda:False)["facts"]
    class NotAllowed:
        def decide(self,*args):
            pytest.fail("provider saw non-synthetic history")
    assert not d.analyze(path,data,provider=NotAllowed())["facts"]
    current=[True]
    def revoke(event):
        if event.ref:
            current[0]=False
    assert not d.analyze(path,data,sink=revoke,current=lambda:current[0])["facts"]


class Script:
    def __init__(self, *items):
        self.items = iter(items)

    def decide(self, view, wait):
        item = next(self.items)
        return item(view,wait) if callable(item) else item


def test_forbid_before_dispatch(path, monkeypatch):
    data = seed(path)
    original = Archive.read
    calls = []
    def record(*args, **kwargs):
        calls.append(1)
        return original(*args, **kwargs)
    monkeypatch.setattr(Archive, "read", record)
    for name in ("status","knowledge","gateway","dns","http","monitorStop","history","shell","sql"):
        assert d.analyze(path,data,provider=Script(ToolCall("id",name)))["state"] == "rejected"
    assert calls == []
    start = ToolCall("a","summary")
    result = d.analyze(path, dict(data, question="count"), provider=Script(start, ToolCall("b","events")))
    assert result["state"] == "rejected" and not result["facts"] and len(calls)==1
    for second in (ToolCall("b","summary"),ToolCall("a","events"),
                   ToolCall("b","window",(("end",60),("start",0))),
                   ToolCall("b","window",(("start",-1),("end",2))),
                   ToolCall("b","events",(("key",key(2)),)), Finish(),
                   lambda v,w: Finish(claims(v.observations))):
        calls.clear()
        result = d.analyze(path,data,provider=Script(start,second))
        assert result["state"] == "rejected" and not result["facts"] and len(calls)==1


def test_corrupt_and_late_read(path, monkeypatch):
    data = seed(path)
    original = Archive.read
    for field, value in [("cadence_s",4),("start",0),("reference",None),("pair",{}),("roles",{}),
                         ("source","other"),("resolution","minute")]:
        def wrong(*args, **kwargs):
            return {**original(*args, **kwargs),field:value}
        monkeypatch.setattr(Archive,"read",wrong)
        assert not d.analyze(path,data)["facts"], field
    monkeypatch.setattr(Archive,"read",original)
    def change(event):
        if event.terminal:
            with closing(sqlite3.connect(path)) as db,db:
                db.execute("DELETE FROM q_raw")
    assert not d.analyze(path,data,sink=change)["facts"]


def test_real_deadlines_and_budget(path):
    data = seed(path)
    def slow(view, wait):
        wait(3000)
        pytest.fail("deadline was ignored")
    for b in (RunBudget(step_ms=120),RunBudget(total_ms=160)):
        t = monotonic()
        result = d.analyze(path,data,budget=b,provider=Script(slow))
        assert monotonic()-t < 2 and result["state"]=="timeout" and not result["facts"]
    for b in (RunBudget(calls=1),RunBudget(rounds=2),RunBudget(tokens=0)):
        result = d.analyze(path,data,budget=b)
        assert result["state"]=="exhausted" and not result["facts"]


def test_cancel_duplicate_and_late_delivery(path, monkeypatch):
    data = seed(path)
    entered = threading.Event()
    original = Archive.read
    def blocking(*args, **kwargs):
        entered.set()
        while True:
            kwargs["budget"].check()
            sleep(.005)
    monkeypatch.setattr(Archive,"read",blocking)
    own = d.Session(path)
    own.start("one",data)
    assert entered.wait(2)
    with pytest.raises(ValueError):
        own.start("two",data)
    own.cancel("two")
    assert own.poll("one")["state"] == "running"
    t=monotonic()
    assert own.cancel("one")["state"] == "cancelled" and monotonic()-t<1
    assert not own.poll("one")["facts"]
    assert not any(t.name=="diagnosis" for t in threading.enumerate())
    monkeypatch.setattr(Archive,"read",original)
    own.start("two",data)
    own.active.thread.join(3)
    with closing(sqlite3.connect(path)) as db,db:
        db.execute("DELETE FROM q_raw")
    assert not own.poll("two")["facts"]
    assert own.active is None


def test_long_scope_prompts_for_narrowing(path):
    result = d.analyze(path, seed(path, lambda r,s: 1, duration=3660))
    assert result["state"] == "insufficient" and "narrow" in result["limits"]
    assert actions(result) == ["summary"] and result["facts"][0]["joint"] is None


def test_separate_writer_during_review(tmp_path):
    """A commit between queries invalidates the snapshot. The writer must finish independently."""
    from concurrent.futures import ThreadPoolExecutor
    from desktop import monitor
    from scripts.quality_preview import seed as write_session

    path = tmp_path/"series.db"
    monitor.setup(path)
    def write(number):
        with closing(monitor.connect(path)) as db:
            return write_session(db, path, A+number*120, 60, minute, number)

    data = dict(key=write(1), question="when", start=A+120, end=A+180)
    with ThreadPoolExecutor(max_workers=1) as pool:
        def commit(event):
            if event.ref and event.action == "summary":
                assert pool.submit(write, 2).result(timeout=2) == key(2)
        result = d.analyze(path, data, sink=commit)
    assert result["reason"] == "archive_changed" and not result["facts"]
    for no in (1,2):
        recovered = d.analyze(path, dict(data,key=key(no),start=A+120*no,end=A+120*no+60))
        assert recovered["facts"][0]["joint"]["reply"] == 11
