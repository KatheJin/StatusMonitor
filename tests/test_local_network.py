from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from reporting import local_network as net, network_path as path
from reporting.host_history import append, open_writer, stamp
from reporting.local_network_text import render
from reporting.signals import signal


END = datetime(2024, 4, 8, tzinfo=timezone.utc)
NIC = "nic-123456abcdef"
OTHER = "nic-abcdef123456"


def before(seconds):
    return END - timedelta(seconds=seconds)


def reading(metric, offset, value, *, nic=NIC, observed=None, quality="ok", reason=None):
    at = before(offset)
    return signal(metric, nic, at, before(observed) if observed is not None else at,
                  value, interval=5, quality=quality, reason=reason)


def write_host(file, records):
    with closing(open_writer(file)) as db:
        append(db, records, END, 5)
    return file


def write_path(file, attempts):
    config = dict(version=path.VERSION, monitor=1, revision=2, vantage=path.vantage(), endpoints={
        "target": {"zone": "loopback", "url": "http://127.0.0.1/target"},
        "control": {"zone": "loopback", "url": "http://127.0.0.2/control"},
    })
    with closing(path.archive(file, config, path.validate_plan(config))) as db:
        for role, offset, outcome, status in attempts:
            at = stamp(before(offset))
            row = dict(started=at, ended=at, observed=at, outcome=outcome, status=status,
                       timings=dict.fromkeys(path.STAGES), adapter=None, reason=None if outcome else "unavailable")
            path.save(db, role, row)
    return file


def test_same_adapter_direction_and_instant_required_for_utilization(tmp_path):
    records = [
        reading("link_up", 2, 1), reading("rx", 2, 100), reading("rx_capacity", 2, 1000),
        reading("tx", 2, 0), reading("tx_capacity", 3, 1000),
        reading("rx_errors", 2, 0), reading("tx_discards", 2, 2),
        reading("rx_capacity", 2, 1, nic=OTHER), reading("link_up", 2, 0, nic=OTHER),
    ]
    r = net.diagnose(host=write_host(tmp_path/"host", records), end=END)
    iface = r["host"]["interfaces"][NIC]
    assert iface["utilization"] == {"rx": {"percent": 80, "evidence": [records[1].id, records[2].id]}}
    assert iface["measurements"]["tx"]["value"] == 0
    facts = {f["code"]: f for f in r["link_observations"]}
    assert facts["link_down"]["scope"] == OTHER
    assert facts["busy_interface"]["evidence"] == [records[i].id for i in (1, 2, 0)]
    assert facts["packet_counter_increased"]["metric"] == "tx_discards"
    assert r["next_check"] == {"code": "need_path_evidence", "evidence": []}


def test_asof_bounds_stale_and_new_reset_superseding_good(tmp_path):
    records = [
        reading("rx", 300, 12), reading("rx", 30, None, quality="reset", reason="counter_decreased"),
        reading("rx", 1, 400, observed=-1), reading("rx", 0, 1),
        reading("link_up", 31, 0), reading("tx_errors", 301, 5), reading("tx", 300, 0),
    ]
    r = net.diagnose(end=END, host=write_host(tmp_path/"host", records))
    ms = r["host"]["interfaces"][NIC]["measurements"]
    assert ms["rx"]["quality"] == "reset" and ms["rx"]["value"] is None and ms["rx"]["fresh"]
    assert "tx_errors" not in ms and ms["tx"]["value"] == 0
    assert not ms["link_up"]["fresh"] and not r["link_observations"]


