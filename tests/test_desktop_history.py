"""Desktop archive contracts use disposable files and a simulated collector."""
from contextlib import closing
import shutil
import sqlite3

import pytest

from dashboard.network_runs import APP_ID, Busy, STAGES
from desktop.engine import CAPACITY, DesktopRuns


def test_version_retention_restart_and_consent(tmp_path):
    file = tmp_path / "network.db"
    runs = DesktopRuns(file)
    def fixture(mode, save):
        for stage in STAGES:
            save(stage, {"fixture": mode})
    runs.execute = fixture
    try:
        runs.setup()
        with runs.db() as db:
            assert db.execute("PRAGMA application_id").fetchone()[0] == APP_ID
            assert db.execute("PRAGMA user_version").fetchone()[0] == 1
            for i in range(20):
                db.execute("INSERT INTO runs VALUES (?,?,?,'2000-01-01',0,'completed','{}')",
                           (f"{i:032x}", "lab", "synthetic"))
        key = runs.start("internet-once")
        runs.pool.shutdown()
        assert runs.history()["desktop_public_used"] is True
        assert len(runs.history()["items"]) == 20
        with runs.db() as db:
            row = db.execute("SELECT profile,state,evidence FROM runs WHERE id=?", (key,)).fetchone()
            assert (row["profile"], row["state"]) == ("internet-once", "completed")
            assert '"fixture": "internet-once"' in row["evidence"]
            db.execute("UPDATE runs SET epoch=0 WHERE id=?", (key,))
        with pytest.raises(Busy):
            runs.start("internet-once")
        with runs.db() as db:
            db.execute("UPDATE runs SET state='running' WHERE id=?", (key,))
        backup = tmp_path / "backup.db"
        shutil.copyfile(file, backup)
        runs.setup()
        assert runs.history()["items"][0]["state"] == "interrupted"
        assert backup.read_bytes() != file.read_bytes()
        with closing(sqlite3.connect(backup)) as db:
            assert db.execute("SELECT state FROM runs WHERE id=?", (key,)).fetchone()[0] == "running"
    finally:
        runs.pool.shutdown()


def test_bad_version_corruption_lock_and_disk_pressure(tmp_path, monkeypatch):
    file = tmp_path / "network.db"
    runs = DesktopRuns(file)
    try:
        runs.setup()
        with runs.db() as db:
            assert db.execute("PRAGMA max_page_count").fetchone()[0] * db.execute("PRAGMA page_size").fetchone()[0] == CAPACITY
            db.execute("PRAGMA user_version=2")
        before = file.read_bytes()
        with pytest.raises(ValueError, match="version"):
            runs.setup()
        assert file.read_bytes() == before
        with closing(sqlite3.connect(file)) as other:
            other.execute("PRAGMA user_version=1")
            other.execute("BEGIN EXCLUSIVE")
            with pytest.raises(sqlite3.OperationalError, match="locked"):
                runs.start("lab")
        usage = shutil.disk_usage(tmp_path)._replace(free=0)
        monkeypatch.setattr(shutil, "disk_usage", lambda _: usage)
        with pytest.raises(OSError, match="space"):
            runs.start("lab")
        assert not runs.history()["items"]
        with runs.read_db() as db, pytest.raises(sqlite3.OperationalError, match="readonly"):
            db.execute("DELETE FROM runs")
        file.unlink()
        with pytest.raises(sqlite3.OperationalError):
            runs.history()
        assert not file.exists()
        file.write_bytes(b"unreadable desktop archive")
        with pytest.raises((ValueError, sqlite3.DatabaseError)):
            runs.setup()
        assert file.read_bytes() == b"unreadable desktop archive"
    finally:
        runs.pool.shutdown()
