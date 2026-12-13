from threading import Event
import queue

import pytest
from desktop import quality as q
from desktop import monitor as m


def options(**changes):
    return dict(dict(scope="quality", seconds=0, cadence=2, hostStep=10,
                     refs=["1.1.1.1","8.8.8.8"], custom="", site="", https=False,
                     consent=True, label="campus", budget=7200), **changes)


def test_authorization():
    assert q.lanes(q.validate(options())) == {"gateway":1,"ref1":2,"ref2":2,"host":10}
    for change in [dict(budget=7201), dict(consent=False), dict(https=True), dict(cadence=True),
                   dict(refs=["1.1.1.1","1.1.1.2"]),dict(refs=["localhost","8.8.8.8"]),
                   dict(refs=["192.168.0.1","1.1.1.1"]),dict(custom="8.8.8.8"),
                   dict(label="bad@label"),dict(extra=True),dict(site="https://localhost/")]:
        with pytest.raises(ValueError):
            q.validate(options(**change))


def test_no_dns_expansion_and_path_guard(monkeypatch):
    pin = (7, "192.168.1.1", "adapter")
    route = [pin]
    def identity(*args):
        if route[0] is None:
            raise m.End("offline")
        return route[0]
    monkeypatch.setattr(m,"path_identity",identity)
    calls = []
    def echo(ip):
        calls.append(ip)
        return {"echo":"reply","rtt":20}
    monkeypatch.setattr(m,"echo",echo)
    guard = q.Guard(pin,Event(),Event(),float("inf"))
    budget = m.RollingBudget(10)
    assert q.measure("ref1", options(), guard, budget)["rtt"] == 20
    route[0] = None
    with pytest.raises(m.End,match="offline"):
        q.measure("ref1", options(), guard, budget)
    route[0] = pin
    q.measure("ref1", options(), guard, budget)
    monkeypatch.setattr(q.network, "resolve_a", lambda _: dict(outcome="resolved", address="127.0.0.1"))
    assert q.measure("web", options(https=True,site="https://example.org/"), guard, budget)["status"] == "scope"
    route[0] = (8, pin[1], pin[2])
    for path in (route[0], pin):
        route[0] = path
        with pytest.raises(m.End,match="reconfirm"):
            q.measure("ref1", options(), guard, budget)
    assert calls == ["1.1.1.1"]*2 and guard.spent == 3


def test_spikes_and_slow_lane():
    assert q.next_slot(1, 4.8, 1) == 5
    assert q.next_slot(0, 0.8, 2) == 2
    for previous, spike in [(20,True),(55,False)]:
        b = q.Baseline([previous]*20)
        for _ in range(200):
            r = dict(status="reply", rtt=60)
            b.mark(r)
            assert r["spike"] is spike


def test_virtual_eight_days_no_catchup(monkeypatch):
    clock = [0.]
    class Stop:
        def wait(self, delay):
            clock[0] += delay
            if clock[0] == 10:
                clock[0] += 62
            return clock[0] >= 8*86400
    monkeypatch.setattr(q, "time", lambda:clock[0])
    monkeypatch.setattr(q, "monotonic", lambda:clock[0])
    guard = q.Guard(None, Stop(), Event(), float("inf"))
    class Host:
        def sample(self,*args):
            return dict(values={},interfaces=[])
    sink = queue.SimpleQueue()
    q.run_lane("host", 10, options(), 0, 0, guard, sink, Host())
    assert sink.qsize() == 8*8640 - 6
    assert [sink.get()["at"] for _ in range(3)] == [0,72,80]
