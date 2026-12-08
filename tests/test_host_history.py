from contextlib import closing
from datetime import datetime, timedelta, timezone
import json
import sqlite3

import pytest

from reporting import __main__ as cli, host_history as archive, host_monitor
from reporting.correlation import anchors
from reporting.evidence import Scope, summarize
from reporting.host import convert
from reporting.signals import signal


T = datetime(2025, 1, 1, tzinfo=timezone.utc)


def test_malformed_stream_preserves_gap_and_reports_only_category(monkeypatch, capsys):
    monkeypatch.setattr(host_monitor, "packets", lambda *args, **kwargs: (row for row in [{"private-fake": [1]}]))
    monkeypatch.setattr(host_monitor, "append", lambda *args: pytest.fail("Invalid sample reached archive"))
    with pytest.raises(host_monitor.ps.ScriptFailure, match="^data_parse_failed$"):
        host_monitor.run(None, 1, 1, 7, 32, host_monitor.Latest(1))
    message = capsys.readouterr().err
    assert "data_parse_failed" in message and "private-fake" not in message


def at(seconds):
    return T+timedelta(seconds=seconds)


def evidence():
    scope = Scope(1,1,T,at(120))
    rows = [dict(id=1, checked_at=at(45), is_up=True, status_code=200,
                 response_time_ms=900, error_category=None, prediction=None)]
    return dict(scope=dict(monitor=1,revision=1,start=T.isoformat(), end=at(120).isoformat(),
                           snapshot_at=at(121).isoformat(), timezone="UTC"),
                **summarize(scope,rows,None), anchors=anchors(scope,rows,None,[]),
                incidents=dict(overlapping=0,first_20=[]))


def cpu(t, value=93, observed=None):
    return signal("cpu","host",at(t),at(t if observed is None else observed),value)


def test_persistence_dedup_asof_end_and_incomplete_sources(tmp_path):
    path = tmp_path/"telemetry"
    with closing(archive.open_writer(path)) as db:
        power = signal("suspend","host",at(3),at(5),1)
        archive.append(db,[cpu(0),cpu(44),power],at(45),2)
        late = signal("suspend","host",at(3),at(122),1)
        archive.append(db,[cpu(45,observed=125),cpu(120),late],at(125),2)
    records,info = archive.read_history(path,evidence())
    assert {r.id:r.observed_at for r in records} == {r.id:r.observed_at for r in [cpu(0),cpu(44),power]}
    assert info["internal_gaps"]==1 and info["samples"]==2
    assert archive.read_history(tmp_path/"missing",evidence())[1]["status"]=="archive_absent"
    with closing(sqlite3.connect(tmp_path/"foreign")) as db:
        db.execute("CREATE TABLE user_records(id)")
    with pytest.raises(ValueError):
        archive.open_writer(tmp_path/"foreign")
    with pytest.raises(ValueError):
        archive.read_history(tmp_path/"foreign",evidence())


def test_retention_and_row_cap(tmp_path):
    with closing(archive.open_writer(tmp_path/"samples")) as db:
        archive.append(db,[cpu(-90000)]+[cpu(i) for i in range(31)],at(31),3,days=1,max_rows=32)
        assert db.execute("SELECT count(*) FROM signals").fetchone()==(31,)
        archive.append(db,[cpu(i) for i in range(31,75)],at(75),3,days=1,max_rows=32)
        assert db.execute("SELECT count(*),min(event) FROM signals").fetchone()==(32,archive.stamp(at(43)))


@pytest.mark.parametrize("status", ["loaded", "missing", "corrupt", "disabled"])
def test_real_report_entry_reads_only_prior_archive_evidence(tmp_path, monkeypatch, capsys, status):
    path=tmp_path/"host.db"
    if status=="loaded":
        with closing(archive.open_writer(path)) as db:
            archive.append(db,[cpu(44),cpu(45.5,10)],at(46),2)
    elif status=="corrupt":
        path.write_bytes(b"invalid")
    monkeypatch.setenv("STATUSMONITOR_HOST_HISTORY",str(path))
    monkeypatch.setattr(cli,"collect",lambda _:evidence())
    args=["--monitor","1","--revision","1","--start",T.isoformat(),"--end",at(120).isoformat(),"--format","json"]
    assert cli.main(args+(["--no-host-history"] if status=="disabled" else []))==0
    corr=json.loads(capsys.readouterr().out)["correlation"]
    event,=corr["timeline"]
    if status=="loaded":
        assert event["aligned"]==[cpu(44).id]
        assert event["candidates"][0]["code"]=="host_contention"
        assert "不能确认根因" in event["candidates"][0]["limitation"]
    else:
        assert event["candidates"][0]["code"]=="insufficient"
        assert corr["capture_status"]=={"corrupt":"invalid_or_unavailable","missing":"archive_absent",
                                       "disabled":"not_requested"}[status]


def test_large_interval_uses_prior_neighborhood_with_explicit_scope(tmp_path,monkeypatch):
    path=tmp_path/"measurements.db"
    with closing(archive.open_writer(path)) as db:
        archive.append(db,[cpu(i) for i in range(100)],at(100),1)
    monkeypatch.setattr(archive,"MAX_RECORDS",10)
    records,info=archive.read_history(path,evidence())
    assert records==[cpu(45)] and info["status"]=="archive_event_neighborhoods"
    assert info["samples"]==100


def test_metric_exposition_expires_and_never_maps_missing_to_zero(monkeypatch):
    latest=host_monitor.Latest(2)
    s=signal("rx","nic-123456abcdef",at(2),at(2),None,0,"missing","no_previous")
    latest.sample=at(2).timestamp(),(s,cpu(2,0))
    monkeypatch.setattr(host_monitor.time,"time",lambda:at(3).timestamp())
    stamp,measure=latest.collect()
    assert [m.value for m in measure.samples]==[0]
    assert measure.samples[0].labels["metric"]=="cpu"
    monkeypatch.setattr(host_monitor.time,"time",lambda:at(15).timestamp())
    assert list(latest.collect())[1].samples==[]


def test_native_rate_continuity_on_chunk_and_restart():
    def raw(t,counter):
        stamp=at(t).isoformat()
        return dict(cpu_at=stamp,memory_at=stamp,disk_at=stamp,cpu=10,memory=80,physical_adapters=1,
                    disk_read=counter,disk_write=0,read_ticks=0,read_ops=0,write_ticks=0,write_ops=0,
                    freq=100,tick=t*100,nics=[])
    def read(t,n,prev):
        p=dict(observed=at(t).isoformat(),samples=[raw(t,n)],power=[],power_status="ok")
        return next(r for r in convert(p,2,prev) if r.metric=="disk_read")
    assert read(4,20,raw(2,10)).value==5
    assert read(4,20,None).reason=="no_previous"
    assert read(4,5,raw(2,10)).quality=="reset"
    assert read(40,30,raw(2,10)).reason=="long_gap"


def test_one_writer_per_archive_releases_on_exit(tmp_path):
    path=tmp_path/"archive.db"
    with host_monitor.writer_lock(path):
        with pytest.raises(OSError):
            with host_monitor.writer_lock(path):
                pytest.fail("Two collectors obtained the same archive.")
    with host_monitor.writer_lock(path):
        assert not path.exists()  # the lock file contains no evidence
