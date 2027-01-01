"""Offline black-box expectations shared by the external stdio runs."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from demo.offline.client_contract import exercise, TOOLS
from demo.offline.client_fixture import A, SyntheticOwner, WINDOWS, options
from desktop.history_read import Archive, Unavailable
from desktop.history_share import Store, manage
from desktop.history_stdio import handle, tools


class ClientContract(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.owner = SyntheticOwner(Path(tmp.name).resolve() / "fixture")
        self.store = Store(self.owner.path, Archive(self.owner.monitor.path))

    def call(self, name, args, error=None):
        result = handle(self.store, "tools/call", dict(name=name, arguments=args))
        text = result["content"][0]["text"]
        self.assertEqual(result["isError"], bool(error), name)
        if error:
            self.assertEqual(text, error)
            return
        return json.loads(text)

    def test_client_cases(self):
        self.assertEqual({t["name"] for t in tools()}, TOOLS)
        for name in WINDOWS:
            self.owner.grant(name)
        exercise(self.call, self.owner)

    def test_expired_detail_is_not_reconstructed(self):
        self.owner.grant("expired")
        alias = self.store.list()[0]["alias"]
        for mode in ("get_incidents", "get_session_summary", "get_monitoring_history"):
            view = self.call(mode, {"alias": alias})
            self.assertEqual(view["resolution"], "minute")
            self.assertEqual(view["roles"]["gateway"]["valid"], 60)
            self.assertFalse(view["pairing"])
            self.assertIsNone(view["pair"])
            if mode == "get_incidents":
                self.assertFalse(view["detail"])

    def test_shared_mixed_and_absent_blocks_withhold_whole_window_pair(self):
        from demo.offline.archive import add, key
        from demo.offline.client_fixture import minute
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            sid = add(db, 23, A, 180, lambda role, t: minute(role, t % 60))
            db.execute("DELETE FROM q_raw WHERE id=? AND slot>=60", (sid,))
            db.execute("DELETE FROM q_minute WHERE id=? AND slot=120", (sid,))
        self.owner.grant("A", key=key(23), end=A+180)
        alias = self.store.list()[0]["alias"]
        for end in (120, 180):
            args = dict(alias=alias, end=end)
            for tool in ("get_session_summary", "get_incidents", "get_monitoring_history"):
                view = self.call(tool, args)
                self.assertEqual(view["sources"], dict(raw=1, minute=1, missing=int(end == 180), excluded=0))
                self.assertEqual(view["resolution"], "mixed")
                self.assertFalse(view["pairing"])
                self.assertIsNone(view["pair"])
                self.assertEqual(view["roles"]["gateway"]["missing"], end-120)
                if tool == "get_incidents":
                    self.assertEqual(len(view["detail"]), 24)
                    self.assertTrue(all(row["slot"] < 60 for row in view["detail"]))

    def test_hosted_case_contract_without_a_desktop(self):
        from demo.offline.archive import add, key
        from demo.offline.client_fixture import minute
        from scripts.history_case import read_windows, after_revoke, after_regrant
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            add(db, 24, A-1080, 1020, lambda *_: 10)
            add(db, 25, A, 60, minute)
        self.owner.grant("long", key=key(24), start=A-1080, end=A-60, compare=True)
        self.owner.grant("A", key=key(25), compare=True)
        old, bookmark = read_windows(self.call, A)
        self.owner.revoke()
        after_revoke(self.call, old, bookmark)
        self.owner.grant("A", key=key(25), compare=True)
        after_regrant(self.call, A, old, bookmark)

    def test_ticket_and_grant_clock(self):
        clock = A + 10 * 86400
        archive = Archive(self.owner.monitor.path, now=lambda: clock)
        store = Store(self.owner.path, archive)
        with patch("desktop.history_share.Archive", return_value=archive):
            def preview(minutes=5):
                return manage(self.owner, "historyPreview", options("A", minutes=minutes))

            def enable(draft):
                return manage(self.owner, "historyEnable", {"ticket": draft["ticket"]})

            cancelled = preview()
            self.assertFalse(store.list())
            manage(self.owner, "historyCancel", {"ticket": cancelled["ticket"]})
            with self.assertRaises(Unavailable):
                enable(cancelled)
            expired = preview()
            clock += 90
            with self.assertRaises(Unavailable):
                enable(expired)
            self.assertFalse(store.list())
            for invalid in (True, 0, -1, 1441, 2880, 1440.0, "1440"):
                with self.assertRaises(Unavailable):
                    preview(invalid)
            for duration in (5, 15, 60, 360, 720, 1440):
                draft = preview(duration)
                end = clock + duration * 60
                self.assertEqual(draft["preview"]["expires"], end)
                clock += 89
                alias = enable(draft)["alias"]
                with self.assertRaises(Unavailable):
                    enable(draft)
                self.assertEqual(len(store.list()), 1)
                discard = preview()
                manage(self.owner, "historyCancel", {"ticket": discard["ticket"]})
                self.assertEqual(store.list()[0]["alias"], alias)
                with self.assertRaises(Unavailable):
                    enable(discard)
                clock = end - 1
                self.assertEqual(store.read("get_session_summary", {"alias": alias})["start"], A)
                clock = end
                self.assertFalse(store.list())
                with self.assertRaises(Unavailable):
                    store.read("get_session_summary", {"alias": alias})

    def test_day_access_keeps_only_the_selected_multi_hour_record(self):
        from demo.offline.archive import add, key

        start = A + 0.375
        length = 3 * 3600 + 49 * 60 + 11
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            add(db, 22, start, length, lambda *_: 5)
        clock = A + 10 * 86400
        archive = Archive(self.owner.monitor.path, now=lambda: clock)
        store = Store(self.owner.path, archive)
        with patch("desktop.history_share.Archive", return_value=archive):
            self.owner.grant("A", key=key(22), start=start, end=start+length, minutes=1440)
            grant, = store.list()
            self.assertEqual((grant["start"], grant["end"]), (start, start+length))
            clock += 3601
            args = {"alias": grant["alias"]}
            summary = store.read("get_session_summary", args)
            self.assertEqual(summary["scanned"], [0, length])
            self.assertEqual(summary["roles"]["gateway"]["valid"], length)
            tail = store.read("get_monitoring_history", dict(args, start=length-60))
            self.assertEqual(tail["scanned"], [length-60, length])
            with self.assertRaises(Unavailable):
                store.read("get_session_summary", dict(args, end=length+1))
            self.owner.revoke()
            with self.assertRaises(Unavailable):
                store.read("get_session_summary", args)

    def test_grant_never_exposes_other_roles_or_latency(self):
        self.owner.grant("A", roles=["gateway"], latency=False)
        args = {"alias": self.store.list()[0]["alias"]}
        view = self.call("get_incidents", args)
        self.assertIsNone(view["pair"])
        self.assertNotIn("median", view["roles"]["gateway"])
        self.assertEqual(set(view["roles"]), {"gateway"})
        self.assertTrue(all(d["role"] == "gateway" for d in view["detail"]))
        with self.assertRaises(Unavailable):
            self.store.read("get_monitoring_history", dict(args, roles=["ref1"]))

    def test_summary_limit_and_exact_right_edge(self):
        from demo.offline.archive import add, key
        start = A + 5 * 86400
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            # A sparse archive is sufficient to check the exact time boundary.
            sid = add(db, 22, start, 60, lambda *_: 5)
            db.execute("UPDATE sessions SET end=? WHERE id=?", (start + 86401, sid))
        self.owner.grant("A", key=key(22), start=start, end=start + 86401)
        alias = self.store.list()[0]["alias"]
        self.call("get_session_summary", {"alias": alias}, "narrow_window")
        row = self.call("get_session_summary", {"alias": alias, "end": 86400})
        self.assertEqual(row["scanned"], [0, 86400])
        self.assertEqual(row["roles"]["gateway"]["missing"], 86340)
        self.assertIsNone(row["pair"])
        self.assertFalse(row["pairing"])

    def test_baseline_uses_the_same_utc_hours_as_desktop(self):
        from base64 import urlsafe_b64encode
        from desktop.history_compare import desktop_analysis
        from demo.offline.client_contract import discover
        names = ["focus", "day3", "day2", "day1"]
        for name in names:
            self.owner.grant(name)
        ids = discover(self.call, names)
        data = options("focus")
        raw = b"".join(bytes.fromhex(options(n)["key"]) for n in names[1:])
        for days in (7, 30):
            window = dict(days=days, hour=10, control=9)
            row = self.call("get_baseline", dict(alias=ids["focus"], **window,
                            references=[ids[n] for n in names[1:]]))
            desktop = desktop_analysis(self.owner.monitor.path, key=data["key"], start=data["start"],
                                       end=data["end"], keys=urlsafe_b64encode(raw).decode(),
                                       mode="days", zone="UTC", **window)
            for k in ("validDays", "higher", "referenceDays", "medianDelta", "typical", "samples"):
                self.assertEqual(row[k], desktop[k])
        self.owner.grant("day1", latency=False)
        ids = discover(self.call, names)
        self.call("get_baseline", dict(alias=ids["focus"], references=[ids["day1"]]),
                  "authorization_unavailable")
        view = self.call("compare_sessions", dict(alias=ids["focus"], reference=ids["day1"]))
        self.assertIsNone(view["medianDelta"])
        self.assertNotIn("median", view["referenceWindow"]["roles"]["ref1"])

    def test_unrelated_sample_before_and_after(self):
        from demo.offline.archive import add
        from desktop.history_compare import daily
        path = self.owner.monitor.path

        def append(number):
            with closing(sqlite3.connect(path)) as db, db:
                sid = add(db, number, A + number * 3600, 120, lambda *_: 12)
            archive = Archive(path)
            selected = archive.select(sid)
            view = archive.summary(selected)
            self.assertIsNone(daily(archive, selected, [archive.select(sid, alias="s2")])["typical"])
            return view["roles"], view["sources"], view["pair"]

        before = append(100)
        self.owner.grant("A")
        content = path.read_bytes()
        self.call("get_session_summary", {"alias": self.store.list()[0]["alias"]})
        self.owner.revoke()
        self.assertEqual(content, path.read_bytes())
        self.assertEqual(append(101), before)
