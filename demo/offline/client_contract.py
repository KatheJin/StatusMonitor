"""Predeclared black-box expectations for the synthetic client fixture. Run with assertions."""
from demo.offline.client_fixture import A, B, WINDOWS

TOOLS = {"list_sessions", "get_session_summary", "get_monitoring_history", "get_incidents",
         "compare_sessions", "get_baseline"}
SUMMARY, HISTORY, EVENTS = "get_session_summary", "get_monitoring_history", "get_incidents"
COMPARE, BASE = "compare_sessions", "get_baseline"
DENIED = "authorization_unavailable"


def discover(call, names):
    sessions = call("list_sessions", {})["sessions"]
    assert len(sessions) == len(names)
    by_start = {item["start"]: item for item in sessions}
    aliases = {}
    for name in names:
        _, start, duration = WINDOWS[name]
        item = by_start[start]
        assert item["end"] == start + duration and item["zone"] == "UTC"
        aliases[name] = item["alias"]
    assert len(set(aliases.values())) == len(names)
    return aliases


def aligned(call, alias, *, origin=A, offset=4):
    args = dict(alias=alias)
    summary = call(SUMMARY, args)
    assert [summary["start"], summary["end"]] == [origin, origin + 60]
    history = call(HISTORY, args)
    events = call(EVENTS, args)
    for view in (summary, history, events):
        assert view["complete"] and view["scanned"] == [0, 60]
        assert view["resolution"] == "raw" and view["pairing"]
        assert view["cadence_s"] == 2
        roles = view["roles"]
        assert set(roles) == {"gateway", "ref1", "ref2"}
        for role, valid, replies, timeout, other, ms in (
                ("gateway", 60, 58, 2, 0, 3), ("ref1", 30, 19, 10, 1, 12),
                ("ref2", 30, 19, 10, 1, 24)):
            row = roles[role]
            assert row["missing"] == row["unavailable"] == 0
            assert row["expected"] == row["valid"] == valid
            assert row["counts"] == dict(reply=replies, timeout=timeout, unreachable=other)
            assert row["median"] == row["maximum"] == ms
        assert sum(r["counts"]["reply"] for r in roles.values()) == 96
        assert sum(r["valid"] for r in roles.values()) == 120
    blocks = [(0, 60-offset), (60-offset, 60)] if offset else [(0, 60)]
    assert [(d["start"], d["end"]) for d in history["detail"]] == blocks
    observed = {r: [d["slot"] for d in events["detail"] if d["role"] == r] for r in roles}
    assert observed["ref1"] == observed["ref2"] == [6, 8, 10, 12, 14, 16, 18, 20, 22, 24, 26]
    assert observed["gateway"] == [45, 55]
    assert all(d["status"] == ("unreachable" if d["slot"] == 26 else "timeout")
               for d in events["detail"])
    context = call(EVENTS, dict(args, start=6, end=28, margin=5))
    assert [context[s]["active_s"] for s in ("before", "during", "after")] == [5, 22, 5]
    assert context["during"]["pair"] == events["pair"] == dict(
        rounds=11, gatewayReplies=11, unknown=0, span_s=20, nominal_s=22, outage_s=None)
    assert context["during"]["roles"]["gateway"]["counts"]["reply"] == 22
    assert call(SUMMARY, dict(args, start=0, end=1))["roles"]["ref1"]["valid"] == 1
    assert call(SUMMARY, dict(args, start=59, end=60))["roles"]["ref1"]["valid"] == 0
    for bad in (dict(start=-1), dict(end=61), dict(start=60)):
        call(SUMMARY, args | bad, DENIED)
    return dict(start=events["start"], slots=observed, pair=events["pair"])


