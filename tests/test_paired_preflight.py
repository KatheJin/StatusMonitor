from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from io import BytesIO
import json
import os
import sqlite3
import subprocess
from contextlib import closing

import pytest

from reporting import paired_preflight as pilot, remote_contract as contract
from reporting import network_path, remote_observer


@pytest.fixture
def setup_trial(tmp_path, monkeypatch):
    now = contract.now()
    monkeypatch.setattr(contract, "now", lambda: now)
    path = tmp_path / "policy.json"
    path.write_text(json.dumps({"version": contract.VERSION, "scope": "external",
                                "targets": {"owned-health": "https://fixture.test/"},
                                "clock_error_ms": None}))
    return path, tmp_path / "private-trial", now


def test_one_wire_ticket_two_intents_and_missing_receipts(setup_trial):
    policy, trial, _ = setup_trial
    assert pilot.prepare(policy, trial)["external_requests"] == 0
    plan = pilot.file_json(trial / "ticket.json")
    params = pilot.file_json(trial / "parameters.json")
    assert params["Ticket"] == [(trial / "ticket.json").read_text()]
    assert contract.read_json(BytesIO(params["Ticket"][0].encode()), 1024) == plan
    with pytest.raises(FileExistsError):
        pilot.prepare(policy, trial)
    for slot in ("local", "remote"):
        assert pilot.reserve(policy, trial, slot)["external_requests"] == 0
        assert (trial / (slot + ".intent")).read_text() == contract.digest(plan)
        with pytest.raises(FileExistsError):
            pilot.reserve(policy, trial, slot)
    assert contract.compare(plan)["comparison"] == "missing_observer"


def test_concurrent_uncertain_dispatch_cannot_reserve_again(setup_trial):
    policy, trial, _ = setup_trial
    pilot.prepare(policy, trial)

    def attempt():
        try:
            return pilot.reserve(policy, trial, "remote")["state"]
        except FileExistsError:
            return "refused"

    with ThreadPoolExecutor(max_workers=2) as pool:
        outcomes = [pool.submit(attempt) for _ in range(2)]
        assert sorted(f.result() for f in outcomes) == ["intent_recorded", "refused"]
    assert not (trial / "remote.json").exists()
    assert attempt() == "refused"


def test_slots_cannot_be_split_across_two_valid_tickets(setup_trial):
    policy, trial, _ = setup_trial
    pilot.prepare(policy, trial)
    pilot.reserve(policy, trial, "local")
    previous = pilot.file_json(trial / "ticket.json")
    other = contract.ticket(previous["target"], previous["target_digest"], previous["local"],
                            previous["remote"], previous["scope"])
    wire = json.dumps(other, separators=(",", ":"))
    (trial / "ticket.json").write_text(wire)
    (trial / "parameters.json").write_text(json.dumps({"Ticket": [wire]}))
    with pytest.raises(ValueError, match="original preparation"):
        pilot.reserve(policy, trial, "remote")
    assert not (trial / "remote.intent").exists()


@pytest.mark.parametrize("seconds,allowed", [(-1, False), (0, True), (47.999, True),
                                             (48, False), (59.99, False), (60, False)])
def test_start_window(setup_trial, monkeypatch, seconds, allowed):
    policy, trial, now = setup_trial
    pilot.prepare(policy, trial)
    monkeypatch.setattr(contract, "now", lambda: now + timedelta(seconds=seconds))
    if allowed:
        pilot.reserve(policy, trial, "local")
    else:
        with pytest.raises(ValueError):
            pilot.reserve(policy, trial, "local")
        assert not (trial / "local.intent").exists()


def test_deadline_during_reservation_consumes_slot(setup_trial, monkeypatch):
    policy, trial, now = setup_trial
    pilot.prepare(policy, trial)
    times = iter([now, now + timedelta(seconds=48)])
    monkeypatch.setattr(contract, "now", lambda: next(times))
    with pytest.raises(ValueError):
        pilot.reserve(policy, trial, "local")
    assert (trial / "local.intent").is_file()


