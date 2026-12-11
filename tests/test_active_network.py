from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import json
import socket
import sqlite3
from subprocess import CompletedProcess, TimeoutExpired
from threading import Event

from fastapi.testclient import TestClient
import pytest

from dashboard.api import BASE, create_app
from dashboard.network_runs import Busy, STAGES, sessions
from reporting import active_network as net, network_path, network_resolver


def test_lab_only_uses_owned_listeners(monkeypatch):
    monkeypatch.setattr(net, "resources", lambda: {"quality": "missing"})
    monkeypatch.setattr(net, "route", lambda: {"quality": "ok", "gateway": "192.168.1.1"})
    def echo(address):
        assert address == "127.0.0.1"
        return {"quality": "missing"}
    monkeypatch.setattr(net, "echo", echo)
    monkeypatch.setattr(net, "resolve_a", lambda *_: pytest.fail("No DNS query allowed in loopback mode"))
    output = {}
    net.perform("lab", output.__setitem__)
    assert tuple(output) == STAGES
    assert all(s["observed_utc"].endswith("+00:00") for s in output.values())
    assert output["target"]["status"] == output["control"]["status"] == 200
    assert output["summary"]["code"] == "both_responded"
    assert output["dns"]["targets"]["control"]["outcome"] == "not_tested"


def test_actual_loopback_connection_failure_and_http_error():
    with socket.socket() as reserved:
        reserved.bind(("127.0.0.1", 0))
        url = f"http://127.0.0.1:{reserved.getsockname()[1]}/"
        result = net.target_result("fixture", url, "loopback", {})
    assert result["outcome"] == "tcp_failure" and result["http_up"] is None
    with net.service() as url:
        error = net.target_result("fixture", url+"/down", "loopback", {})
    assert error["status"] == 503 and error["http_up"] is False


@pytest.mark.parametrize("ip", ["127.0.0.1","169.254.169.254","10.0.0.1","224.0.0.1","0.0.0.0",None])
def test_external_lookup_must_yield_public_unicast_before_connect(ip, monkeypatch):
    monkeypatch.setattr(network_path, "measure", lambda *a, **kw: pytest.fail("unexpected transfer"))
    result = net.target_result("test", "https://test.invalid/", "external",
                               {"address": ip, "outcome": "resolved" if ip else "name_not_found"})
    assert result["quality"] == "skipped" and result["http_up"] is None
    assert result["outcome"] == ("scope_mismatch" if ip else "name_not_found")


def test_resolver_distinguishes_negative_answer_timeout_and_absent_tool(monkeypatch):
    def missing(*args):
        raise socket.gaierror(socket.EAI_NONAME, "private name")
    monkeypatch.setattr(socket, "getaddrinfo", missing)
    result = network_resolver.lookup("fixture.test.")
    assert result["outcome"] == "name_not_found" and result["address"] is None
    def timeout(*a, **kw):
        raise TimeoutExpired("fixture", 4)
    monkeypatch.setattr(net.subprocess, "run", timeout)
    assert net.process_lookup("fixture.test.")["reason"] == "resolver_start_deadline"
    def reply(*args, **kw):
        return CompletedProcess(args, 0, b'lookup-started\n{"outcome":"resolver_timeout","address":null,"elapsed_ms":8000}\n')
    monkeypatch.setattr(net.subprocess, "run", reply)
    assert net.process_lookup("fixture.test.")["elapsed_ms"] == 8000


@pytest.mark.parametrize("body", [
    b'{"outcome":"resolved"}',
    b'{"outcome":"resolved","address":"fixture.invalid","elapsed_ms":4}',
    b'{"outcome":"resolver_timeout","address":null,"elapsed_ms":-1}',
])
def test_malformed_resolver_reply_is_an_execution_error(monkeypatch, body):
    monkeypatch.setattr(net.subprocess, "run", lambda *a, **kw:
                        CompletedProcess(a, 0, b"lookup-started\n" + body + b"\n"))
    row = net.process_lookup("fixture.invalid")
    assert (row["outcome"], row["elapsed_ms"], row["reason"]) == ("unavailable", None, "resolver_execution_error")


