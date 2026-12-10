"""Isolated desktop controls and exact per-run scopes. No public probe or paid transport."""
import json
from threading import Event
from time import monotonic
from unittest.mock import patch

import pytest

from dashboard.network_reference import load_references
from dashboard.network_runs import Busy
from dashboard.network_share import ReadError
from desktop.engine import DesktopRuns, control
from desktop.features import DesktopShare, grant_reports, path_choice


@pytest.mark.parametrize("mode",["proxy:http://192.0.2.5:8080","proxy:socks5://127.0.0.1:1",
    "proxy:http://name@127.0.0.1:80","proxy:http://127.0.0.1:65536","vpn-once:0","vpn-once:2147483648","vpn-once:01"])
def test_reject_unbound_or_nonlocal_configuration(mode):
    with pytest.raises(ValueError):
        path_choice(mode)


@pytest.mark.parametrize("mode,expected,adapter,endpoints",[
    ("vpn-once:27","vpn-once",27,()),("proxy:socks5h://127.0.0.1:1080","path-once/socks5h",None,("socks5h://127.0.0.1:1080",)),
    ("proxy:http://127.0.0.1:8080","path-once/http",None,("http://127.0.0.1:8080",))])
def test_desktop_passes_only_approved_path_to_worker(tmp_path, mode, expected, adapter, endpoints):
    runs = DesktopRuns(tmp_path/"network.db")
    try:
        runs.setup()
        with patch.object(runs.pool,"submit") as submit:
            run = runs.start(mode)
            worker, key, plan, policy, index = submit.call_args.args
            assert worker == runs._run and key == run and plan == expected
            assert index == adapter and policy.endpoints == endpoints and not policy.allow_system
            assert runs.history()["items"][0]["profile"] == expected
            with pytest.raises(Busy):
                runs.start("internet-once")
        assert runs.history()["desktop_public_used"]
    finally:
        runs.pool.shutdown()


def test_desktop_loopback_proxy_mode_measures_each_selected_path(tmp_path, monkeypatch):
    from reporting import active_network, proxy_paths

    monkeypatch.setattr(proxy_paths, "environment", lambda: {})
    monkeypatch.setattr(active_network, "resolve_a", lambda *_: pytest.fail("Unexpected OS lookup"))
    runs = DesktopRuns(tmp_path / "network.db")
    try:
        runs.setup()
        key = runs.start("lab-proxy")
    finally:
        runs.pool.shutdown(wait=True)
    report = runs.report(key)
    assert report["state"] == "completed"
    assert report["assessment"]["root_cause"] == "unknown"
    for kind in ("system", "http", "socks5h"):
        sample, = report["evidence"][kind]["samples"]
        assert (sample["zone"], sample["status"]) == ("loopback", 200)
        if kind != "system":
            assert sample["proxy_peer"] and sample["dns"]["outcome"] == "delegated"
    assert not runs.history()["desktop_public_used"]


def test_evicted_report_no_longer_authorizes_mcp(tmp_path):
    runs = DesktopRuns(tmp_path / "network.db")
    key = "d" * 32
    try:
        runs.setup()
        with runs.db() as db:
            db.execute("INSERT INTO runs VALUES (?, 'lab','synthetic','2026-01-01T00:00:00Z',0,'completed','{}')", (key,))
        grant_reports(runs, [key])
        reader = DesktopShare(tmp_path)
        assert reader.grants() == (key,)
        with runs.db() as db:
            db.execute("DELETE FROM runs WHERE id=?", (key,))
        assert reader.grants() == ()
        with pytest.raises(ReadError, match="sharing_disabled"):
            reader.read("list_network_runs", {}, Event(), monotonic() + 3)
    finally:
        runs.pool.shutdown()


def test_revoking_existing_mcp_reader_works_without_restarting(tmp_path):
    runs=DesktopRuns(tmp_path/"network.db")
    ids = ["a"*32,"b"*32]
    try:
        runs.setup()
        with runs.db() as db:
            for key in ids:
                db.execute("INSERT INTO runs VALUES (?, 'lab','synthetic','2026-01-01T00:00:00Z',0,'completed','{}')",(key,))
        reader = DesktopShare(tmp_path)
        def listing():
            return json.loads(reader.read("list_network_runs",{},Event(),monotonic()+3))["runs"]
        with pytest.raises(ReadError,match="sharing_disabled"):
            listing()
        grant_reports(runs,ids[:1])
        assert [item["run_id"] for item in listing()] == ids[:1]
        with pytest.raises(ValueError):
            grant_reports(runs,["c"*32])
        assert runs.history()["shared"] == ids[:1]
        assert control({"action":"share","ids":[]},runs,{}) == {"saved":True}
        with pytest.raises(ReadError,match="sharing_disabled"):
            listing()
        refs = load_references()
        assert control({"action":"reference","paths":[str(tmp_path/"missing")]},runs,refs) == {"state":"unavailable"}
        assert refs["pair"]["state"] == "not_configured" and len(runs.history()["items"]) == 2
    finally:
        runs.pool.shutdown()
