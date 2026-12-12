"""Exercise the actual startup gate with a disposable account and no installed data."""
from contextlib import nullcontext
import sys
from unittest.mock import Mock

import pytest

from dashboard.network_share import ReadError
from desktop import activity, features, mcp


@pytest.fixture
def startup(monkeypatch, tmp_path):
    monkeypatch.setattr(sys, "argv", ["desktop.mcp"])
    monkeypatch.setattr(activity, "active", nullcontext)
    monkeypatch.setattr(features, "root", lambda: tmp_path)
    grants = Mock(return_value=())
    monkeypatch.setattr(features.DesktopShare, "grants", grants)
    return grants


@pytest.mark.parametrize("fault,code,label", [
    ("args", 2, "invalid_arguments"), ("no_grants", 2, "sharing_disabled"),
    ("profile", 3, "profile_unavailable"), ("guard", 4, "activity_guard_unavailable"),
    ("busy", 5, "archive_busy"), ("too_many", 5, "archive_unavailable"),
    ("acl", 5, "archive_unavailable"),
])
def test_startup_errors_do_not_disclose(startup, fault, code, label, monkeypatch, capsys):
    denied = PermissionError("private-marker")
    if fault == "args":
        sys.argv.append("private-marker")
    if fault == "profile":
        monkeypatch.setattr(features, "root", Mock(side_effect=denied))
    if fault == "guard":
        monkeypatch.setattr(activity, "active", Mock(side_effect=denied))
    if fault == "busy":
        startup.side_effect = ReadError("archive_busy")
    if fault == "too_many":
        startup.return_value = tuple(f"{i:032x}" for i in range(9))
    if fault == "acl":
        startup.side_effect = denied
    assert mcp.main() == code
    out, err = capsys.readouterr()
    assert out == "" and err == f"status-monitor-mcp {label}\n"
    assert startup.call_count == (3 if fault == "busy" else int(code in (2, 5) and fault != "args"))


def test_transient_sidecar_rechecks_authorization(startup, tmp_path):
    startup.side_effect = [ReadError("archive_busy"), ()]
    assert not mcp.ready(features.DesktopShare(tmp_path))
    assert startup.call_count == 2