def test_public_protocol_is_pinned_bounded_and_separates_resolver_timing(monkeypatch):
    calls = []
    monkeypatch.setattr(net, "destination_check", lambda address, expected:
                        ({"resolved_ipv4":address,"selected_index":None,"result":"route_unconfirmed"},None))
    monkeypatch.setattr(net, "connection_details", lambda: {"application_path": "unknown"})
    def run(args, **kw):
        calls.append(args)
        assert kw["timeout"] == 7 and set(kw["env"]) <= {"PATH","SystemRoot","WINDIR","TMP","TEMP","LANG"}
        return CompletedProcess(args, 0, b"200|.001|.004|.008|.009|.012|.013|127.0.0.1|1.1.1.1")
    monkeypatch.setattr(network_path.shutil,"which",lambda _: "fixture-curl")
    monkeypatch.setattr(network_path.subprocess,"run",run)
    monkeypatch.setattr(net,"resolve_a",lambda n: {"outcome":"resolved", "address":"1.1.1.1", "elapsed_ms":2})
    monkeypatch.setattr(net,"resources",lambda: {"quality":"missing"})
    monkeypatch.setattr(net,"route",lambda: {"quality":"missing"})
    monkeypatch.setattr(net,"echo",lambda _: {"quality":"out_of_scope"})
    out = {}
    net.perform("internet-once",out.__setitem__)
    assert list(out).index("control") < list(out).index("resources")
    assert out["route"]["observed_utc"] <= out["route"]["connection_observed_utc"]
    assert out["route"]["connection"]["application_path"] == "unknown"
    assert len(calls) == 2
    for name, args in zip(net.PUBLIC, calls):
        assert args[args.index("--resolve")+1] == f"{name}:443:1.1.1.1"
        assert "--head" in args and "--location" not in args and "--insecure" not in args
    assert out["target"]["timings"]["tls_ms"] == 4 and out["target"]["timings"]["dns_ms"] is None
    assert out["dns"]["targets"][net.PUBLIC[0]]["resolved_ipv4"] == "1.1.1.1"
    assert out["target"]["route_check"]["resolved_ipv4"] == "1.1.1.1"
    assert out["target"]["peer_matches_pin"] is True
    assert "127.0.0.1" not in json.dumps(out)


def test_status_seen_before_transport_error_cannot_claim_success(monkeypatch):
    def broken(*args, **kwargs):
        return dict(outcome="protocol_error", reason=None, status=200, timings={}, started=net.now(), ended=net.now())
    monkeypatch.setattr(network_path, "measure", broken)
    r = net.target_result("target", "http://127.0.0.1/", "loopback", {})
    assert r["http_up"] is None and net.conclusion([r, r]) == "check_paths"


def test_resuming_after_time_budget_cannot_send_an_old_request(monkeypatch):
    ticks = iter([100, 195])
    monkeypatch.setattr(net, "time", lambda: next(ticks))
    monkeypatch.setattr(net, "resources", lambda: {"quality": "missing"})
    monkeypatch.setattr(net, "route", lambda: pytest.fail("Stale run continued"))
    output = {}
    with pytest.raises(TimeoutError):
        net.perform("internet-once", output.__setitem__)
    assert output == {}  # An expired internet grant stops before any measurements.


def test_gateway_mode_only_probes_the_identified_private_next_hop(monkeypatch):
    addresses = []
    monkeypatch.setattr(net, "resources", lambda: {"quality": "missing"})
    monkeypatch.setattr(net, "route", lambda: {"quality": "ok", "gateway": "192.168.1.1"})
    monkeypatch.setattr(net, "echo", lambda a: addresses.append(a) or {"quality": "missing"})
    monkeypatch.setattr(net, "resolve_a", lambda *_: pytest.fail("No resolver activity in gateway mode"))
    out = {}
    net.perform("gateway", out.__setitem__)
    assert addresses == ["192.168.1.1"] and out["icmp"]["scope"] == "gateway"
    assert out["control"]["zone"] == out["target"]["zone"] == "loopback"


@pytest.mark.parametrize(("statuses","loss","explicit"), [
    (["TimedOut"]*3,100,0), (["DestinationHostUnreachable"]*3,100,3),
    (["Success","TimedOut","Success"],33.33,0), (["Unavailable"]*3,None,0),
])
def test_gateway_echo_semantics(monkeypatch,statuses,loss,explicit):
    monkeypatch.setattr(net.sys,"platform","win32")
    def win(mode,address):
        assert (mode,address) == ("echo","192.168.1.1")
        return [{"status":s, "ms":0 if s=="Success" else None} for s in statuses]
    monkeypatch.setattr(net,"windows",win)
    r = net.echo("192.168.1.1")
    assert r["echo_loss_pct"] == loss and r["unreachable"] == explicit
    assert r["median_rtt_ms"] == (0 if "Success" in statuses else None)
    assert net.echo("1.1.1.1") == {"quality":"out_of_scope"}


def test_non_numeric_counters_tied_routes_and_missing_data(monkeypatch):
    monkeypatch.setattr(net.sys,"platform","win32")
    monkeypatch.setattr(net,"windows",lambda *_: {"quality":"ambiguous"})
    monkeypatch.setattr(net.host,"capture",lambda *_: (_ for _ in ()).throw(OSError()))
    assert net.route() == {"quality":"ambiguous"}
    assert net.resources()["quality"] == "missing"
    assert net.conclusion([]) == "insufficient"


