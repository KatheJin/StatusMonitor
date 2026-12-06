from contextlib import closing
import json
import socket
from subprocess import CompletedProcess
from threading import Event
from urllib.parse import urlsplit

import pytest
from fastapi.testclient import TestClient

from dashboard.api import BASE, create_app
from dashboard.network_runs import sessions
from reporting import active_network as net, network_path, proxy_paths as paths
from reporting.network_fixture import Fixture, service
from reporting.proxy_fixture import proxy_service


@pytest.mark.parametrize("value", ["http://localhost:8000", "https://127.0.0.1:8443", "http://127.0.0.1:0",
                                   "http://127.0.0.1:65536", "http://10.0.0.1:8080",
                                   "socks5://127.0.0.1:9000", "http://u:p@127.0.0.1:80", "http://127.0.0.1:80/p"])
def test_only_reviewable_local_proxy_configuration(value):
    with pytest.raises(ValueError) as exc:
        paths.Policy("path-once", (value,))
    assert value not in str(exc.value)


def test_proxy_only_plan_cannot_select_system_or_inject_destination(monkeypatch):
    p = paths.Policy("path-once", ("http://127.0.0.1:8888",))
    assert p.choices() == ["http"]
    monkeypatch.setattr(paths, "environment", lambda: pytest.fail("Unexpected execution"))
    for choice in ("compare", "system", "standard", "socks5h", "https://elsewhere"):
        with pytest.raises(ValueError):
            p.plan(choice)
    with pytest.raises(ValueError):
        paths.perform(p, "path-once/system+http", lambda *a: None)
    with pytest.raises(ValueError):
        paths.Policy("lab", p.endpoints)
    with pytest.raises(ValueError):
        paths.Policy("path-once")
    assert paths.Policy("path-once",p.endpoints,True).plan("compare") == "path-once/system+http"


def test_actual_same_target_three_explicit_paths(monkeypatch):
    monkeypatch.setattr(paths, "environment", lambda: {"application_path":"unknown"})
    monkeypatch.setattr(net, "resolve_a", lambda *_: pytest.fail("Delegation must not resolve locally"))
    received = []
    original = Fixture.do_HEAD
    def counted(self):
        received.append(self.headers["Host"])
        original(self)
    monkeypatch.setattr(Fixture, "do_HEAD", counted)
    p = paths.Policy("lab")
    out = {}
    paths.perform(p, p.plan("compare"), out.__setitem__)
    assert tuple(out) == paths.stages("lab/system+http+socks5h")
    assert len(received) == 3 and len({host.split(":")[-1] for host in received}) == 1
    for kind in paths.KINDS:
        r, = out[kind]["samples"]
        assert r["outcome"] == "http_ok" and r["status"] == 200
        assert r["dns"]["outcome"] == ("literal" if kind == "system" else "delegated")
        assert r["started"] <= r["ended"] <= out[kind]["observed_utc"]
        if kind != "system":
            assert r["proxy_peer"] and r["timings"]["dns_ms"] is None and r["timings"]["tcp_ms"] is None
    assert out["summary"]["targets"] == {"fixture":"path_responded"}


@pytest.mark.parametrize("scheme", ["http","socks5h"])
def test_closed_local_proxy_never_bypasses_to_healthy_numeric_target(scheme, monkeypatch):
    received = Event()
    monkeypatch.setattr(Fixture,"do_HEAD",lambda _: received.set())
    with service() as url, closing(socket.socket()) as refused:
        refused.bind(("127.0.0.1",0))
        endpoint = f"{scheme}://127.0.0.1:{refused.getsockname()[1]}"
        r = paths.probe("fixture",url,"loopback",scheme,endpoint)
        assert r["outcome"]=="proxy_connect_failed" and r["status"] is None and not received.is_set()
        assert r["dns"]["outcome"]=="delegation_unconfirmed" and r["dns"]["responsibility"]=="proxy"
        with pytest.raises(ValueError):
            paths.probe("fixture",url,"loopback",scheme,None)


