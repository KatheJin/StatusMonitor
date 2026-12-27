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
