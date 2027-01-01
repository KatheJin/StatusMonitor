"""027A. Disposable preferences, fixed observations, no real client or network."""
from contextlib import ExitStack
from datetime import datetime, timedelta
from io import BytesIO
import json
import os
from types import SimpleNamespace

import pytest

from demo.offline.client_fixture import SyntheticOwner
from desktop.assistant import Assistant, bounds, catalog, find
from desktop.assistant_config import Link, SERVER, parse
from desktop.assistant_jobs import Jobs
from desktop.assistant_turn import Turn, arguments, question
from desktop.history_read import Budget, Unavailable
from desktop.history_stdio import serve_history


def link_at(tmp_path, name="one", home=None):
    command = tmp_path / name / "runtime" / "python.exe"
    command.parent.mkdir(parents=True)
    command.touch()
    return Link(home or tmp_path/"data", command, tmp_path/"profile", tmp_path/"config.toml")


@pytest.mark.parametrize("initial", [
    b"", b'model = "example"\n', b'[mcp_servers.other]\r\nargs = ["example"]\r\n',
    '# comment\n[mcp_servers."example"]\ncommand = "テスト"'.encode(),
])
def test_register_and_restore(tmp_path, initial):
    link = link_at(tmp_path, "app with spaces")
    link.config.write_bytes(initial)
    spec = link.update(True)
    assert link.state(spec) == "ready"
    assert parse(link.config.read_bytes()) == (initial, spec)
    backup, = tmp_path.glob("*.bak")
    assert backup.read_bytes() == initial
    assert link.update(True) == spec and len(list(tmp_path.glob("*.bak"))) == 1
    moved = link_at(tmp_path, "新版")
    assert moved.state(spec) == "repair"
    new = moved.update(True)
    assert not link.valid(spec["env"]["STATUS_MONITOR_BINDING"])
    assert moved.state(new) == "ready"
    moved.update(False)
    assert link.config.read_bytes() == initial
    assert not moved.valid(new["env"]["STATUS_MONITOR_BINDING"])


@pytest.mark.parametrize("bad", [
    b"not valid", b"# Status Monitor desktop v1 (managed)",
    b"[mcp_servers.status-monitor-assistant]\ncommand = 'manual'",
])
def test_conflict_fails_closed(tmp_path, bad):
    link = link_at(tmp_path)
    link.config.write_bytes(bad)
    for activate in (True, False):
        with pytest.raises(ValueError):
            link.update(activate)
        assert link.config.read_bytes() == bad


def test_marker_failure_restores_original(tmp_path, monkeypatch):
    from desktop import assistant_config
    link = link_at(tmp_path)
    original = b"# unrelated\n[example]\nanswer=42\n"
    link.config.write_bytes(original)
    real = assistant_config.replace
    def deny(path, *args, **kwargs):
        if path == link.marker:
            raise PermissionError()
        real(path, *args, **kwargs)
    monkeypatch.setattr(assistant_config, "replace", deny)
    with pytest.raises(PermissionError):
        link.update(True)
    assert link.config.read_bytes() == original


def test_manual_change_and_hardlinks(tmp_path):
    link = link_at(tmp_path)
    link.update(True)
    changed = link.config.read_bytes().replace(b"105", b"123")
    link.config.write_bytes(changed)
    with pytest.raises(ValueError):
        link.update(False)
    assert link.config.read_bytes() == changed
    other = link.config.with_name("copy")
    os.link(link.config, other)
    with pytest.raises(ValueError):
        link.inspect()


def test_local_days_use_whole_granted_slots():
    now = datetime(2026, 3, 11, 8, 10)
    midnight = datetime(2026, 3, 11)
    for period, a, b in [("yesterday", -1, 0), ("today", 0, 1), ("last_7_days", -6, 1),
                         ("last_week", -9, -2), ("same_day_last_week", -7, -6)]:
        assert bounds({"period": period}, now.timestamp()) == tuple(
            (midnight+timedelta(days=n)).timestamp() for n in (a, b))
    t = (midnight-timedelta(hours=6)).timestamp()
    row = dict(alias="s12345678", start=t-10.5, end=t+121, grain_s=60, compare=False, roles=["gateway"])
    result = find([row], {"period": "yesterday_evening"}, now.timestamp())
    assert result["windows"][0]["start"] == 60
    assert not result["windows"][0]["full"]
    assert find([row], {"period": "today"}, now.timestamp())["coverage"] == "insufficient_shared_history"
    for args in ({}, {"period": "date"}, {"period": "date", "date": "2026-02-30"},
                 {"period": "today", "date": "2026-01-01"}, {"period": "all", "profile": "unexpected"}):
        with pytest.raises(Unavailable):
            bounds(args, now.timestamp())


