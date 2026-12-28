"""Task ownership at the real writer boundary. All senders here are synthetic."""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import sqlite3
from threading import Barrier, Event
from time import monotonic

import pytest

from desktop import control as c, control_stdio as rpc, monitor as m, quality as q, quality_store as store


class Host:
    def sample(self, *_):
        return dict(values=dict(cpu=1), interfaces=[])

    def close(self):
        pass


def forbidden(*_):
    pytest.fail("Unexpected network operation")


@pytest.fixture
def owner(tmp_path, monkeypatch):
    monkeypatch.setattr(m, "path_identity", forbidden)
    monkeypatch.setattr(q.network, "resolve_a", forbidden)
    monkeypatch.setattr(q.network, "target_result", forbidden)
    monkeypatch.setattr(m, "echo", forbidden)
    mon = m.Monitor(tmp_path/"series.db", Host)
    control = c.Control(mon)
    control.native("controlEnable", {})
    try:
        yield control
    finally:
        control.native("controlDisable", {})
        mon.close()


def native(owner, action, **extra):
    p = owner.view()
    return owner.native("control"+action, dict(pair=p["pair"], revision=p["revision"], **extra))


def approve(owner):
    pair = owner.attach(1)
    assert native(owner, "Approve")["phase"] == "approved"
    return pair


def rows(mon):
    with closing(m.connect(mon.path)) as db:
        sessions = db.execute("SELECT state,spent FROM sessions ORDER BY rowid").fetchall()
        data = [r for d, in db.execute("SELECT data FROM q_raw") for r in store.unpack(d)]
        return sessions, data


def rehearsal(monkeypatch):
    sends = []
    first = Event()

    def echo(ip):
        assert ip == "127.0.0.1"
        sends.append(monotonic())
        first.set()
        return dict(echo="reply", rtt=1)
    monkeypatch.setattr(m, "echo", echo)
    return sends, first


REQUEST = {"request_id": "demo_1"}


def test_cancelling_local_analysis_cannot_stop_monitor(owner, monkeypatch):
    from desktop.diagnosis import Session
    from desktop.history_read import Archive

    entered = Event()
    def analysis(*args, **kwargs):
        entered.set()
        while True:
            kwargs["budget"].check()
            Event().wait(.005)
    monkeypatch.setattr(Archive, "select", analysis)
    mon = owner.monitor
    _, first = rehearsal(monkeypatch)
    mon.start(c.options("loopback"))
    assert first.wait(3)
    local = Session(mon.path)
    try:
        local.start("analysis", dict(question="when", key="1"*32, start=1, end=61))
        assert entered.wait(2)
        assert local.cancel("analysis")["state"] == "cancelled"
        assert mon.running() and not mon.stop.is_set()
        first.clear()
        assert first.wait(3)
    finally:
        local.cancel()
        mon.request_stop()
        mon.thread.join(3)
    assert rows(mon)[0][0][0] == "stopped"


def test_grants_are_neither_global_nor_durable(owner, monkeypatch):
    mon = owner.monitor
    clock = [monotonic()]
    monkeypatch.setattr(c, "monotonic", lambda: clock[0])
    p = owner.attach(1)
    old = owner.view()
    with pytest.raises(PermissionError):
        owner.attach(2)
    assert owner.call(p, rpc.START, REQUEST)["error"] == "approval_required"
    native(owner, "Cancel")
    assert "error" in owner.call(p, rpc.START, REQUEST)
    pending = owner.attach(2)
    with pytest.raises(ValueError):
        owner.native("controlApprove", old)
    clock[0] += 91
    assert not owner.current(pending)
    expired = approve(owner)
    with pytest.raises(ValueError):
        native(owner, "Approve")
    clock[0] += 30
    assert "error" in owner.call(expired, rpc.START, REQUEST)
    stale = approve(owner)
    owner.detach(stale)
    other = approve(owner)
    for p in (expired, stale, pending, None):
        assert "error" in owner.call(p, rpc.START, REQUEST)
    for args in (dict(REQUEST, consent=True), dict(REQUEST, preset="network60"),
                 dict(REQUEST, seconds=0), dict(REQUEST, refs=[]), {}, dict(request_id="a\n")):
        assert "error" in owner.call(other, rpc.START, args)
    owner.native("controlDisable", {})
    with pytest.raises(PermissionError):
        owner.attach(3)
    fresh = c.Control(mon)
    assert "error" in fresh.call(other, rpc.START, REQUEST)
    assert rows(mon) == ([], [])


