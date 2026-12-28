"""Synthetic expectations for the hosted acceptance. No profile discovery or grant writes."""
from contextlib import closing
import time

from demo.offline.client_contract import aligned, BASE, COMPARE, DENIED, HISTORY, SUMMARY
from demo.offline.client_fixture import minute, ROLES


def seed(path, origin, *, recent):
    # Only between native launches. Make each intended selection the latest full session.
    from desktop import monitor
    from scripts.quality_preview import seed as record

    with closing(monitor.connect(path)) as db:
        if recent:
            record(db, path, origin, 60, minute, 1)
        else:
            record(db, path, origin-1200, 120, lambda *_: 999, 9)  # adjacent, never shared
            record(db, path, origin-1080, 1020, lambda *_: 10, 3)


def grants(sessions, origin, *, both):
    expected = {origin: 60}
    if both:
        expected[origin-1080] = 1020
    assert len(sessions) == len(expected)
    ids = {}
    for item in sessions:
        start = item["start"]
        assert set(item) == {"alias", "start", "end", "zone", "grain_s", "roles", "fields",
                             "compare", "expires"}
        assert item["end"] == start + expected[start] and item["zone"] == "UTC"
        assert item["roles"] == ROLES and item["grain_s"] == 1
        assert item["fields"] == ["counts", "latency", "events", "pairs"]
        assert item["compare"] is True and item["expires"] > time.time()
        ids[start] = item["alias"]
    assert ids.keys() == expected.keys() and len(set(ids.values())) == len(expected)
    return ids


def read_windows(call, origin):
    ids = grants(call("list_sessions", {})["sessions"], origin, both=True)
    short, long = ids[origin], ids[origin-1080]
    assert aligned(call, short, origin=origin, offset=0)["start"] == origin
    call(SUMMARY, dict(alias=short, roles=["host"]), "invalid")
    comparison = call(COMPARE, dict(alias=short, reference=long))
    assert comparison["prior"] and comparison["matched"] and comparison["medianDelta"] == 2
    baseline = call(BASE, dict(alias=short, references=[long]))
    assert baseline["referenceDays"] == 0 and baseline["typical"] is None
    page = call(HISTORY, dict(alias=long))
    assert page["scanned"] == [0, 480] and not page["complete"]
    bookmark = dict(alias=long, cursor=page["next"])
    assert call(HISTORY, bookmark)["scanned"] == [480, 960]
    return short, bookmark


def after_revoke(call, old, bookmark):
    assert call("list_sessions", {}) == {"sessions": []}
    call(SUMMARY, dict(alias=old), DENIED)
    call(HISTORY, bookmark, DENIED)


def after_regrant(call, origin, old, bookmark):
    new = grants(call("list_sessions", {})["sessions"], origin, both=False)[origin]
    assert new not in (old, bookmark["alias"])
    call(SUMMARY, dict(alias=old), DENIED)
    call(HISTORY, bookmark, DENIED)
    call(HISTORY, dict(bookmark, alias=new), "stale_cursor")
    result = call(SUMMARY, dict(alias=new))
    assert result["start"] == origin and result["roles"]["gateway"]["counts"]["reply"] == 58