def test_dual_authority_no_profile_scan(tmp_path):
    owner = SyntheticOwner(tmp_path/"lab")
    link = link_at(tmp_path, home=tmp_path/"lab")
    ticket = link.update(True)["env"]["STATUS_MONITOR_BINDING"]
    with ExitStack() as stack:
        assistant = Assistant(link, ticket, stack)
        assistant.online()
        def call(name, **kw):
            return assistant.read(name, kw, Budget())
        assert not call("find_sessions", period="all")["windows"]
        owner.grant("gap", roles=["gateway"], latency=False)
        row, = call("find_sessions", period="all")["windows"]
        assert row["roles"] == ["gateway"]
        summary = call("get_session_summary", alias=row["alias"])
        assert summary["roles"]["gateway"]["missing"] == 1
        assert "p95" not in summary["roles"]["gateway"]
        with pytest.raises(Unavailable):
            call("get_session_summary", alias=row["alias"], roles=["ref1"])
        owner.revoke()
        with pytest.raises(Unavailable):
            call("get_session_summary", alias=row["alias"])
        assert not call("list_sessions")["sessions"]
        link.update(False)
        with pytest.raises(Unavailable, match="connection_changed"):
            call("list_sessions")


def test_long_record_sections_boundaries(tmp_path):
    from desktop.assistant import Survey
    from desktop.history_read import Archive
    owner = SyntheticOwner(tmp_path/"lab")
    owner.grant("long", roles=["gateway"], latency=False)
    survey = Survey(owner.path, Archive(owner.monitor.path))
    alias = survey.list()[0]["alias"]
    def query(**extra):
        return survey.read("get_session_summary", {"alias": alias, "sections": True} | extra)
    part, last = query()["sections"]
    assert [part["start"], part["end"], last["end"]] == [0, 900, 1020]
    assert list(part["roles"]) == ["gateway"] and "maximum" not in part["roles"]["gateway"]
    assert part["roles"]["gateway"]["missing"] > 0
    assert query(start=120, end=840)["sections"][0]["start"] == 120
    for invalid in ({"sections": 1}, {"start": -1}, {"end": 1021}, {"roles": ["ref1"]}):
        with pytest.raises(Unavailable):
            query(**invalid)
    owner.revoke()
    with pytest.raises(Unavailable):
        query()


def test_handshake_precedes_sharing(tmp_path):
    link = link_at(tmp_path)
    ticket = link.update(True)["env"]["STATUS_MONITOR_BINDING"]
    requests = [dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18")),
                dict(method="notifications/initialized"), dict(id=2, method="tools/list")]
    with ExitStack() as stack:
        incoming = BytesIO(b"".join(json.dumps(dict(x,jsonrpc="2.0")).encode()+b"\n" for x in requests))
        replies = BytesIO()
        assert serve_history(Assistant(link, ticket, stack), incoming, replies) == 0
        assert json.loads(replies.getvalue().splitlines()[0])["result"]["serverInfo"]["version"] == Assistant.version
        value = json.loads(replies.getvalue().splitlines()[1])["result"]
        assert len(value["tools"]) == len(catalog()) == 13
        assert not (link.home/"History").exists()


def test_result_wait_does_not_block_stop():
    from threading import Event
    stopped = Event()
    class Waiting:
        monitor = True
        def read(self, name, args, budget):
            if name == "get_monitoring_result":
                assert stopped.wait(1)
                return {"state": "stopped"}
            assert name == "stop_monitoring"
            stopped.set()
            return {"state": "stopping"}
    messages = [dict(id=1, method="initialize", params=dict(protocolVersion="2025-06-18")),
                dict(method="notifications/initialized"),
                dict(id=2, method="tools/call", params=dict(name="get_monitoring_result")),
                dict(id=3, method="tools/call", params=dict(name="stop_monitoring"))]
    source = BytesIO(b"".join(json.dumps(dict(m, jsonrpc="2.0")).encode()+b"\n" for m in messages))
    sink = BytesIO()
    assert serve_history(Waiting(), source, sink) == 0
    received = {x["id"]: x["result"] for x in map(json.loads, sink.getvalue().splitlines())}
    assert json.loads(received[2]["content"][0]["text"]) == {"state": "stopped"}
    assert json.loads(received[3]["content"][0]["text"]) == {"state": "stopping"}


