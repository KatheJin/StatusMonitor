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


def test_window_alignment_and_baseline(tmp_path):
    from desktop.timeline import series
    mon = m.Monitor(tmp_path / "series.db", Fake)
    # A rounded microsecond would exclude the point at t+100.
    t = int(time()) - 200 + .0000007152557373
    with closing(m.connect(mon.path)) as db, db:
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,0,'complete',?)",
                   ("b"*32, t, "public", PUBLIC["target"], 10, 200, 60, t+200))
        for i in range(20):
            if i in (12, 13):
                continue
            at = t + i*10
            net = dict(path="pin", quality="observed", http_up=i != 11,
                       outcome="http_status_error" if i == 11 else "http_ok",
                       status=503 if i == 11 else 200, elapsed_ms=200 if i == 10 else 50,
                       echo="timeout" if i == 11 else "reply", rtt=None if i == 11 else 2*i)
            m.point(db, "b"*32, at, "sample", dict(ended=at+1, values={"cpu":90 if i==11 else 2},
                                                   interfaces=[], network=net))
    v = series(mon, start=t+100, end=t+160)["view"]
    from desktop.series_report import prepare
    from reporting.network_advice import MODEL
    preview, local, options = prepare(mon.path, v["reportId"], MODEL, "en-US")
    assert options and preview["max_requests"] == 1
    assert local["bundle"]["window"]["overlap"] == 1
    assert local["bundle"]["window"]["samples"] == v["samples"] == 4
    assert "K-HOST@1#cpu" in local["bundle"]["knowledge"]
    assert "example.org" not in str(preview["body"]) and "b"*32 not in str(preview["body"])
    assert v["verdict"] == "mixed" and v["ok"] == 3 and v["errors"] == v["overlap"] == 1
    assert v["attempts"] == 4 and v["unanswered"] == 25 and v["pairs"] == 1 and v["jitter"] == 2
    assert v["baseline"] == dict(n=10, median_ms=50, limit_ms=100)
    assert v["issues"] == dict(cpu=1, latency_rise=1, http_issue=1, echo_missed=1)
    assert v["coverage"] == 66.7 and v["gap_count"] == 1
    assert [x["samples"] for x in v["comparison"]] == [6,4,4]
    with pytest.raises(ValueError):
        series(mon, start=t+300, end=t+320)
    assert series(mon)["view"]["baseline"]["n"] == 0


@pytest.mark.parametrize("reply_count", [0, 1, 120])
def test_https_and_echo_report_distinguish_all_partial_and_no_misses(reply_count):
    from desktop.timeline import analyze
    from desktop.series_report import assessment
    from reporting.network_advice import MODEL
    from reporting.network_plan import build

    rows = [dict(at=i*30, echo="reply" if i < reply_count else "timeout",
                 quality="observed", status=200, outcome="http_ok") for i in range(120)]
    session = dict(PUBLIC, cadence=30)
    view = analyze(session, rows, [], [], 0, 3600, [], [])
    assert (view["ok"], view["errors"], view["attempts"], view["replied"]) == (120, 0, 120, reply_count)
    data = assessment(session, view, rows)
    languages = ("zh-CN", "ja-JP", "en-US")
    for i, (none, partial) in enumerate((("均未收到", "部分 ICMP"), ("すべて無応答", "一部の ICMP"),
                                          ("No ICMP", "Some ICMP"))):
        preview, _, _ = build("c"*32, data, MODEL, languages[i])
        variant = preview["body"]["text"]["format"]["schema"]["properties"]["report"]["anyOf"][0]
        lead = variant["properties"]["text"]["pattern"]
        assert ("HTTPS" in lead and "120" in lead)
        assert (none in lead) == (reply_count == 0)
        assert (partial in lead) == (reply_count == 1)
        if reply_count < 120:
            assert lead.index("HTTPS") < lead.index("ICMP")


def test_missing_echo_is_not_loss():
    from desktop.timeline import analyze
    rows = [dict(at=i*10, echo="unknown", quality="observed", status=200, outcome="http_ok") for i in range(6)]
    v = analyze(PUBLIC, rows, [], [], 0, 60, [], [])
    assert v["attempts"] == 0 and v["unanswered"] is None
    assert v["verdict"] == "limited" and v["ok"] == 6
    assert not v["issues"]


def test_empty_windows_can_always_start_and_stop(tmp_path):
    from desktop.timeline import series
    from threading import Event
    ready = Event()
    class Blocked(Fake):
        def sample(self, cadence, reset):
            assert ready.wait(4)
            return super().sample(cadence, reset)
    mon = m.Monitor(tmp_path / "series.db", Blocked)
    assert series(mon)["sessions"] == []
    mon.start(HOST)
    try:
        initial = series(mon)
        assert initial["running"] and initial["view"]["samples"] == 0
        assert initial["view"]["verdict"] == "noData" and initial["view"]["cards"] == {}
    finally:
        ready.set()
        mon.stop.set()
        mon.thread.join(4)
    mon.clear()
    assert not series(mon)["running"] and series(mon)["sessions"] == []