@pytest.mark.parametrize("mutation", ["target", "parameters", "command-id.txt", "comparison.json"])
def test_reject_scope_or_prior_dispatch_evidence(setup_trial, mutation):
    policy, trial, _ = setup_trial
    pilot.prepare(policy, trial)
    if mutation == "target":
        policy.write_text(policy.read_text().replace("fixture.test", "other.test"))
    elif mutation == "parameters":
        (trial / "parameters.json").write_text('{"Ticket":["{}"]}')
    else:
        (trial / mutation).write_text("prior evidence")
    with pytest.raises(ValueError):
        pilot.reserve(policy, trial, "remote")
    assert not (trial / "remote.intent").exists()


@pytest.mark.parametrize("path", ["system", "http", "socks5h"])
def test_inspect_never_resolves_or_confirms_protection(monkeypatch, path):
    monkeypatch.setattr(pilot.sys, "platform", "win32")
    env = dict(system_proxy=True, pac=True, auto_detect=None, winhttp="configured",
               vpn_adapters=[{"up": True, "index": 7}], connected_profiles=1,
               route={"quality": "ok", "interface_index": 12, "gateway": "private-value"})
    monkeypatch.setattr(pilot.proxy_paths, "environment", lambda: env)
    calls = []

    def route_only(*args):
        calls.append(args)
        return {"destination": {"quality": "observed", "index": 7}, "dns_quality": "truncated",
                "dns_routes": [{"quality": "observed", "index": 12}, {"quality": "unknown"}]}

    monkeypatch.setattr(pilot.net, "windows", route_only)
    monkeypatch.setattr(pilot.net, "resolve_a", lambda *_: pytest.fail("DNS query"))
    monkeypatch.setattr(pilot.proxy_paths, "probe", lambda *_: pytest.fail("HTTP probe"))
    result = pilot.inspect_path(path, "1.1.1.1" if path == "system" else None)
    assert result["dispatch"] == "not_authorized" and result["application_path"] == "unknown"
    assert result["network_lock"] == result["effective_dns_protection"] == "unverified"
    assert "private-value" not in json.dumps(result)
    if path == "system":
        assert calls == [("paired", "1.1.1.1")]
        assert result["destination_route"]["up_tunnel_candidate_match"] is True
        assert result["default_route"]["up_tunnel_candidate_match"] is False
        assert result["dns_inventory"] == "truncated"
        assert result["configured_resolver_routes"][1] == {"quality": "unknown"}
    else:
        assert calls == [] and not result["ticket_path_supported"]


@pytest.mark.parametrize("path,address", [("system", "fixture.test"), ("system", "127.0.0.1"),
                                          ("http", "1.1.1.1"), ("unknown", None)])
def test_reject_inputs_before_inspection(monkeypatch, path, address):
    monkeypatch.setattr(pilot.proxy_paths, "environment", lambda: pytest.fail("unexpected inspection"))
    with pytest.raises(ValueError):
        pilot.inspect_path(path, address)


def test_missing_windows_providers_stay_unknown(monkeypatch):
    env = dict.fromkeys(("system_proxy", "pac", "auto_detect", "winhttp", "vpn_adapters", "connected_profiles"))
    monkeypatch.setattr(pilot.sys, "platform", "win32")
    monkeypatch.setattr(pilot.proxy_paths, "environment", lambda: {**env, "route": {"quality": "missing"}})
    def unavailable(*args):
        raise OSError()
    monkeypatch.setattr(pilot.net, "windows", unavailable)
    result = pilot.inspect_path("system")
    assert result["dns_inventory"] == "unknown" and result["configured_resolver_routes"] == []
    assert result["destination_route"] == {"quality": "unknown"}
    assert result["connected_native_profiles"] is None
    assert result["dispatch"] == "not_authorized"


