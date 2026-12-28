"""Synthetic schedules only. No network, Windows counters or live routing."""
from contextlib import closing
from queue import Queue
from threading import Event

import pytest

from desktop import control as c, monitor as m, quality as q

PIN = (1, "192.168.1.1", "fixture")


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    def deny(*_):
        pytest.fail("External calls forbidden")
    monkeypatch.setattr(m, "echo", deny)
    monkeypatch.setattr(m, "path_identity", deny)
    monkeypatch.setattr(q.network, "resolve_a", deny)
    monkeypatch.setattr(q.network, "target_result", deny)


@pytest.mark.parametrize("preset,seconds,per_target", [
    ("loopback", 60, (60, 60, 60)), ("network60", 60, (60, 30, 30)), ("network900", 900, (900, 450, 450))])
def test_exact_plans(monkeypatch, preset, seconds, per_target):
    spec = c.options(preset)
    local = preset == "loopback"
    assert spec == dict(scope="quality", seconds=seconds, cadence=1 if local else 2,
                        hostStep=5, budget=180 if local else 7200, consent=True,
                        refs=[] if local else ["1.1.1.1", "8.8.8.8"], custom="", label="", site="", https=False)
    spec = q.validate(spec)
    clock, packets = [0.], []
    pin = q.REHEARSAL if local else PIN
    monkeypatch.setattr(m, "path_identity", lambda *_: PIN)
    monkeypatch.setattr(q, "monotonic", lambda: clock[0])
    monkeypatch.setattr(q, "time", lambda: clock[0])

    def send(ip):
        packets.append((clock[0], ip))
        return dict(echo="reply", rtt=1)

    class Timer(Event):
        def wait(self, delay):
            clock[0] += delay
            return self.is_set()

    monkeypatch.setattr(m, "echo", send)
    guard = q.Guard(pin, Timer(), Event(), seconds)
    for i, role in enumerate(("gateway", "ref1", "ref2")):
        clock[0] = 0.
        packets.clear()
        step = q.lanes(spec)[role]
        q.run_lane(role, step, spec, 0, 0, guard, Queue())
        target = "127.0.0.1" if local else (PIN[1], "1.1.1.1", "8.8.8.8")[i]
        assert packets == [(slot, target) for slot in range(0, seconds, step)]
        assert len(packets) == per_target[i]
    assert guard.spent == sum(per_target)


@pytest.mark.parametrize("change", ["power", "identity", "before", "ci"])
def test_confirmed_plan_binds_before_and_after_approval(change, tmp_path, monkeypatch):
    route = [PIN]
    monkeypatch.setattr(m, "path_identity", lambda *_: route[0])
    monkeypatch.delenv("GITHUB_ACTIONS", raising=False)
    monkeypatch.delenv("CI", raising=False)
    mon = m.Monitor(tmp_path/"series.db")
    owner = c.Control(mon)
    owner.native("controlEnable", {})
    p = owner.attach(1)
    old = owner.view()
    if change == "ci":
        monkeypatch.setenv("CI", "true")
        with pytest.raises(ValueError):
            owner.native("controlSelect", dict(old, preset="network60"))
        return
    preview = owner.native("controlSelect", dict(old, preset="network60"))
    assert preview["gateway"] == PIN[1] and preview["refs"] == list(c.REFERENCES)
    with pytest.raises(ValueError):
        owner.native("controlApprove", old)
    if change == "before":
        route[0] = (2, PIN[1], PIN[2])
        with pytest.raises(ValueError):
            owner.native("controlApprove", preview)
    else:
        owner.native("controlApprove", preview)
        with pytest.raises(ValueError):
            owner.native("controlSelect", dict(preview, preset="network900"))
        if change == "power":
            mon.power("suspend")
            mon.power("resume")
        else:
            route[0] = (1, PIN[1], "other")
    assert "error" in owner.call(p, "start_monitoring", {"request_id": "example"})
    with closing(m.connect(mon.path)) as db:
        assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)


def test_reconfirm_limits_and_stop_during_route_check(monkeypatch):
    route = [PIN]
    monkeypatch.setattr(m, "path_identity", lambda *_: route[0])
    guard = q.Guard(PIN, Event(), Event(), float("inf"))
    with pytest.raises(m.End, match="limit"):
        guard.reserve(m.RollingBudget(0))
    route[0] = (2, PIN[1], PIN[2])
    with pytest.raises(m.End, match="reconfirm"):
        guard.reserve(m.RollingBudget(1))
    route[0] = PIN
    with pytest.raises(m.End, match="reconfirm"):
        guard.reserve(m.RollingBudget(1))
    assert not guard.spent
    guard = q.Guard(PIN, Event(), Event(), float("inf"))
    signal = guard.cancelled = m.StopSignal()
    guard.lock = signal.admission

    def cancel(*_):
        signal.set()
        return PIN

    monkeypatch.setattr(m, "path_identity", cancel)
    with pytest.raises(m.End, match="stopped"):
        q.measure("ref1", c.options("network900"), guard, m.RollingBudget(1))
    assert not guard.spent