def gaps(call, ids):
    gap = call(EVENTS, dict(alias=ids["gap"]))
    assert gap["pair"]["gatewayReplies"] == 10 and gap["pair"]["unknown"] == 1
    assert gap["roles"]["gateway"]["missing"] == 1
    args = dict(alias=ids["long"])
    cursor = None
    for tool, spans in ((HISTORY, [[0, 480], [480, 960], [960, 1020]]),
                        (EVENTS, [[0, 900], [900, 1020]])):
        query = args.copy()
        for i, span in enumerate(spans):
            page = call(tool, query)
            assert page["scanned"] == span and not page["complete"]
            assert [page["start"], page["end"]] == [B + x for x in span]
            assert ("next" in page) == (i < len(spans) - 1)
            assert page["truncated"] == (tool == EVENTS and i == 0)
            if "next" in page:
                query = dict(args, cursor=page["next"])
                if i == 0 and tool == HISTORY:
                    cursor = page["next"]
                    call(HISTORY, dict(query, end=960), "stale_cursor")
            if tool == EVENTS and i == 0:
                assert len(page["detail"]) == 32
    # Re-query narrower windows for clipped events, using the page origin for slots.
    points = []
    for start in range(0, 60, 10):
        v = call(EVENTS, dict(args, start=start, end=start + 10))
        assert v["complete"] and not v["truncated"]
        points += [(v["scanned"][0] + d["slot"], d["role"]) for d in v["detail"]]
    assert len(points) == len(set(points)) == 120
    assert set(points) == {(i, r) for r in ("gateway", "ref1", "ref2")
                           for i in range(0, 60, 1 if r == "gateway" else 2)}
    for start, valid, missing, unavailable, rate in (
            (60, 0, 60, 0, None), (120, 0, 0, 60, None),
            (180, 59, 1, 0, 0), (240, 60, 0, 0, 0)):
        row = call(SUMMARY, dict(args, start=start, end=start+60))["roles"]["gateway"]
        assert (row["valid"], row["missing"], row["unavailable"], row["noReply"]) == (
            valid, missing, unavailable, rate)
    old = call(EVENTS, dict(alias=ids["expired"]))
    assert old["resolution"] == "minute" and old["roles"]["ref1"]["valid"] == 30
    assert not old["pairing"] and old["pair"] is None and not old["detail"]
    return dict(args, cursor=cursor)


def comparisons(call, ids):
    focus = ids["focus"]
    first = dict(alias=focus, reference=ids["day1"])
    row = call(COMPARE, first)
    assert row["prior"] and row["matched"] and row["medianDelta"] == 30
    for name, flag in (("different", "matched"), ("later", "prior")):
        args = dict(first, reference=ids[name])
        call(COMPARE, args, DENIED)
        row = call(COMPARE, dict(args, descriptive=True))
        assert not row[flag] and row["medianDelta"] is None
    call(COMPARE, dict(first, reference=ids["A"]), DENIED)
    call(COMPARE, dict(first, alias=ids["A"]), DENIED)
    prior = [ids[f"day{i}"] for i in (3, 2, 1)]
    args = dict(alias=focus, references=prior, hour=10, control=9)
    for days in (7, 30):
        row = call(BASE, dict(args, days=days))
        assert row["zone"] == "UTC" and len(row["rows"]) == days
        assert [r[0] for r in row["rows"][-3:]] == ["2026-01-12", "2026-01-13", "2026-01-14"]
        assert [r[1]["median"] for r in row["rows"][-3:]] == [30, 40, 50]
        assert [r[2]["median"] for r in row["rows"][-3:]] == [10]*3
        assert row["referenceDays"] == row["validDays"] == row["higher"] == 3
        assert row["typical"] == 40 and row["medianDelta"] == 30
    few = call(BASE, dict(args, references=prior[:2]))
    assert few["referenceDays"] == 2 and few["typical"] is None
    midnight = call(BASE, dict(args, alias=ids["night"], hour=15, control=14))
    assert midnight["rows"][-1][0] == "2026-01-14" and midnight["typical"] is None


def exercise(call, owner):
    assert __debug__
    ids = discover(call, WINDOWS)
    answer = aligned(call, ids["A"])
    bookmark = gaps(call, ids)
    comparisons(call, ids)
    owner.revoke()
    assert call("list_sessions", {})["sessions"] == []
    call(SUMMARY, dict(alias=ids["A"]), DENIED)
    call(HISTORY, bookmark, DENIED)
    owner.grant("long")
    new = discover(call, ["long"])["long"]
    assert new != ids["long"]
    call(HISTORY, bookmark, DENIED)
    call(HISTORY, dict(bookmark, alias=new), "stale_cursor")
    assert call(HISTORY, dict(alias=new))["scanned"] == [0, 480]
    owner.revoke()
    return answer
