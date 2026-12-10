"""Recovery never replays a ticket, overwrites a conflicting report or restores a grant."""
import json

import pytest

from desktop.engine import DesktopRuns
from desktop import recovery
from desktop.sender import DispatchHistory


def test_restore_cannot_resurrect_approvals_and_rolls_back_conflicts(tmp_path, monkeypatch):
    # ACL and data-root identity have a separate native Windows acceptance. Exercise the transaction here.
    base = tmp_path / "desktop"
    history = base / "History"
    history.mkdir(parents=True)
    runs = DesktopRuns(history / "network.db")
    runs.setup()
    runs.pool.shutdown()
    first, second = "a" * 32, "b" * 32
    row = (first, "lab", "synthetic", "2026-01-01T12:00:00Z", 1, "completed", "{}")
    monkeypatch.setattr(recovery, "private_root", lambda path, **_: path)
    with runs.db() as db:
        db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)", row)
        db.execute("INSERT INTO desktop_shares VALUES(?)", (first,))
        db.execute("INSERT INTO desktop_preferences VALUES ('language','ja-JP')")
    file = tmp_path / "recovery.smbackup"
    recovery.save(base, file)
    with pytest.raises(FileExistsError):
        recovery.save(base, file)
    archive = json.loads(file.read_bytes())
    assert set(archive) == {"format", "runs", "accounting", "language", "content_sha256"} and archive["language"] == "ja-JP"
    archive.pop("content_sha256")
    archive["runs"].insert(0, [second, *row[1:]])
    archive["runs"][1][2] = "other"
    bad = tmp_path / "conflict.smbackup"
    bad.write_text(json.dumps(recovery.seal(archive)))
    with pytest.raises(ValueError):
        recovery.restore(base, bad)
    with runs.db() as db:
        assert db.execute("SELECT id FROM runs").fetchall()[0][0] == first
        assert db.execute("SELECT count(*) FROM desktop_restored").fetchone()[0] == 0
        assert db.execute("SELECT id FROM desktop_shares").fetchone()[0] == first
    recovery.restore(base, file)
    assert not runs.history()["shared"]
    reader = object.__new__(DispatchHistory)
    reader.path = runs.path
    with pytest.raises(ValueError, match="read-only"):
        reader.report(first)
    assert runs.report(first)["state"] == "completed"


def test_export_full_selected_report_and_keep_existing_file(tmp_path):
    from desktop.engine import control

    private = tmp_path / "Desktop" / "History"
    private.mkdir(parents=True)
    runs = DesktopRuns(private / "network.db")
    key = "e" * 32
    try:
        runs.setup()
        evidence = json.dumps({"resources": {"fixture": "x" * 140000}})
        with runs.db() as db:
            db.execute("INSERT INTO runs VALUES(?,?,?,?,?,?,?)",
                       (key, "lab", "synthetic", "2026-01-01T00:00:00Z", 0, "completed", evidence))
        output = tmp_path / "report.json"
        cmd = {"action": "export", "id": key, "file": str(output)}
        assert control(cmd, runs, {}) == {"saved": True}
        exported = json.loads(output.read_bytes())
        assert exported["id"] == key and exported["evidence"] == json.loads(evidence)
        assert exported["assessment"]["independent_reference"]["pilot"] == "not_configured"
        output.write_bytes(b"existing content")
        with pytest.raises(FileExistsError):
            control(cmd, runs, {})
        assert output.read_bytes() == b"existing content"
        with pytest.raises(ValueError):
            control(dict(cmd, file=str(private / "report.json")), runs, {})
    finally:
        runs.pool.shutdown()
