"""No model, user profile contents, real probes or UI interaction in these tests."""
from contextlib import ExitStack
import json
import os
from types import SimpleNamespace

import pytest

from demo.offline.client_fixture import SyntheticOwner
from desktop import assistant, assistant_jobs, monitor, quality
from desktop.assistant import Assistant, COMPARE, CONNECTION, START, RESULT
from desktop.assistant_config import Link
from desktop.assistant_jobs import Jobs
from desktop.history_read import Budget, Unavailable
from desktop.history_stdio import handle

PIN = (1, "192.168.1.1", ("route",))
REQUEST = {"request_id": "only-once"}


def invoke(jobs, name=START, args=REQUEST, pid=100):
    return jobs.call(pid, dict(session="a"*32, name=name, args=args))


@pytest.fixture
def runner(tmp_path, monkeypatch):
    for key in ("CI", "GITHUB_ACTIONS"):
        monkeypatch.delenv(key, raising=False)
    mon = monitor.Monitor(tmp_path / "synthetic.db")
    jobs = Jobs(mon, background=True)
    started = []

    def start(options, owner, expected_pin):
        assert (options["seconds"], options["refs"], expected_pin) == (60, ["1.1.1.1", "8.8.8.8"], PIN)
        owner.worker = mon.thread = SimpleNamespace(is_alive=lambda: True)
        owner.key = mon.key = "a"*32
        mon.external = owner
        started.append(options)

    monkeypatch.setattr(quality, "initial_route", lambda: PIN)
    monkeypatch.setattr(mon, "start", start)
    yield jobs, started
    jobs.close()


def test_remote_cannot_arm_or_expand(runner):
    jobs, started = runner
    assert invoke(jobs)["error"] == "approval_expired"
    assert invoke(jobs, "assistantArm", {})["error"] == "not_owned"
    assert invoke(jobs, CONNECTION, {})["ready"] is False
    jobs.arm()
    assert invoke(jobs, CONNECTION, {})["approval"] == "one_check"
    assert invoke(jobs, START, REQUEST | {"seconds": 900})["error"] == "invalid"
    assert not started
    task = invoke(jobs)["task_id"]
    assert invoke(jobs)["task_id"] == task
    assert invoke(jobs, pid=200)["error"] == "busy"
    assert invoke(jobs, START, {"request_id": "another"})["error"] == "busy"
    assert invoke(jobs, RESULT, {"task_id": task}, 200)["error"] == "not_owned"
    assert not jobs.view()["permit"] and len(started) == 1
    with pytest.raises(ValueError):
        jobs.arm()


@pytest.mark.parametrize("case", ["deadline", "wall", "route", "suspend", "disarm", "revoke",
                                  "already_running", "registration", "ci"])
def test_invalidated_permit_never_dispatches(runner, monkeypatch, case):
    jobs, started = runner
    jobs.arm()
    if case == "deadline":
        monkeypatch.setattr(assistant_jobs, "monotonic", lambda: jobs.permit[1] + 1)
    elif case == "wall":
        monkeypatch.setattr(assistant_jobs, "time", lambda: jobs.permit[2] + 1)
    elif case == "route":
        monkeypatch.setattr(quality, "initial_route", lambda: (2, "192.168.1.1", ("changed",)))
    elif case == "suspend":
        jobs.monitor.power("suspend")
    elif case == "already_running":
        jobs.monitor.thread = SimpleNamespace(is_alive=lambda: True)
    elif case == "registration":
        jobs.registered = lambda: False
    elif case == "ci":
        monkeypatch.setenv("CI", "true")
    else:
        getattr(jobs, case)()
    assert "error" in invoke(jobs)
    assert not started


@pytest.fixture
def client(tmp_path):
    owner = SyntheticOwner(tmp_path / "lab")
    runtime = tmp_path / "runtime" / "python.exe"
    runtime.parent.mkdir()
    runtime.touch()
    link = Link(tmp_path / "lab", runtime, tmp_path / "profile", tmp_path / "config.toml")
    ticket = link.update(True)["env"]["STATUS_MONITOR_BINDING"]
    with ExitStack() as stack:
        yield Assistant(link, ticket, stack), owner