def test_adapter_failure_preserves_observed_http(monkeypatch):
    monkeypatch.setattr(network_path.sys, "platform", "win32")
    monkeypatch.setattr(network_path.shutil, "which", lambda _: "fixture-curl")
    monkeypatch.setattr(network_path.subprocess, "run", lambda *args, **kw:
                        CompletedProcess([], 0, b"200|.001|.002|0|.003|.004|.005|10.0.0.2|10.0.0.3"))
    def denied(script, params, timeout):
        assert script == "path-adapter.ps1" and params == {"LocalAddress":"10.0.0.2", "RemoteAddress":"10.0.0.3"}
        raise net.ps.ScriptFailure("script_execution_denied")
    monkeypatch.setattr(network_path.ps, "output", denied)
    sample = network_path.measure({"zone":"lan", "url":"http://10.0.0.3/"}, map_route=True)
    assert sample["status"] == 200 and sample["outcome"] == "http_ok"
    assert sample["adapter"] is None and sample["adapter_reason"] == "script_execution_denied"


def test_journal_accepts_complete_measurements_with_deferred_context(tmp_path):
    def deferred(profile, save):
        for stage in ("route", "icmp", "dns", "target", "control", "resources", "summary"):
            save(stage, {"quality": "missing"})
    with sessions(tmp_path / "private", "internet-once", execute=deferred) as runs:
        key = runs.start()
    with sessions(tmp_path / "private", "lab") as runs:
        assert runs.report(key)["state"] == "completed"


def test_journal_limits_restart_and_partial_results(tmp_path):
    hold = Event()
    entered = Event()
    def fail(profile, save):
        save("resources", {"quality":"missing"})
        entered.set()
        hold.wait(5)
        raise RuntimeError("sensitive error")
    root = tmp_path / "private"
    with sessions(root, "internet-once", execute=fail) as runs:
        key = runs.start()
        assert entered.wait(3)
        with pytest.raises(Busy):
            runs.start()
        hold.set()
    with sessions(root, "lab") as runs:
        report = runs.report(key)
        assert report["state"] == "incomplete" and set(report["evidence"]) == {"resources"}
        assert report["evidence"]["resources"]["evidence_id"] == key+"/resources"
        assert "sensitive" not in json.dumps(report)
        with pytest.raises(Busy):
            runs.start()
    with closing(sqlite3.connect(root/"network.db")) as db, db:
        db.execute("UPDATE runs SET state='running'")
    with sessions(root, "lab") as runs:
        assert runs.history()["items"][0]["state"] == "interrupted"


def test_browser_cannot_supply_destinations_or_start_from_another_origin(tmp_path):
    origin = "http://127.0.0.1:18770"
    headers = {"X-Dashboard-Client":"dashboard-v1", "Origin":origin, "X-Network-Action":"start-once"}
    def staged(_, save):
        for stage in STAGES:
            save(stage, {"quality":"missing"})
    with sessions(tmp_path/"private","lab",execute=staged) as runs:
        app = create_app(object(),port=18770,network=runs)
        with TestClient(app,base_url=origin,client=("127.0.0.1",1234)) as client:
            url = BASE+"/network-start"
            assert client.post(url,headers={**headers,"Origin":"http://other.invalid"}).status_code == 403
            assert client.post(url,headers={"X-Dashboard-Client":"dashboard-v1"}).status_code == 403
            assert client.post(url,headers=headers,json={"url":"http://other.invalid"}).status_code == 403
            assert client.post(url+"?target=elsewhere",headers=headers).status_code == 400
            ref = BASE + "/network-reference"
            assert client.get(ref,headers=headers).json()["pilot"]["state"] == "not_configured"
            assert client.get(ref+"?path=private",headers=headers).status_code == 400
            assert client.post(ref,headers=headers).status_code == 405
            assert client.get(url,headers=headers).status_code == 405
            assert not runs.history()["items"]
            with ThreadPoolExecutor(max_workers=2) as pool:
                results=list(pool.map(lambda _:client.post(url,headers=headers),range(2)))
            assert sorted(r.status_code for r in results) == [202,429]
            key=next(r.json()["id"] for r in results if r.status_code==202)
            assert client.get(BASE+"/network-run?id="+key,headers=headers).json()["profile"]=="lab"
    with TestClient(create_app(object(),port=18770),base_url=origin,client=("127.0.0.1",1)) as client:
        assert client.post(url,headers=headers).status_code == 405
        assert client.get(BASE+"/network-reference",headers=headers).status_code == 404