@pytest.mark.parametrize(("offsets", "compare"), [((120, 110), True), ((121, 119), False), ((30, 18), False)])
def test_recent_path_pair_and_historical_counts(tmp_path, offsets, compare):
    p = write_path(tmp_path/"path", [("target", offsets[0], "http_status_error", 503),
                                     ("control", offsets[1], "http_ok", 200)])
    r = net.diagnose(end=END, path=p, monitor=1, revision=2)
    assert r["path"]["endpoints"]["target"]["counts"] == {"http_status_error": 1}
    assert [c["code"] for c in r["comparisons"]] == (["target_failed_control_ok"] if compare else [])
    expected = "http_status_error" if offsets[0] <= 120 else "need_path_evidence"
    assert r["next_check"]["code"] == expected
    for lang in ("zh-CN", "ja-JP", "en-US"):
        text = render(r, lang)
        assert "503" in text and r["path"]["endpoints"]["target"]["latest"]["evidence_id"] in text
        assert "127.0.0.1" not in text


def test_latest_unknown_cannot_establish_path_health(tmp_path):
    p = write_path(tmp_path/"path", [("target", 5, "http_ok", 200), ("target", 2, None, None)])
    r = net.diagnose(end=END, path=p, monitor=1, revision=2)
    assert r["next_check"]["code"] == "need_path_evidence"
    assert r["path"]["endpoints"]["target"]["counts"] == {"http_ok": 1, "unknown": 1}


def test_independent_sources_cli_error_and_missing_file(tmp_path, capsys):
    h = write_host(tmp_path/"host", [reading("link_up", 1, 1)])
    p = write_path(tmp_path/"path", [])
    assert net.main(["--host-history", str(h), "--path-history", str(p), "--monitor", "1", "--revision", "3",
                     "--at", stamp(END), "--format", "json"]) == 2
    raw = capsys.readouterr().out
    r = json.loads(raw)
    assert r["path"]["status"] == "unavailable_or_scope_mismatch"
    assert r["host"]["interfaces"][NIC]["measurements"]["link_up"]["value"] == 1
    assert str(tmp_path) not in raw
    absent = tmp_path/"absent"
    assert net.main(["--host-history", str(absent)]) == 2
    assert not absent.exists()
    for args in (["--monitor", "1"], ["--minutes", "0"], ["--at", "2024-04-08"], ["--at", "2099-01-01T00:00:00Z"]):
        with pytest.raises(SystemExit) as exc:
            net.main(args)
        assert exc.value.code == 2


def test_corrupt_host_keeps_path_and_scope_is_redacted(tmp_path):
    host = write_host(tmp_path/"host", [reading("link_up", 2, 1)])
    with closing(sqlite3.connect(host)) as db, db:
        db.execute("UPDATE signals SET payload='private local content'")
    r = net.diagnose(end=END, host=host, path=write_path(tmp_path/"path", []), monitor=1, revision=2)
    assert r["host"]["status"] == "unavailable" and r["path"]["status"] == "loaded"
    assert "private local content" not in json.dumps(r)


@pytest.mark.parametrize("remote", ["//remote.invalid/share/records.db", r"\\remote.invalid\share\records.db"])
def test_reject_network_paths_before_filesystem_access(remote):
    with pytest.raises(ValueError):
        net.local_file(remote)


def test_missing_default_archive_is_an_explicit_no_evidence_result(tmp_path, monkeypatch, capsys):
    absent = tmp_path / "never-created"
    monkeypatch.setenv("STATUSMONITOR_HOST_HISTORY", str(absent))
    assert net.main(["--at", stamp(END), "--format", "json"]) == 0
    report = json.loads(capsys.readouterr().out)
    assert report["host"] == {"status": "archive_absent"}
    assert report["path"] == {"status": "not_supplied"}
    assert not report["comparisons"] and not report["link_observations"]
    assert not absent.exists()


def test_unavailable_denominator_preserves_measured_traffic(tmp_path):
    records = [reading("rx", 2, 1234), reading("rx_capacity", 2, 0), reading("link_up", 2, 1)]
    r = net.diagnose(host=write_host(tmp_path / "host", records), end=END)
    iface = r["host"]["interfaces"][NIC]
    assert iface["measurements"]["rx"]["value"] == 1234
    assert not iface["utilization"] and not r["link_observations"]