@pytest.mark.parametrize(("failure", "reason"), [
    (pilot.net.ps.ScriptFailure("script_execution_denied"), "script_execution_denied"),
    (subprocess.TimeoutExpired("private-command", 7), "script_timeout"),
    (OSError("private-system-path"), "system_interface_unavailable"),
    (ValueError("private-payload"), "data_parse_failed"),
])
def test_per_field_failure_codes_without_network_or_private_text(monkeypatch, failure, reason):
    monkeypatch.setattr(pilot.sys, "platform", "win32")
    monkeypatch.setattr(pilot.net, "proxy_settings", lambda: dict.fromkeys(("system_proxy","pac","auto_detect","winhttp")))
    calls = []
    def failed(mode, *args):
        calls.append(mode)
        raise failure
    monkeypatch.setattr(pilot.net, "windows", failed)
    report = pilot.inspect_path("system", "1.1.1.1")
    assert calls == ["vpn", "route", "paired"]
    assert report["failure_reasons"] == dict.fromkeys(
        ("vpn_adapters","connected_native_profiles","default_route","destination_route","dns_inventory"), reason)
    assert report["connected_native_profiles"] is None and report["vpn_candidates"] is None
    assert report["dispatch"] == "not_authorized" and "private-" not in json.dumps(report)


def test_partial_provider_data_keeps_zero_and_valid_route_distinct_from_unknown(monkeypatch):
    monkeypatch.setattr(pilot.sys, "platform", "win32")
    monkeypatch.setattr(pilot.net, "proxy_settings", lambda: dict.fromkeys(("system_proxy","pac","auto_detect","winhttp")))
    results = {"vpn": {"adapters": "private-malformed", "connected_profiles": 0},
               "route": {"quality": "ok", "gateway": "10.1.2.3", "interface_index": 7},
               "paired": {"destination": {"quality": "not_supplied"}, "dns_quality": "private-malformed", "dns_routes": []}}
    monkeypatch.setattr(pilot.net, "windows", lambda mode: results[mode])
    report = pilot.inspect_path("system")
    assert report["connected_native_profiles"] == 0 and report["vpn_candidates"] is None
    assert report["default_route"] == {"quality":"observed", "interface_index":7, "up_tunnel_candidate_match":None}
    assert report["dns_inventory"] == "unknown" and report["destination_route"]["quality"] == "not_supplied"
    assert report["failure_reasons"] == {"vpn_adapters":"data_parse_failed","dns_inventory":"data_parse_failed"}
    assert "private-" not in json.dumps(report) and "10.1.2.3" not in json.dumps(report)


@pytest.fixture
def retained(setup_trial, monkeypatch):
    policy_file, trial, now = setup_trial
    trial.mkdir()
    policy = pilot.pilot_policy(policy_file)
    plan = contract.ticket("owned-health", pilot.target_digest(policy, "owned-health"),
                           "windows-local", "ec2-observer", "external")
    wire = json.dumps(plan, separators=(",", ":"))
    (trial / "policy.json").write_text(json.dumps(policy))
    (trial / "ticket.json").write_text(wire)
    (trial / "parameters.json").write_text(json.dumps({"Ticket": [wire]}))
    def fixture_probe(*_, **kwargs):
        kwargs["check_budget"]()
        return dict(zone="external", path="system", method="HEAD", proxy_peer=None,
                    started=plan["issued"], ended=plan["issued"], outcome="http_ok",
                    status=200, quality="observed", timings=dict.fromkeys(network_path.STAGES),
                    dns=dict(responsibility="os", outcome="resolved", elapsed_ms=1.25))

    monkeypatch.setattr(remote_observer, "probe", fixture_probe)
    local, remote = [remote_observer.observe(policy, plan, plan[side], trial.parent / (side + ".db"), True)
                     for side in ("local", "remote")]
    # Same ticket, independent node ledgers. Even two synthetic successes cannot
    # yield a time-aligned comparison with the deployed null bounds.
    assert contract.compare(plan, local, remote)["comparison"] == "clock_unverified"
    command = "00000000-0000-0000-0000-000000000001"
    (trial / "command-id.txt").write_text(command)
    (trial / "invocation.json").write_text(json.dumps(dict(
        InstanceId="i-" + "0"*17, CommandId=command, DocumentVersion="1",
        DocumentName="StatusMonitor-ObserveOnce", PluginName="observe", Status="Success", ResponseCode=0,
        StandardOutputContent=json.dumps(remote), StandardErrorContent="")))
    (trial / "remote.json").write_text(json.dumps(remote))
    (trial / "comparison.json").write_text(json.dumps(contract.compare(plan, remote=remote)))
    monkeypatch.setattr(contract, "now", lambda: now + timedelta(days=1))
    return trial