def test_lost_reply_late_stop_and_manual_successor(owner, monkeypatch):
    mon = owner.monitor
    sends, first = rehearsal(monkeypatch)
    p = approve(owner)
    start = lambda _: owner.call(p, rpc.START, REQUEST)
    with ThreadPoolExecutor(max_workers=5) as pool:
        replies = list(pool.map(start, range(10)))
    assert first.wait(3)
    task = {"task_id": replies[0]["task_id"]}
    assert {r["task_id"] for r in replies} == {task["task_id"]} and mon.key != task["task_id"]
    assert owner.call(p, rpc.START, dict(REQUEST, preset="loopback")) == {"error": "conflict"}
    assert "error" in owner.call(p, rpc.START, dict(request_id="other"))
    for name in (rpc.STATUS, rpc.STOP):
        assert "error" in owner.call(p, name, dict(task_id=mon.key))
        assert "error" in owner.call(c.Pair(2, 0), name, task)
    assert owner.call(p, rpc.STOP, task)["state"] == "stopping"
    mon.thread.join(3)
    assert owner.call(p, rpc.STOP, task)["state"] == "stopped"
    assert start(0)["task_id"] == task["task_id"]
    sessions, samples = rows(mon)
    assert sessions == [("stopped", len(sends))]
    assert len(samples) == len({(r["role"], r["slot"]) for r in samples})
    assert len([r for r in samples if r["role"] != "host"]) == len(sends) <= 3
    # A has committed. Start B on the same Monitor, which reuses its stop signal.
    first.clear()
    mon.start(c.options("loopback"))
    assert first.wait(3)
    assert not mon.request_stop(p.job)
    assert owner.call(p, rpc.STOP, task)["state"] == "stopped"
    owner.native("controlDisable", {})
    assert mon.running() and not mon.stop.is_set()
    mon.request_stop()
    mon.thread.join(3)
    assert [s for s, _ in rows(mon)[0]] == ["stopped", "stopped"]


def test_manual_racing_two_clients(owner, monkeypatch):
    mon = owner.monitor
    rehearsal(monkeypatch)
    p = approve(owner)
    gate = Barrier(3)

    def launch(who):
        gate.wait(3)
        if who == "manual":
            try:
                return mon.start(c.options("loopback"))
            except ValueError:
                return {"error": "busy"}
        return owner.call(who, rpc.START, REQUEST)

    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(launch, ("manual", p, c.Pair(2, 0))))
    assert sum("error" not in r for r in results) == 1 and "error" in results[2]
    mon.request_stop()
    mon.thread.join(3)
    retry = owner.call(p, rpc.START, REQUEST)
    assert retry.get("task_id") == results[1].get("task_id")
    assert len(rows(mon)[0]) == 1


def test_revoke_with_in_flight_reply(owner, monkeypatch):
    mon = owner.monitor
    entered, release = Event(), Event()
    sends = []

    def slow(ip):
        assert ip == "127.0.0.1"
        sends.append(monotonic())
        entered.set()
        assert release.wait(3)
        return dict(echo="reply", rtt=2)

    monkeypatch.setattr(m, "echo", slow)
    p = approve(owner)
    owner.call(p, rpc.START, REQUEST)
    assert entered.wait(3)
    owner.detach(p)
    assert mon.running() and not mon.stop.is_set()
    with pytest.raises(PermissionError):
        owner.attach(2)
    disabled = owner.native("controlDisable", {})
    assert not disabled["enabled"] and not disabled["external"]
    assert mon.stop.is_set() and mon.running()
    release.set()
    mon.thread.join(3)
    assert rows(mon)[0] == [("stopped", len(sends))]
    assert 1 <= len(sends) <= 3
    assert "error" in owner.call(p, rpc.START, REQUEST)


def test_failed_start_and_write_do_not_retry(owner, monkeypatch):
    mon = owner.monitor
    sends, _ = rehearsal(monkeypatch)
    p = approve(owner)
    with monkeypatch.context() as mp:
        mp.setattr(store, "register", lambda *_: (_ for _ in ()).throw(sqlite3.OperationalError()))
        assert owner.call(p, rpc.START, REQUEST) == {"error": "consumed"}
    assert owner.call(p, rpc.START, REQUEST) == {"error": "consumed"}
    assert rows(mon) == ([], []) and sends == []
    owner.detach(p)
    p = approve(owner)
    monkeypatch.setattr(store.Writer, "__call__", lambda *_: (_ for _ in ()).throw(sqlite3.OperationalError()))
    reply = owner.call(p, rpc.START, REQUEST)
    mon.thread.join(4)
    final = owner.call(p, rpc.START, REQUEST)
    assert final["task_id"] == reply["task_id"] and final["state"] == "failed"
    assert rows(mon) == ([("unavailable", 0)], [])


def test_stdio_three_tools_only():
    from desktop.history_stdio import tools
    assert not {t["name"] for t in tools()} & {rpc.START, rpc.STATUS, rpc.STOP}
    calls = []

    def call(name, args):
        calls.append(name)
        return {"error": "approval_required"}

    protocol = rpc.Protocol("a"*12, call)

    def send(method, **params):
        return protocol.handle(dict(jsonrpc="2.0", method=method, id=1, params=params))

    assert "error" in send("tools/call", name=rpc.START, arguments=REQUEST)
    assert send("initialize", protocolVersion="2025-11-25")["result"]["protocolVersion"] == "2025-11-25"
    protocol.handle(dict(jsonrpc="2.0", method="notifications/initialized"))
    tools = send("tools/list")["result"]["tools"]
    assert [t["name"] for t in tools] == [rpc.START, rpc.STATUS, rpc.STOP]
    for t in tools:
        assert not t["inputSchema"]["additionalProperties"]
    for name, args in [(rpc.START, dict(REQUEST, consent=True)), (rpc.STOP, dict(task_id=123)),
                       ("list_sessions", {}), ("monitorStop", {}), (rpc.START, dict(request_id="x"*65))]:
        assert send("tools/call", name=name, arguments=args)["result"]["isError"]
    assert calls == []
    reply = send("tools/call", name=rpc.START, arguments=REQUEST)["result"]
    assert reply["isError"] and json.loads(reply["content"][0]["text"]) == {"error": "approval_required"}
    assert calls == [rpc.START]
    with pytest.raises(ConnectionError):
        rpc.safe(dict(error="approval_required", path="forbidden"))