def test_series_api_window_only(tmp_path, monkeypatch):
    (tmp_path / "ui").mkdir()
    monkeypatch.setattr("desktop.engine.ROOT", tmp_path)
    from fastapi.testclient import TestClient
    from desktop.engine import DesktopRuns, application, BASE
    runs = DesktopRuns(tmp_path / "network.db")
    runs.monitor = m.Monitor(tmp_path / "series.db", Fake)
    base = "http://127.0.0.1:18770"
    app = application(runs, 18770, "a"*64, {})
    with TestClient(app, base_url=base, client=("127.0.0.1", 4444)) as c:
        route = BASE + "/network-series"
        headers = {"X-Dashboard-Client":"dashboard-v1"}
        assert c.get(route, headers=headers).status_code == 403
        headers["X-Status-Window"] = "a"*64
        assert c.get(route, headers=headers).json()["sessions"] == []
        assert c.post(route, headers=headers).status_code == 405
        assert c.get(route + "?target=test", headers=headers).status_code == 400
        assert c.get(route, headers=headers | {"Origin":"http://example.invalid"}).status_code == 403
    runs.monitor.close()
    runs.pool.shutdown()


def test_power_stops_public_before_next_dispatch(tmp_path, monkeypatch):
    from threading import Event
    dispatch, resume = Event(), Event()
    def lookup(_):
        dispatch.set()
        assert resume.wait(3)
        return dict(outcome="resolved", address="1.1.1.1", elapsed_ms=8)
    monkeypatch.setattr(m, "path_identity", lambda *a: (1,"gateway"))
    monkeypatch.setattr(m.network, "resolve_a", lookup)
    monkeypatch.setattr(m, "echo", lambda *_: pytest.fail("dispatched after suspend"))
    mon = m.Monitor(tmp_path / "series.db", Fake)
    mon.start(PUBLIC)
    assert dispatch.wait(3)
    mon.power("suspend")
    mon.power("resume")
    resume.set()
    mon.thread.join(5)
    assert rows(mon.path, "SELECT state,spent FROM sessions") == [("power",1)]


def test_window_report_binds_counts_and_sources(tmp_path):
    from desktop.timeline import series
    from desktop.series_report import prepare
    from reporting.network_advice import MODEL
    from reporting.network_plan import publish
    from reporting.provider import OutputRejection
    mon = m.Monitor(tmp_path / "series.db", Fake)
    start = int(time()) - 61 + .0000007152557373
    with closing(m.connect(mon.path)) as db, db:
        db.execute("INSERT INTO sessions VALUES(?,?,?,?,?,?,?,?,?,?)",
                   ("c"*32, start, "public", PUBLIC["target"], 10, 60, 18, 18, "complete", start+60))
        for i in range(6):
            at, ok = start + 10*i, i != 2
            m.point(db, "c"*32, at, "sample", dict(
                values=dict(cpu=12 if ok else 93), ended=at+.1, interfaces=[],
                network=dict(quality="observed", dns="resolved", elapsed_ms=80, status=200 if ok else 503,
                             http_up=ok, outcome="http_ok" if ok else "http_status_error", echo="reply", rtt=3)))
    view = series(mon)["view"]
    for lang in ("zh-CN", "ja-JP", "en-US"):
        preview, local, options = prepare(mon.path, view["reportId"], MODEL, lang)
        assert preview["max_requests"] == 1
        assert local["bundle"]["window"]["samples"] == view["samples"] == 6
        assert local["bundle"]["window"]["overlap"] == 1
        assert "example.org" not in str(preview["body"])
    fields = preview["body"]["text"]["format"]["schema"]["properties"]["report"]["anyOf"][0]["properties"]
    report = {k:f["enum"][0] for k,f in fields.items() if "enum" in f}
    report.update(text=("In the selected window of 6 samples, 5 HTTPS checks succeeded and 1 failed. "
                        "Network issues and local pressure coincided in 1 sample. "
                        "During this test, the result was HTTP 503. Another request returned HTTP 200, "
                        "so a complete outage is unproven."),
                  advice=("One area to examine is the service or an intermediary. "
                          "Compare HTTP status codes for the same service around that time."),
                  limit="For now, these samples cannot establish long-term stability or a root cause.")
    assert publish(json.dumps(dict(report=report)), local, options)["state"] == "validated"
    for old, new in (("of 6", "of 9"), ("1 sample.", "2 samples."), ("1 failed.", "1 failed9")):
        with pytest.raises(OutputRejection, match="report_text"):
            publish(json.dumps(dict(report=dict(report, text=report["text"].replace(old,new)))), local, options)
    mon.clear()
    with pytest.raises(ValueError):
        prepare(mon.path, view["reportId"], MODEL, "en-US")


def test_only_adjacent_replies_contribute_to_variation():
    from desktop.timeline import analyze
    rows = [dict(at=t, echo="reply", rtt=rtt, quality="observed", status=200, outcome="http_ok")
            for t, rtt in ((0,10), (10,98), (20,100), (40,9), (50,10))]
    v = analyze(PUBLIC, rows, [], [], 0, 60, [], [])
    assert v["verdict"] == "rtt_jump" and v["issues"] == {"rtt_jump":1}
    assert v["gap_count"] == 1 and v["pairs"] == 3 and v["jitter"] == 2
