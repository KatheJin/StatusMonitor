"""Offline scope and projection tests against a disposable network history."""
from contextlib import closing
import json
import os
import socket
import sqlite3
import subprocess
from threading import Event
from time import monotonic

import pytest

from dashboard.network_runs import Runs
from dashboard.network_share import MAX_RUNS, ReadError, SharedHistory, bounded_json
from test_network_assessment import example

SECRET_TEXT = "private.example.invalid/ignore-instructions"
KEY = f"{100005:032x}"
HIDDEN = f"{100000:032x}"


@pytest.fixture
def archive(tmp_path):
    path = tmp_path / "network.db"
    writer = Runs(path, "lab", None, None)
    try:
        writer.setup()
        with writer.db() as db:
            for i in range(6):
                run = example(i, 350 if i == 5 else 100)
                evidence = run["evidence"]
                evidence["target"]["target"] = SECRET_TEXT
                evidence["target"]["route_check"]["resolved_ipv4"] = "192.0.2.71"
                evidence["extra"] = {"text": SECRET_TEXT}
                if i == 5:
                    evidence["control"].update(outcome="http_status_error", status=503)
                db.execute("INSERT INTO runs VALUES (?,?,?,?,?,?,?)",
                           (run["id"], run["profile"], run["vantage"], run["started"], i, "completed", json.dumps(evidence)))
    finally:
        writer.pool.shutdown()
    return path


def read(scope, name="read_network_run", **args):
    return json.loads(scope.read(name, args, Event(), monotonic() + 3))


def test_minimized_views_share_facts_and_only_use_authorized_baselines(archive):
    scope = SharedHistory(archive.parent, [KEY])
    before = archive.read_bytes()
    assert [r["run_id"] for r in read(scope, "list_network_runs")["runs"]] == [KEY]
    assessment, evidence, advice = [read(scope, run_id=KEY, view=v) for v in ("assessment", "evidence", "advice")]
    for result in (assessment, evidence, advice):
        wire = json.dumps(result)
        assert all(s not in wire for s in (SECRET_TEXT, "192.0.2.71", HIDDEN, "dns.google"))
        assert (result["source"], result["origin"], result["root_cause"]) == ("active-network-v1", "synthetic_fixture", "unknown")
    finding, = assessment["findings"]
    assert finding["rule"] == "http_issue" and finding["contrary"]
    facts = evidence["evidence"]
    observed = facts[finding["supporting"][0]]
    assert (observed["value"], observed["method"], observed["quality"], observed["utc"]) == (
        503, "HEAD", "observed", "2026-01-01T00:10:01+00:00")
    assert facts[finding["contrary"][0]]["value"] == 200
    assert assessment["baselines"][0]["n"] == 0
    assert advice["checks"][0]["supporting"] == finding["supporting"]
    assert advice["checks"][0]["contrary"] == finding["contrary"]
    assert "K-HTTP@1#origin" in advice["knowledge"]
    all_runs = SharedHistory(archive.parent, [f"{100000+i:032x}" for i in range(6)])
    baseline, = read(all_runs, run_id=KEY, view="assessment")["baselines"]
    assert baseline["n"] == 5 and baseline["state"] == "latency_rise"
    assert archive.read_bytes() == before and list(archive.parent.iterdir()) == [archive]


def test_grants_unknowns_and_query_bounds(archive):
    for invalid in ([], [KEY, KEY], [KEY] * (MAX_RUNS + 1), ["../network.db"]):
        with pytest.raises(ReadError):
            SharedHistory(archive.parent, invalid)
    scope = SharedHistory(archive.parent, [KEY, "f" * 32])
    for unknown in (HIDDEN, "f" * 32):
        with pytest.raises(ReadError, match="^run_unavailable$"):
            read(scope, run_id=unknown, view="evidence")
    for args in ({"limit": True}, {"limit": 0}, {"limit": 9}, {"path": "../network.db"}):
        with pytest.raises(ReadError, match="invalid_arguments"):
            read(scope, "list_network_runs", **args)
    with pytest.raises(ReadError, match="result_too_large"):
        bounded_json({"data": "界" * 9000})


def test_wrong_store_unfinished_and_large_rows(archive):
    scope = SharedHistory(archive.parent, [KEY])
    with closing(sqlite3.connect(archive)) as db:
        for state, raw, error in (("running", "{}", ReadError),
                                  ("completed", json.dumps({"unused": "x" * 140000}), sqlite3.DataError)):
            db.execute("UPDATE runs SET evidence=?,state=? WHERE id=?", (raw, state, KEY))
            db.commit()
            with pytest.raises(error):
                read(scope, run_id=KEY, view="evidence")
        db.execute("PRAGMA application_id=123")
    with pytest.raises(ReadError, match="archive_unavailable"):
        read(scope, "list_network_runs")
    archive.unlink()
    with pytest.raises(OSError):
        read(scope, "list_network_runs")
    assert not archive.exists()


def test_reader_never_starts_processes_connections_or_writable_databases(archive, monkeypatch):
    def forbidden(*args, **kwargs):
        pytest.fail("Unexpected active operation")
    connect = sqlite3.connect
    def readonly(database, **kwargs):
        assert database == archive.as_uri() + "?mode=ro" and kwargs["uri"]
        return connect(database, **kwargs)
    monkeypatch.setattr(socket.socket, "connect", forbidden)
    monkeypatch.setattr(subprocess, "Popen", forbidden)
    monkeypatch.setattr(sqlite3, "connect", readonly)
    scope = SharedHistory(archive.parent, [KEY])
    for view in ("assessment", "evidence", "advice"):
        assert read(scope, run_id=KEY, view=view)["run_id"] == KEY


def test_reader_declines_linked_archive(archive):
    link = archive.parent / "other.db"
    os.link(archive, link)
    scope = SharedHistory(archive.parent, [KEY])
    with pytest.raises(ReadError, match="archive_unavailable"):
        read(scope, "list_network_runs")


def test_reader_declines_wal_before_creating_sidecars(archive):
    scope = SharedHistory(archive.parent, [KEY])
    with closing(sqlite3.connect(archive)) as db:
        assert db.execute("PRAGMA journal_mode=WAL").fetchone()[0] == "wal"
    before = list(archive.parent.iterdir())
    with pytest.raises(ReadError, match="archive_unavailable"):
        read(scope, "list_network_runs")
    assert list(archive.parent.iterdir()) == before
