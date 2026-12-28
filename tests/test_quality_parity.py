"""The existing writer and history API versus the independent reader."""
import sqlite3
from contextlib import closing
from types import SimpleNamespace

import pytest

from desktop import monitor, quality_store
from desktop.history_read import Archive
from scripts.quality_preview import ORIGIN, delayed, quiet, seed


@pytest.mark.parametrize("pattern", [delayed, quiet])
@pytest.mark.parametrize("bounds", [(0, 120), (27, 83), (60, 120)])
def test_same_saved_selection(tmp_path, pattern, bounds):
    path = tmp_path / "series.db"
    monitor.setup(path)
    with closing(monitor.connect(path)) as db:
        key = seed(db, path, ORIGIN, 120, pattern, 1)
    start, end = bounds
    before = path.read_bytes()
    old = quality_store.history(SimpleNamespace(path=path), key, ORIGIN+start, ORIGIN+end, single=True)
    archive = Archive(path)
    new = archive.summary(archive.select(key, start=start, end=end))
    for role in ("gateway", "ref1", "ref2"):
        for metric in ("valid", "expected", "missing", "unavailable", "noReply", "coverage",
                       "median", "p95", "jitter", "maximum"):
            assert old["roles"][role][metric] == new["roles"][role][metric]
    run = old["findings"]["loss"]["longest"].get("both")
    if run:
        assert run["count"] == new["pair"]["rounds"]
        assert run["gateway"]["reply"] == new["pair"]["gatewayReplies"]
    else:
        assert new["pair"] is None
    assert before == path.read_bytes()


def test_window_routes_without_listener(tmp_path):
    from dashboard.api import BASE, create_app
    from demo.offline.archive import add, create, EPOCH
    from desktop.history_read import review
    path = tmp_path/"series.db"
    create(path)
    with closing(sqlite3.connect(path)) as db, db:
        sid = add(db)
    host = SimpleNamespace(monitor=SimpleNamespace(path=path), history=lambda: {})
    app = create_app(None, network=host)
    endpoints = {r.path: r.endpoint for r in app.routes}
    args = dict(key=sid, start=EPOCH, end=EPOCH+120)
    assert endpoints[BASE+"/network-evidence"](**args) == review(path, **args)
    result = endpoints[BASE+"/network-history-compare"](**args, mode="context", offset=60, duration=8)
    assert result["during"]["pair"]["rounds"] == 4


def test_desktop_owner_and_stdio_entry(tmp_path, monkeypatch):
    """Use the actual owner row factory. Replace the profile and OS guard before entry."""
    from contextlib import nullcontext
    import io
    import json
    import sys

    from demo.offline.archive import add, create, EPOCH
    from desktop import activity, engine, features, mcp

    for folder in ("History", "Monitoring"):
        (tmp_path / folder).mkdir()
    archive = tmp_path / "Monitoring" / "series.db"
    create(archive)
    with closing(sqlite3.connect(archive)) as db, db:
        sid = add(db)
    owner = engine.DesktopRuns(tmp_path / "History" / "network.db")
    owner.monitor = SimpleNamespace(path=archive)
    try:
        owner.setup()

        def action(name, **values):
            return engine.control(dict(action=name, value=json.dumps(values)), owner, {})

        cancelled = action("historyPreview", key=sid, start=EPOCH, end=EPOCH + 120,
                           roles=["ref1"], grain=60, latency=False, compare=False, minutes=5)
        assert action("historyCancel", ticket=cancelled["ticket"]) == {"cancelled": True}
        from desktop.history_read import Unavailable
        with pytest.raises(Unavailable):
            action("historyEnable", ticket=cancelled["ticket"])
        preview = action("historyPreview", key=sid, start=EPOCH, end=EPOCH + 120,
                         roles=["ref1"], grain=60, latency=False, compare=False, minutes=5)
        assert action("historyStatus") == {"shared": []}
        alias = action("historyEnable", ticket=preview["ticket"])["alias"]
        assert action("historyStatus")["shared"] == [preview["preview"]]
        calls = [
            dict(id=1, method="initialize", params={"protocolVersion": "2025-06-18"}),
            dict(method="notifications/initialized"),
            dict(id=2, method="tools/call", params={"name": "get_session_summary",
                                                  "arguments": {"alias": alias}}),
        ]
        data = "".join(json.dumps(dict(jsonrpc="2.0", **c)) + "\n" for c in calls)
        output = io.BytesIO()
        with monkeypatch.context() as patch:
            patch.setattr(features, "root", lambda: tmp_path)
            patch.setattr(activity, "active", nullcontext)
            patch.setattr(sys, "argv", ["desktop.mcp", "--history"])
            patch.setattr(sys, "stdin", SimpleNamespace(buffer=io.BytesIO(data.encode())))
            patch.setattr(sys, "stdout", SimpleNamespace(buffer=output))
            assert mcp.main() == 0
            action("historyRevoke")
            assert mcp.main() == 2
        frame = json.loads(output.getvalue().splitlines()[-1])["result"]
        roles = json.loads(frame["content"][0]["text"])["roles"]
        assert set(roles) == {"ref1"}
        assert "median" not in roles["ref1"]
        assert roles["ref1"]["valid"] == 60
    finally:
        owner.pool.shutdown(wait=True)
