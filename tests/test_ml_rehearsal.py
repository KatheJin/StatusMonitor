"""Exercise the rehearsal's isolation and privacy checks without Docker or PostgreSQL."""
from types import SimpleNamespace

import pytest

from scripts import ml_rehearsal as drill


@pytest.mark.parametrize("change", [
    "source_volume", "wrong_project", "wrong_service", "bind", "extra_mount", "wrong_destination",
])
def test_wrong_clone_identity_fails_closed(change, monkeypatch):
    project = "sm-ml-test"
    name = project + "_rehearsal_data"
    labels = {"com.docker.compose.project": project, "com.docker.compose.service": "db"}
    mount = {"Type": "volume", "Name": name, "Destination": "/var/lib/postgresql/data"}
    mounts = [mount]
    if change == "source_volume":
        mount["Name"] = drill.ORIGINAL
    elif change == "wrong_project":
        labels["com.docker.compose.project"] = "statusmonitor"
    elif change == "wrong_service":
        labels["com.docker.compose.service"] = "worker"
    elif change == "bind":
        mount["Type"] = "bind"
    elif change == "extra_mount":
        mounts.append(mount.copy())
    else:
        mount["Destination"] = "/unrelated"
    inspection = {"Config.Labels": labels, "Mounts": mounts}
    monkeypatch.setattr(drill, "inspect", lambda container, field: inspection[field])
    with pytest.raises(RuntimeError):
        drill.mounted_volume("candidate", project, name)


def test_backup_refuses_repository_before_opening_any_files(monkeypatch):
    monkeypatch.setenv("LOCALAPPDATA", str(drill.ROOT))
    with pytest.raises(RuntimeError, match="Unsafe backup destination"):
        drill.protected_directory("unit-test")


def test_external_tool_failure_does_not_publish_sensitive_output(monkeypatch):
    failure = SimpleNamespace(returncode=7, stdout=b"private stdout", stderr=b"private stderr")
    monkeypatch.setattr(drill.subprocess, "run", lambda *args, **kwargs: failure)
    with pytest.raises(RuntimeError) as error:
        drill.run(["dummy"], label="restore")
    assert str(error.value) == "restore failed (exit 7)."


@pytest.mark.parametrize("succeeds", [False, True])
def test_archive_gets_final_filename_only_after_dump_succeeds(tmp_path, monkeypatch, succeeds):
    def fake_dump(args, *, label, stdout):
        stdout.write(b"fixture bytes")
        if not succeeds:
            raise RuntimeError("interrupted")

    monkeypatch.setattr(drill, "run", fake_dump)
    path = tmp_path / "source.dump"
    if succeeds:
        drill.save_archive(path, "fixture", "snapshot")
        assert path.read_bytes() == b"fixture bytes"
        assert not path.with_suffix(".dump.partial").exists()
    else:
        with pytest.raises(RuntimeError, match="interrupted"):
            drill.save_archive(path, "fixture", "snapshot")
        assert not path.exists()
        assert path.with_suffix(".dump.partial").exists()
