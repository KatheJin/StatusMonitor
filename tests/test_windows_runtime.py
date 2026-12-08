import io
import json
import sqlite3
import subprocess
import tarfile
from contextlib import closing
from dataclasses import replace
from datetime import datetime, timedelta, timezone

import pytest

from reporting.host_history import APP_ID
from scripts import windows_runtime as rt


def container(name, state="exited"):
    return rt.Container("id-" + name, rt.SHADOW if name == "ai-worker" else rt.CORE,
                        name, "False", state, "healthy" if name in ("db", "api") else "",
                        "shadow-image" if name == "ai-worker" else "core-image",
                        rt.VOLUME if name == "db" else "")


@pytest.fixture
def deployment(monkeypatch):
    rows = {name: container(name) for name in rt.ORDER}
    extra, actions = [], []

    def docker(verb, *args, **kwargs):
        row = next(r for r in rows.values() if r.id == args[-1])
        if verb == "inspect":
            return (row.state + ("|" + row.health if "|" in args[1] else "")).encode()
        assert verb in ("start", "stop")
        if verb == "stop":
            assert args[:2] == ("--time", "-1" if row.service == "db" else "35")
        actions.append((verb, row.service))
        rows[row.service] = replace(row, state="running" if verb == "start" else "exited")
        return b""

    monkeypatch.setattr(rt, "inventory", lambda: (rows.copy(), extra))
    monkeypatch.setattr(rt, "docker", docker)
    monkeypatch.setattr(rt, "db_query", lambda db, sql: [[9, 1]] if "is_active" in sql else
                        ["s02_scope" if "shadow." in sql else "a02_incidents"])
    monkeypatch.setattr(rt, "deployed_head", lambda row, directory:
                        "s02_scope" if directory.startswith("shadow") else "a02_incidents")
    return rows, extra, actions


def test_partial_start_repeat_stop_and_repeat(deployment):
    rows, extra, actions = deployment
    rows["db"] = container("db", "running")
    extra.append(container("migrate"))
    assert rt.manage("Start")
    assert rt.manage("Start")
    assert rt.manage("StopCheck")
    assert rt.manage("Stop")
    assert rt.manage("Stop")
    assert actions == ([("start", n) for n in rt.ORDER[1:]] +
                       [("stop", n) for n in reversed(rt.ORDER)])


@pytest.mark.parametrize("bad", ["wrong volume", "other writer", "paused", "absent", "scope",
                                 "incompatible database", "incompatible image", "unhealthy db"])
def test_fail_closed_before_starting_writers(deployment, monkeypatch, bad):
    rows, extra, actions = deployment
    if bad == "wrong volume":
        rows["db"] = replace(rows["db"], volume="another-volume")
    elif bad == "other writer":
        extra.append(container("migrate", "running"))
    elif bad == "paused":
        rows["worker"] = container("worker", "paused")
    elif bad == "absent":
        del rows["prometheus"]
    elif bad == "unhealthy db":
        rows["db"] = replace(rows["db"], health="unhealthy")
    elif bad == "scope":
        original = rt.db_query
        monkeypatch.setattr(rt, "db_query", lambda db, sql: [[2, 1], [9, 1]] if "is_active" in sql else original(db, sql))
    elif bad == "incompatible database":
        monkeypatch.setattr(rt, "db_query", lambda db, sql: ["older"])
    else:
        monkeypatch.setattr(rt, "deployed_head", lambda *args: "newer")
    with pytest.raises(rt.RuntimeFailure):
        rt.manage("Start")
    assert actions in ([], [("start", "db")])


def test_shutdown_stops_before_db_after_failure(deployment, monkeypatch):
    rows, _, actions = deployment
    rows.update({n: container(n, "running") for n in rt.ORDER})
    original = rt.docker

    def docker(verb, *args, **kwargs):
        if verb == "stop" and args[-1] == rows["worker"].id:
            raise rt.RuntimeFailure("stop timed out")
        return original(verb, *args, **kwargs)

    monkeypatch.setattr(rt, "docker", docker)
    with pytest.raises(rt.RuntimeFailure, match="timed out"):
        rt.manage("Stop")
    assert ("stop", "db") not in actions and rows["api"].state == "running"


def test_discovery_by_project_service_and_oneoff(monkeypatch):
    lines = ["id|statusmonitor|db|False|running|healthy|image|" + rt.VOLUME,
             "job|statusmonitor|db|True|exited||image|"]

    def docker(verb, *args):
        if verb == "ps":
            return b"id job" if args[-1].endswith("=statusmonitor") else b""
        return "\n".join(lines).encode()

    monkeypatch.setattr(rt, "docker", docker)
    rows, extras = rt.inventory()
    assert list(rows) == ["db"] and extras[0].id == "job"
    lines.append(lines[0].replace("id|", "second|", 1))
    with pytest.raises(rt.RuntimeFailure, match="Ambiguous"):
        rt.inventory()


