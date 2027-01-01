"""Regression cases for the optional assistant. Use disposable data and local manifests only."""
from contextlib import closing
import json

import pytest

from demo.offline.client_fixture import A, SyntheticOwner, options
from desktop import assistant_config as config
from desktop.assistant import Survey
from desktop.history_read import Archive, Unavailable
from desktop.history_share import Store, manage


def reader(owner):
    return Survey(owner.path, Archive(owner.monitor.path))


def summary(survey, **options):
    return survey.read("get_session_summary", dict(alias=survey.list()[0]["alias"], **options))


@pytest.mark.parametrize("name,unknown", [("A", 0), ("gap", 1)])
def test_same_rounds_and_approved_offsets(tmp_path, name, unknown):
    owner = SyntheticOwner(tmp_path / "data")
    owner.grant(name)
    survey = reader(owner)
    report = summary(survey)
    joint = report["simultaneous"]
    assert joint["state"] == ("observed_with_gaps" if unknown else "observed")
    assert joint["rounds"] == 11 and joint["consecutive_groups"] == 1
    assert joint["gateway_unknown"] == unknown
    assert joint["gateway_replies"] == 11 - unknown
    assert joint["gateway_no_reply"] == 0
    assert joint["longest"] == dict(report["pair"], first_offset_s=6, last_offset_s=26)
    assert joint["longest"]["outage_s"] is None
    subset = summary(survey, start=11, end=20)["simultaneous"]
    assert subset["rounds"] == 4 and subset["longest"]["first_offset_s"] == 12
    before = summary(survey, end=6)["simultaneous"]
    assert before["rounds"] == 0 and before["longest"] is None
    assert "simultaneous" not in summary(survey, roles=["ref1"])
    assert "simultaneous" not in summary(Store(owner.path, Archive(owner.monitor.path)))
    assert summary(survey, sections=True)["sections"][0]["joint_rounds"] == 11


def test_no_imputed_pairing(tmp_path):
    owner = SyntheticOwner(tmp_path / "data")
    owner.grant("expired")
    survey = reader(owner)
    joint = summary(survey)["simultaneous"]
    assert joint["state"] == "unknown" and joint["source"] == "minute"
    assert joint["rounds"] is None and joint["longest"] is None
    assert summary(survey, sections=True)["sections"][0]["joint_rounds"] is None
    owner.revoke()
    owner.grant("gap", grain=60)
    assert "simultaneous" not in summary(survey)


def test_cross_minute_and_hour_against_desktop(tmp_path):
    from desktop import monitor, quality_store
    from scripts.quality_preview import seed

    owner = SyntheticOwner(tmp_path / "data", desktop_writer=True)
    def pattern(role, slot):
        if role == "gateway":
            return "timeout" if slot == 3600 else 4
        return "timeout" if slot in (10, 3598, 3600, 3602) else 11
    start = A - 86400 * 10
    with closing(monitor.connect(owner.monitor.path)) as db:
        key = seed(db, owner.monitor.path, start, 3660, pattern, 55)
    args = options("A", key=key, start=start, end=start + 3660)
    ticket = manage(owner, "historyPreview", args)["ticket"]
    manage(owner, "historyEnable", {"ticket": ticket})
    survey = reader(owner)
    loss = quality_store.history(owner.monitor, key, start, start + 3660, single=True)["findings"]["loss"]
    joint = summary(survey)["simultaneous"]
    assert joint["rounds"] == loss["rounds"]["both"] == 4
    assert joint["consecutive_groups"] == loss["groups"]["both"] == 1
    assert joint["longest"]["rounds"] == loss["longest"]["both"]["count"] == 3
    assert joint["longest"]["first_offset_s"] == 3598
    assert joint["longest"]["last_offset_s"] == 3602
    assert joint["gateway_no_reply"] == 1
    alias = survey.list()[0]["alias"]
    owner.revoke()
    with pytest.raises(Unavailable):
        survey.read("get_session_summary", {"alias": alias})


def test_legacy_connection_and_owned_moved_copy(tmp_path, monkeypatch):
    def instance(folder):
        exe = tmp_path / folder / "runtime" / "python.exe"
        exe.parent.mkdir(parents=True)
        exe.touch()
        (exe.parent.parent / "version.json").write_text(json.dumps(dict(
            product="Status Monitor Desktop", source="a"*40, version="0.5.0")))
        return config.Link(tmp_path / "data", exe, tmp_path / "test", tmp_path / "config.toml")
    old = instance("旧 バージョン")
    original = b'[mcp_servers.other]\ncommand = "unrelated"\n'
    old.config.write_bytes(original)
    spec = old.update(True)
    ticket = spec["env"]["STATUS_MONITOR_BINDING"]
    active = {ticket}
    monkeypatch.setattr(config, "connected", active.__contains__)
    assert old.state(spec) == "ready"
    assert old.identity(spec)["stale"] and old.identity(spec)["serving"] is None
    active.add(config.presence(ticket, "0.5.0 · aaaaaaa"))
    assert old.identity(spec)["serving"] == "0.5.0 · aaaaaaa"
    assert str(tmp_path) not in json.dumps(old.identity(spec))
    new = instance("新版 日本語")
    assert not new.moved(spec)
    old.command.unlink()
    assert not new.identity(spec)["pathValid"]
    assert new.moved(spec)
    marker = old.marker.read_bytes()
    old.marker.write_bytes(b"changed")
    assert not new.moved(spec)
    old.marker.write_bytes(marker)
    new.update(True)
    assert not old.valid(ticket)
    new.update(False)
    assert new.config.read_bytes() == original