def test_analysis_requires_evidence_and_final_answer(tmp_path):
    alias = "s12345678"
    assert "Japanese" in question("ja-JP", alias)
    with pytest.raises(ValueError):
        question("zh-CN", "private user text")
    msg = dict(type="item.completed", item=dict(type="agent_message", text="example"))
    tool = dict(type="item.completed", item=dict(type="mcp_tool_call", status="completed",
                tool="get_session_summary", arguments=dict(alias=alias), server=SERVER,
                result=dict(content=[dict(type="text", text='{"roles":{"ref1":{"valid":2}}}')])))
    end = dict(type="turn.completed")
    for seq, target, accepted in (([msg, end], alias, False), ([tool, msg], alias, False),
                                   ([tool, msg, end], "s87654321", False), ([tool, msg, end], alias, True)):
        task = Turn(tmp_path)
        task.consume(map(json.dumps, seq), target)
        assert bool(task.answer) == accepted
    task.cancel()
    assert task.view() == {"phase":"cancelled"}
    for raw in ('{', '{}', '{"error":"denied","reference":"x"}',
                '{"roles":{},"alias":"s87654321","reference":"x"}'):
        tool["item"]["result"]["content"][0]["text"] = raw
        task = Turn(tmp_path)
        task.consume(map(json.dumps, [tool, msg, end]), alias)
        assert not task.answer
    args = arguments("codex", link_at(tmp_path).spec("0"*32))
    assert "--ignore-user-config" in args and 'forced_login_method="chatgpt"' in args
    assert "read-only" in args and "start_monitoring" not in str(args)


def test_request_ownership_and_native_stop(tmp_path, monkeypatch):
    from desktop import monitor, quality
    for key in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(key, raising=False)
    mon = monitor.Monitor(tmp_path/"series.db")
    jobs = Jobs(mon)
    pin = (1, "192.168.1.1", ("x",))
    monkeypatch.setattr(quality, "initial_route", lambda: pin)
    starts = []
    def start(options, owner, expected_pin):
        assert expected_pin == pin
        assert options["refs"] == ["1.1.1.1", "8.8.8.8"] and options["seconds"] == 60
        starts.append(options)
        owner.worker = mon.thread = SimpleNamespace(is_alive=lambda: True)
        owner.key = mon.key = "a"*32
        mon.external = owner
    monkeypatch.setattr(mon, "start", start)
    def invoke(name, args, pid=1):
        return jobs.call(pid, dict(session="a"*32, name=name, args=args))
    request = {"request_id":"one"}
    assert invoke("start_monitoring", request | {"host":"evil"})["error"] == "invalid"
    assert invoke("start_monitoring", request)["state"] == "awaiting_approval"
    jobs.decide(jobs.view()["pending"], False)
    assert invoke("start_monitoring", request)["error"] == "declined"
    request = {"request_id":"two"}
    assert invoke("start_monitoring", request)["state"] == "awaiting_approval"
    assert not starts
    jobs.decide(jobs.view()["pending"], True)
    task = {"task_id": invoke("start_monitoring", request)["task_id"]}
    assert invoke("start_monitoring", request)["task_id"] == task["task_id"]
    assert len(starts) == 1
    for name in ("stop_monitoring", "get_monitoring_result", "get_monitoring_status"):
        assert invoke(name, task, 2)["error"] == "not_owned"
    jobs.revoke()
    assert invoke("get_monitoring_result", task) == {"error": "sharing_stopped"}
    assert not mon.stop.is_set()
    assert invoke("stop_monitoring", task)["state"] == "stopping"
    assert mon.stop.is_set()
    jobs.close()


def test_existing_monitor_never_stopped(tmp_path, monkeypatch):
    from desktop import monitor
    mon = monitor.Monitor(tmp_path/"series.db")
    jobs = Jobs(mon)
    monkeypatch.setattr(mon, "running", lambda: True)
    response = jobs.call(21, dict(session="a"*32,name="start_monitoring",args={"request_id":"x"}))
    assert response == {"error":"already_monitoring"}
    jobs.close()
    assert not mon.stop.is_set()