def test_actual_proxy_timeout_and_rejection():
    with service(concurrent=True) as url, proxy_service("http",url) as endpoint:
        target=f"http://fixture.invalid:{urlsplit(url).port}/timeout"
        r=paths.probe("fixture",target,"loopback","http",endpoint)
        assert r["outcome"]=="request_timeout" and r["status"] is None
    with service() as url, proxy_service("http",url) as endpoint:
        r=paths.probe("fixture",url,"loopback","http",endpoint)
        assert r["outcome"]=="proxy_rejected" and r["status"] is None


def test_local_resolution_vs_proxy_and_unknown_evidence(monkeypatch):
    monkeypatch.setattr(net,"resolve_a",lambda name: dict(outcome="name_not_found",address=None,elapsed_ms=3))
    r=paths.probe(net.PUBLIC[0],"https://one.one.one.one/","external","system",None)
    happy=dict(outcome="http_ok",status=200,quality="observed")
    assert r["dns"]["elapsed_ms"]==3 and r["status"] is None
    assert paths.comparison([r,happy])=="paths_differ"
    assert paths.comparison([dict(outcome="unavailable",quality="missing"),happy])=="insufficient"


def test_public_proxy_plan_never_spends_dns_or_echo_budget(monkeypatch):
    endpoint = "socks5h://127.0.0.1:9080"
    policy = paths.Policy("path-once", (endpoint,))
    monkeypatch.setattr(paths, "environment", lambda: {})
    monkeypatch.setattr(net, "resolve_a", lambda *_: pytest.fail("Unexpected OS target lookup"))
    monkeypatch.setattr(net, "echo", lambda *_: pytest.fail("Unexpected gateway probes"))
    calls = []
    def unavailable(target, *, proxy):
        calls.append((target["url"],proxy))
        return dict(outcome="proxy_connect_failed",reason=None,status=None,timings={},proxy_peer=False)
    monkeypatch.setattr(network_path, "measure", unavailable)
    out = {}
    paths.perform(policy, policy.plan("socks5h"), out.__setitem__)
    assert calls == [(f"https://{name}/", endpoint) for name in net.PUBLIC]
    assert out["summary"]["code"] == "path_issue"


def test_proxy_missing_peer_cannot_claim_origin_success(monkeypatch):
    def fake(args, **kwargs):
        assert args[args.index("--noproxy")+1]=="" and "--proxytunnel" in args
        assert "--location" not in args and "--insecure" not in args and "--retry" not in args
        assert not any("PROXY" in k for k in kwargs["env"])
        return CompletedProcess(args,0,b"200|.001|.002|.003|.004|.005|.006|127.0.0.1|127.0.0.1|99|200")
    monkeypatch.setattr(network_path.subprocess,"run",fake)
    monkeypatch.setattr(network_path.shutil,"which",lambda _: "curl")
    r=paths.probe("fixture","https://fixture.invalid/","external","http","http://127.0.0.1:8888")
    assert r["quality"]=="missing" and r["status"] is None and r["outcome"]=="peer_unverified"


def test_read_only_inspection_and_protected_api(tmp_path,monkeypatch):
    monkeypatch.setattr(paths,"environment",lambda:dict(vpn_adapters=None, system_proxy=None))
    monkeypatch.setattr(net,"service",lambda:pytest.fail("Inspect must never connect"))
    root = tmp_path/"state"
    with sessions(root,"lab") as runs:
        origin="http://127.0.0.1:18777"
        headers={"X-Dashboard-Client":"dashboard-v1","Origin":origin,"X-Network-Action":"start-once"}
        with TestClient(create_app(object(),port=18777,network=runs),base_url=origin,client=("127.0.0.1",1)) as client:
            url=BASE+"/network-start"
            assert client.post(url+"?path=http://127.0.0.1:80",headers=headers).status_code==422
            assert client.post(url+"?path=inspect",headers={**headers,"Origin":"null"}).status_code==403
            key=client.post(url+"?path=inspect",headers=headers).json()["id"]
    with sessions(root,"lab") as runs:
        r=runs.report(key)
        assert r["state"]=="completed" and r["stages"]==("environment","summary")
        assert r["evidence"]["environment"]["system_proxy"] is None
        assert "http://" not in json.dumps(r["evidence"])