@pytest.mark.parametrize("failure", ["desktop_closed", "different_version", "control_unavailable"])
def test_history_independent_of_control(client, monkeypatch, failure):
    server, owner = client
    owner.grant("focus")

    def missing(*args):
        raise Unavailable(failure)

    monkeypatch.setattr(assistant, "exchange", missing)
    status = server.read(CONNECTION, {}, Budget())
    assert status["history"] == {"state": "shared", "shared_count": 1}
    assert status["live"]["state"] == failure and not status["live"]["ready"]
    error = handle(server, "tools/call", dict(name=START, arguments=REQUEST), Budget())
    result = json.loads(error["content"][0]["text"])
    assert error["isError"] and result["error"] == failure and result["recovery"]
    assert not result["fallback_allowed"]


@pytest.mark.parametrize("allow", [True, False])
def test_compare_requires_completed_owned_result_and_current_grant(client, monkeypatch, allow):
    server, owner = client
    owner.grant("focus", compare=allow, roles=["gateway"], latency=False)
    alias = server.read("list_sessions", {}, Budget())["sessions"][0]["alias"]
    task = {"task_id": "b"*32}
    query = dict(alias=alias, **task)
    summary = dict(active_s=60, rehearsal=False,
                   roles=dict(gateway=dict(valid=60, expected=60, p95=1), ref1=dict(expected=30)))
    monkeypatch.setattr(assistant, "exchange", lambda *a: dict(state="complete", summary=summary))
    with pytest.raises(Unavailable):
        server.read(COMPARE, query, Budget())
    server.read(RESULT, task, Budget())
    if allow:
        compared = server.read(COMPARE, query, Budget())
        assert compared["state"] == "compared"
        assert list(compared["roles"]) == ["gateway"]
        assert "p95" not in compared["roles"]["gateway"]
        summary["rehearsal"] = True
        with pytest.raises(Unavailable):
            server.read(COMPARE, query, Budget())
        summary["rehearsal"] = False
        owner.revoke()
    with pytest.raises(Unavailable):
        server.read(COMPARE, query, Budget())


@pytest.mark.skipif(os.name != "nt", reason="Windows named pipes")
def test_real_listener_without_renderer_poll(tmp_path):
    import subprocess
    import sys
    # Windows venv launchers redirect to a different process image. Run the probe
    # under the actual interpreter, as in the portable package. No identity bypass.
    script = ("import runpy,sys,pathlib; sys.path[:]= " + repr(sys.path) +
              "; runpy.run_path(sys.argv[1])['listener_probe'](pathlib.Path(sys.argv[2]))")
    subprocess.run([sys._base_executable, "-I", "-B", "-c", script, __file__, tmp_path],
                   env={**os.environ, "STATUS_MONITOR_PRACTICE": "1"},
                   check=True, timeout=20, creationflags=subprocess.CREATE_NO_WINDOW)


def listener_probe(tmp_path):
    from desktop.assistant_host import Host
    runs = SimpleNamespace(path=tmp_path/"History"/"network.db", monitor=monitor.Monitor(tmp_path/"temp.db"))
    host = Host(runs)
    host.link = Link(tmp_path, profile=tmp_path,
                     config=tmp_path/"mock.toml", practice=True)
    spec = host.link.update(True)
    try:
        host.activate()
        with ExitStack() as stack:
            server = Assistant(host.link, spec["env"]["STATUS_MONITOR_BINDING"], stack)
            status = server.read(CONNECTION, {}, Budget())
            assert status["live"].get("mode") == "desktop", status
            assert status["live"]["state"] in ("ready", "network_disabled")
            assert status["history"]["state"] == "unavailable"
    finally:
        host.close()
        runs.monitor.close()