def test_historical_audit_is_read_only_and_redacted(retained):
    before = {p.name: p.read_bytes() for p in retained.iterdir()}
    result = pilot.audit_remote_only(retained)
    assert result["state"] == "consistent" and result["comparison"] == "missing_observer"
    assert result["clock_error_ms"] is None and not result["instance_cross_checked"]
    assert pilot.audit_remote_only(retained, "i-" + "0"*17)["instance_cross_checked"]
    assert {p.name: p.read_bytes() for p in retained.iterdir()} == before
    for private in ("fixture.test", "InstanceId", "CommandId", "ticket_digest", "owned-health"):
        assert private not in json.dumps(result)
    with pytest.raises(ValueError):
        pilot.audit_remote_only(retained, "i-" + "1"*17)


def test_dashboard_pilot_stays_historical_and_detached_from_local_runs(retained):
    from dashboard.network_reference import load_references
    from desktop.engine import control
    selected = load_references()
    assert control({"action":"reference", "paths":[str(retained)]}, None, selected) == {"state":"history"}
    reference = load_references(pilot=retained)["pilot"]
    assert selected["pilot"] == reference and selected["pair"]["state"] == "not_configured"
    assert reference["state"] == "history" and reference["comparison"] == "missing_observer"
    assert reference["local"] is None and reference["remote"]["clock_error_ms"] is None
    assert reference["remote"]["status"] == 200 and reference["remote"]["utc"]
    for private in ("ticket_digest", "InstanceId", "CommandId", "fixture.test", "parameters", "owned-health"):
        assert private not in json.dumps(reference)


def test_selected_external_ticket_cannot_reuse_a_pilot_or_invent_alignment(retained, tmp_path):
    from dashboard.network_reference import load_references
    policy = retained / "policy.json"
    # A pilot archive has no paired preparation or slot intent. It cannot be reclassified.
    assert load_references(pair=(retained, policy))["pair"]["state"] == "unavailable"
    root = pilot.private_root(tmp_path / "selected", create=True, allowed_files=pilot.FILES)
    for name in ("ticket.json", "parameters.json", "command-id.txt", "invocation.json", "remote.json"):
        (root / name).write_bytes((retained / name).read_bytes())
    plan = pilot.file_json(root / "ticket.json")
    fingerprint = contract.digest(plan)
    (root / "prepared.sha256").write_text(fingerprint)
    def view():
        return load_references(pair=(root, policy))["pair"]
    assert view()["state"] == "unavailable"  # Missing intent for the supplied remote receipt.
    (root / "remote.intent").write_text(fingerprint)
    card = view()
    assert card["state"] == "selected" and card["local"] is None and card["remote"]["status"] == 200
    assert contract.instant(card["expires"]) - contract.instant(card["issued"]) == timedelta(seconds=60)
    assert card["comparison"] == "missing_observer"
    with closing(sqlite3.connect(tmp_path / "local.db")) as db:
        local_wire, = db.execute("SELECT receipt FROM runs").fetchone()
    (root / "local.intent").write_text(fingerprint)
    (root / "local.json").write_text(local_wire)
    assert view()["comparison"] == "clock_unverified"
    altered = json.loads(local_wire)
    altered["clock_error_ms"] = 0
    (root / "local.json").write_text(json.dumps(altered))
    assert view()["state"] == "unavailable"


@pytest.mark.parametrize("name", ["policy.json", "ticket.json", "parameters.json", "command-id.txt",
                                  "invocation.json", "remote.json", "comparison.json"])
def test_missing_or_inconsistent_inputs_do_not_pass_audit(retained, name):
    (retained / name).write_text("{}")
    with pytest.raises((KeyError, ValueError, TypeError)):
        pilot.audit_remote_only(retained)


def test_audit_rejects_link_before_reading_and_disagrees_with_changed_status(retained):
    path = retained / "remote.json"
    receipt = pilot.file_json(path)
    receipt["sample"]["status"] = 201
    path.write_text(json.dumps(receipt))
    with pytest.raises(ValueError, match="Stored results disagree"):
        pilot.audit_remote_only(retained)
    os.link(path, retained.parent / "other-copy")
    with pytest.raises(ValueError, match="ordinary archive files"):
        pilot.audit_remote_only(retained)
