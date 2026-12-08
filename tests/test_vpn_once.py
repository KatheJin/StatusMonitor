"""Offline VPN routing and one-shot dispatch checks. Public IPs below are fixture values."""
from subprocess import CompletedProcess
from threading import Event

import pytest

from dashboard.network_runs import Busy, sessions
from reporting import active_network as net, network_path


ANSWERS = ("1.0.0.1", "8.8.4.4")  # deliberately differ from the two earlier preflight examples
INDEX = 27
SOURCE = "10.72.0.2"


@pytest.fixture
def lab(monkeypatch):
    calls = []
    routes = {ip: dict(quality="observed", index=INDEX, up_tunnel=True, source=SOURCE, address=ip) for ip in ANSWERS}
    adapters = [{"up":True,"index":INDEX}]
    monkeypatch.setattr(net.sys, "platform", "win32")
    monkeypatch.setattr(net, "resources", lambda: {"quality":"missing"})
    monkeypatch.setattr(net, "connection_details", lambda: {"vpn_adapters":adapters})
    monkeypatch.setattr(net, "route", lambda: {"quality":"ok","interface_index":15})
    monkeypatch.setattr(net, "echo", lambda *_: pytest.fail("Unexpected physical gateway echo"))
    monkeypatch.setattr(network_path.shutil, "which", lambda *_: "fixture-curl")

    def resolve(name):
        calls.append(("dns",name))
        ip = ANSWERS[net.PUBLIC.index(name.rstrip("."))]
        return {"outcome":"resolved","address":ip,"elapsed_ms":1}

    def windows(mode, address):
        assert mode == "vpn-destination"
        calls.append(("route",address))
        return routes[address]

    def transport(argv, **kw):
        assert argv[1] == "--disable" and argv[argv.index("--noproxy")+1] == "*"
        assert argv[argv.index("--interface")+1] == "host!"+SOURCE
        pin = argv[argv.index("--resolve")+1]
        name, port, ip = pin.split(":")
        assert port == "443" and ip == ANSWERS[net.PUBLIC.index(name)]
        assert argv[-1] == f"https://{name}/" and kw["timeout"] == 7
        assert "--head" in argv and "--location" not in argv and "--retry" not in argv
        calls.append(("head",ip))
        wire = f"200|.001|.002|.003|.004|.005|.006|{SOURCE}|{ip}".encode()
        return CompletedProcess(argv,0,wire)

    monkeypatch.setattr(net,"resolve_a",resolve)
    monkeypatch.setattr(net,"windows",windows)
    monkeypatch.setattr(network_path.subprocess,"run",transport)
    return calls, routes, adapters


def run():
    report = {}
    net.perform("vpn-once",report.__setitem__,vpn_index=INDEX)
    return report


def test_resolved_destination_checked_immediately_before_each_bound_head(lab):
    calls, _, _ = lab
    report = run()
    assert calls == [("dns",n+".") for n in net.PUBLIC] + [
        ("route",ANSWERS[0]),("head",ANSWERS[0]),("route",ANSWERS[1]),("head",ANSWERS[1])]
    assert report["summary"]["code"] == "both_responded" and report["icmp"]["quality"] == "skipped"
    for stage, ip in zip(("target","control"), ANSWERS):
        row = report[stage]
        assert row["peer_matches_pin"] is True and row["source_matches_bind"] is True
        assert row["route_check"]["resolved_ipv4"] == ip and row["route_check"]["selected_index"] == INDEX
        assert row["route_check"]["result"] == "tunnel_matched"
    assert SOURCE not in str(report)


@pytest.mark.parametrize("update", [
    {"index":15}, {"index":True}, {"up_tunnel":False}, {"up_tunnel":None}, {"quality":"ambiguous"},
    {"quality":"unknown"}, {"source":None}, {"source":"bad"}, {"source":"0.0.0.0"}, {"address":ANSWERS[1]},
])
def test_bad_route_suppresses_just_that_head(lab, update):
    calls, routes, _ = lab
    routes[ANSWERS[0]].update(update)
    report = run()
    assert [ip for action,ip in calls if action=="head"] == [ANSWERS[1]]
    assert report["target"]["quality"] == "skipped" and report["target"]["status"] is None
    assert report["target"]["started"] is None and report["summary"]["code"] == "vpn_withheld"


def test_missing_tunnel_skips_even_dns(lab):
    calls, _, adapters = lab
    adapters.clear()
    report = run()
    assert calls == [] and report["dns"]["targets"][net.PUBLIC[0]]["outcome"] == "vpn_not_ready"


def test_budget_expired_during_route_lookup_never_transfers(lab):
    calls, _, _ = lab
    def expired():
        raise TimeoutError
    with pytest.raises(TimeoutError):
        net.target_result(net.PUBLIC[0],"https://one.one.one.one/","external",
                          {"outcome":"resolved","address":ANSWERS[0]},vpn_index=INDEX,check_budget=expired)
    assert calls == [("route",ANSWERS[0])]


@pytest.mark.parametrize(("rc","source","peer","expected"), [
    (45,"","","source_bind_failed"), (0,"10.1.1.1","pinned","source_mismatch"),
    (0,SOURCE,"wrong","scope_mismatch"), (0,"","pinned","source_mismatch"),
])
def test_bind_failure_or_inconsistent_socket_never_retries(lab, monkeypatch, rc, source, peer, expected):
    observed = []
    def transfer(argv, **kw):
        assert "--interface" in argv
        observed.append(argv)
        pin = argv[argv.index("--resolve") + 1].split(":")[-1]
        socket_peer = pin if peer == "pinned" else "9.9.9.9" if peer == "wrong" else ""
        return CompletedProcess(argv,rc,f"{0 if rc else 200}|0|0|0|0|0|.01|{source}|{socket_peer}".encode())
    monkeypatch.setattr(network_path.subprocess,"run",transfer)
    report = run()
    assert len(observed)==2
    assert all(report[k]["outcome"]==expected and report[k]["http_up"] is None for k in ("target","control"))


def test_one_shot_and_server_owned_index(tmp_path):
    seen = Event()
    def record(profile, save, *, vpn_index):
        assert (profile,vpn_index)==("vpn-once",INDEX)
        seen.set()
    with sessions(tmp_path/"history","vpn-once",vpn_index=INDEX,execute=record) as runs:
        assert runs.history()["expected_vpn_index"] == INDEX
        with pytest.raises(ValueError):
            runs.start("system")
        runs.start()
        assert seen.wait(3) and runs.history()["spent"]
        with pytest.raises(Busy):
            runs.start()
    for profile,index in (("vpn-once",None),("vpn-once",0),("vpn-once",True),("internet-once",INDEX)):
        with pytest.raises(ValueError):
            with sessions(tmp_path/"unused",profile,vpn_index=index):
                pytest.fail("Invalid launch")
