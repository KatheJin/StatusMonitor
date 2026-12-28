"""Exercise the unchanged report grant reader against the same disposable preferences."""
from threading import Event
from time import monotonic

import pytest

from desktop.features import DesktopShare, grant_reports
from desktop.history_read import Archive, Unavailable
from desktop.history_share import Store
from dashboard.network_share import ReadError
from test_history_share import Owner, key


@pytest.mark.parametrize("old,history", [(False,False), (True,False), (False,True), (True,True)])
def test_separate_grants(tmp_path, old, history):
    owner = Owner(tmp_path)
    with owner.db() as db:
        db.execute("CREATE TABLE runs(id TEXT PRIMARY KEY, state TEXT)")
        db.execute("INSERT INTO runs VALUES (?,'completed')", (key(7),))
    grant_reports(owner, [key(7)] if old else [])
    legacy = DesktopShare(tmp_path)
    store = Store(owner.path, Archive(owner.monitor.path))
    if history:
        owner.grant()
    assert legacy.grants() == ((key(7),) if old else ())
    assert len(store.list()) == int(history)
    with pytest.raises(ReadError):
        legacy.read("get_session_summary", {}, Event(), monotonic()+3)
    with pytest.raises(Unavailable):
        store.read("list_network_runs", {})
    grant_reports(owner, [])
    assert not legacy.grants()
    assert len(store.list()) == int(history)
