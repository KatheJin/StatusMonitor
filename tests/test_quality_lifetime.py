from contextlib import closing
from time import time
import pytest
from desktop import monitor as m
from desktop.timeline import series


def test_rolling_window_and_opt_in():
    limit = m.RollingBudget(2)
    assert limit.take(10) and limit.take(20)
    assert not limit.take(3609.999)
    assert limit.take(3610) and not limit.take(3611)
    spec = dict(scope="public", seconds=0, cadence=15, budget=720, target="https://example.org/", consent=True)
    assert m.validate(spec) == spec
    for patch in [dict(consent=False), dict(seconds=-1), dict(budget=0), dict(cadence=5)]:
        with pytest.raises(ValueError):
            m.validate(spec | patch)


def test_recent_points_survive_old_start_and_abrupt_exit(tmp_path):
    path = tmp_path / 'series.db'
    m.setup(path)
    now = time()
    with closing(m.connect(path)) as db, db:
        db.execute("INSERT INTO sessions VALUES('x',?,'host','',15,0,0,0,'running',NULL)", (now-9*86400,))
        for at in (now-8*86400, now-30, now-15):
            m.point(db, "x", at, "sample", dict(ended=at+.01, values={"cpu":95}, interfaces=[], network={}))
    mon = m.Monitor(path)
    result = series(mon)
    assert result["current"]["state"] == "interrupted" and not mon.running()
    assert result["view"]["samples"] == 2 and result["view"]["reportId"].startswith("series.")
    with closing(m.connect(path)) as db:
        assert db.execute("SELECT count(*) FROM points").fetchone()[0] == 2
