import json
from contextlib import closing
from time import time, sleep

import pytest

from desktop import monitor as m

HOST = dict(scope="host", consent=True, seconds=60, cadence=10, target="", budget=0)
PUBLIC = dict(HOST, scope="public", target="https://example.org/", budget=18)


class Fake:
    def sample(self, cadence, reset):
        return dict(values={"cpu": 80}, interfaces=[], interval=None if reset else cadence)

    def close(self):
        pass


def rows(path, sql):
    with closing(m.connect(path)) as db:
        return db.execute(sql).fetchall()


def wait_for_sample(mon):
    for _ in range(100):
        if rows(mon.path, "SELECT 1 FROM points WHERE id='%s'" % mon.key):
            return
        sleep(.02)
    pytest.fail("sampler did not publish")


def test_lifetime_and_retention(tmp_path, monkeypatch):
    path = tmp_path / "series.db"
    mon = m.Monitor(path, Fake)
    assert not mon.running()
    for _ in range(2):
        mon.start(HOST)
        wait_for_sample(mon)
        with pytest.raises(ValueError):
            mon.start(HOST)
        with pytest.raises(ValueError):
            mon.clear()
        mon.power("suspend")
        mon.power("resume")
        mon.stop.set()
        mon.thread.join(2)
        assert not mon.running()
    assert rows(path, "SELECT state,spent FROM sessions") == [("stopped", 0)] * 2
    with closing(m.connect(path)) as db, db:
        db.execute("UPDATE sessions SET state='running'")
        monkeypatch.setattr(m, "ROWS", 2)
        m.prune(db, time())
    recovered = m.Monitor(path, Fake)
    assert not recovered.running()
    assert rows(path, "SELECT DISTINCT state FROM sessions") == [("interrupted",)]
    assert rows(path, "SELECT kind FROM points ORDER BY seq") == [("suspend",), ("resume",)]
    with closing(m.connect(path)) as db, db:
        m.prune(db, time() + m.AGE + 10)
    assert rows(path, "SELECT id FROM sessions") == []
    recovered.clear()
    recovered.close()
    with pytest.raises(ValueError):
        recovered.start(HOST)


@pytest.mark.parametrize("change", [dict(consent=False), dict(budget=True), dict(cadence=5),
    dict(budget=100), dict(target="https://localhost/"), dict(target="https://example.org/?token=1"),
    dict(seconds=86400, cadence=15, budget=17280), dict(extra=True)])
def test_grant(change):
    with pytest.raises(ValueError):
        m.validate(PUBLIC | change)


def test_public_controls(monkeypatch, tmp_path):
    path = tmp_path / "series.db"
    mon = m.Monitor(path, Fake)
    calls = []
    def resolve(name):
        calls.append("dns")
        return dict(outcome="resolved", address="1.1.1.1", elapsed_ms=5)
    def transfer(*args):
        calls.append("head")
        return dict(status=503, quality="observed", http_up=False, outcome="http_status_error", timings={})
    monkeypatch.setattr(m.network, "resolve_a", resolve)
    monkeypatch.setattr(m.network, "target_result", transfer)
    monkeypatch.setattr(m, "echo", lambda ip: calls.append("echo") or dict(echo="timeout"))
    monkeypatch.setattr(m, "path_identity", lambda *args: (2, "private"))
    mon.start(PUBLIC)
    wait_for_sample(mon)
    mon.close()
    assert calls == ["dns", "echo", "head"]
    assert rows(path, "SELECT spent FROM sessions") == [(3,)]
    assert json.loads(rows(path, "SELECT data FROM points")[0][0])["network"]["status"] == 503
    monkeypatch.setattr(m.network, "resolve_a", lambda name: dict(outcome="resolved", address="127.0.0.1", elapsed_ms=1))
    with pytest.raises(m.End, match="scope"):
        m.probe(PUBLIC, None, lambda: None, None)
    assert m.echo is not None and len(calls) == 3


def test_switch_withholds_traffic(monkeypatch, tmp_path):
    mon = m.Monitor(tmp_path / "series.db", Fake)
    routes = iter([(1, ""), (2, "")])
    monkeypatch.setattr(m, "path_identity", lambda *a: next(routes))
    monkeypatch.setattr(m.network, "resolve_a", lambda *_: pytest.fail("unapproved path"))
    mon.start(PUBLIC)
    mon.thread.join(2)
    assert rows(mon.path, "SELECT state, spent FROM sessions") == [("route", 0)]


def test_gap_without_replay(tmp_path, monkeypatch):
    path = tmp_path / "series.db"
    mon = m.Monitor(path, Fake)
    clock = [time()]
    monkeypatch.setattr(m, "time", lambda: clock[0])
    monkeypatch.setattr(m, "monotonic", lambda: clock[0])
    def wait(delay):
        clock[0] += delay + (20 if delay and clock[0] == start else 0)
        return False
    start = clock[0]
    monkeypatch.setattr(mon.stop, "wait", wait)
    mon.start(HOST)
    mon.thread.join(2)
    assert rows(path, "SELECT kind FROM points ORDER BY seq") == [
        ("sample",), ("gap",), ("sample",), ("sample",), ("sample",)]