def test_engine_unavailable_is_not_empty_or_success(monkeypatch, capsys):
    def offline(*args, **kwargs):
        raise subprocess.CalledProcessError(1, args, stderr=b"private details")

    monkeypatch.setattr(rt.subprocess, "run", offline)
    monkeypatch.setattr(rt.sys, "argv", ["manager", "Status"])
    assert rt.main() == 2
    error = capsys.readouterr().err
    assert "Docker Desktop" in error and "private" not in error


def test_database_probe_is_read_only_and_noninteractive(monkeypatch):
    calls = []

    def docker(*args):
        calls.append(args)
        return b'[7]'

    monkeypatch.setattr(rt, "docker", docker)
    assert rt.db_query(container("db"), "SELECT 7") == [7]
    verb, _, options, target, *rest = calls[0]
    assert verb == "exec" and target == "id-db"
    assert "default_transaction_read_only=on" in options and "statement_timeout=3000" in options
    assert "-XqAtw" in rest[2] and rest[-1] == "SELECT 7"
    with pytest.raises(rt.RuntimeFailure, match="volume"):
        rt.db_query(replace(container("db"), volume="lab"), "SELECT 7")
    assert len(calls) == 1


def test_shadow_mismatch_keeps_shadow_off_without_stopping_core(deployment, monkeypatch):
    rows, _, actions = deployment
    original = rt.deployed_head
    monkeypatch.setattr(rt, "deployed_head", lambda row, directory:
                        "unexpected" if directory == "shadow/migrations" else original(row, directory))
    with pytest.raises(rt.RuntimeFailure, match="shadow migration head"):
        rt.manage("Start")
    assert actions == [("start", name) for name in rt.ORDER[:-1]]
    assert rows["ai-worker"].state == "exited"


@pytest.mark.parametrize(("second_parent", "valid"), [("base", True), ("unknown", False), (None, False)])
def test_read_deployed_graph_without_import(monkeypatch, second_parent, valid):
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w") as tar:
        for filename, source in [("__init__.py", ""), ("one.py", "revision='base'\ndown_revision=None"),
                                 ("two.py", f"raise AssertionError()\nrevision: str='current'\ndown_revision={second_parent!r}")]:
            buf = source.encode()
            entry = tarfile.TarInfo(filename)
            entry.size = len(buf)
            tar.addfile(entry, io.BytesIO(buf))
    monkeypatch.setattr(rt, "docker", lambda *args: data.getvalue())
    if valid:
        assert rt.deployed_head(container("worker"), "alembic") == "current"
    else:
        with pytest.raises(rt.RuntimeFailure):
            rt.deployed_head(container("worker"), "alembic")


@pytest.mark.parametrize(("age", "cursor", "failures", "prediction", "ok"),
                         [(60, 4, 0, "normal", True), (2, 4, 0, "insufficient_data", True),
                          (151, 4, 0, "normal", False), (1, 3, 0, "normal", False),
                          (0, 4, 1, "temporary_failure", False), (1, 4, 0, None, False)])
def test_collection_and_progress_are_separate(monkeypatch, age, cursor, failures, prediction, ok):
    monkeypatch.setattr(rt, "db_query", lambda *args: dict(id=4, checked="t", updated="t", age=age,
                                                            cursor=cursor, failures=failures, prediction=prediction))
    assert rt.collection(container("db")) is ok


@pytest.mark.parametrize(("age", "quality", "ok"), [(5, "ok", True), (120, "ok", False), (2, "missing", False)])
def test_host_evidence_is_from_archive(tmp_path, monkeypatch, age, quality, ok):
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path))
    path = tmp_path / "StatusMonitor/telemetry/history.db"
    path.parent.mkdir(parents=True)
    with closing(sqlite3.connect(path)) as db, db:
        db.execute(f"PRAGMA application_id={APP_ID}")
        db.execute("PRAGMA user_version=1")
        db.execute("CREATE TABLE signals(event,observed,metric,payload)")
        stamp = (datetime.now(timezone.utc) - timedelta(seconds=age)).isoformat()
        db.execute("INSERT INTO signals VALUES(?,?,?,?)", (stamp, stamp, "cpu", json.dumps({"quality": quality})))
    original = path.read_bytes()
    assert rt.host_sample() is ok
    assert path.read_bytes() == original
