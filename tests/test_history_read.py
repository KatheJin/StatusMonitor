"""Disposable quality archives only. No monitor or agent in the read path."""
from contextlib import closing
from datetime import datetime, timezone, timedelta
from pathlib import Path
import json
import sqlite3
import tempfile
import unittest
import zlib

from demo.offline.archive import add, create, key, EPOCH, normal
from desktop.history_read import Archive, Budget, Unavailable, comparable, review


class History(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).absolute() / "series.db"
        create(self.path)
        self.clock = EPOCH+86400
        self.db = Archive(self.path, now=lambda: self.clock)

    def seed(self, **opts):
        with closing(sqlite3.connect(self.path)) as db, db:
            return add(db, **opts)

    def test_request_rejects_changes_during_reuse(self):
        sid = self.seed()
        before = self.path.read_bytes()
        view = self.db.window_result(sid)
        self.assertEqual(view, self.db.summary(self.db.select(sid)))
        self.assertEqual(self.path.read_bytes(), before)
        for revoke in (True, False):
            calls = []
            def current():
                calls.append(1)
                if len(calls) == 3:
                    if revoke:
                        return False
                    with closing(sqlite3.connect(self.path, timeout=.05)) as db, db:
                        db.execute("UPDATE sessions SET spent=spent+1")
                return True
            with self.assertRaises(Unavailable):
                self.db.window_result(sid, current=current)
            self.assertGreaterEqual(len(calls), 3)

    def test_no_creation_or_write(self):
        missing = self.path.with_name("missing.db")
        with self.assertRaises(Unavailable):
            Archive(missing).select(key(1))
        self.assertFalse(missing.exists())
        sid = self.seed()
        before = self.path.read_bytes()
        with self.db.connect(Budget()) as (db, _):
            self.assertEqual(db.execute("PRAGMA query_only").fetchone(), (1,))
            with self.assertRaises(sqlite3.OperationalError):
                db.execute("DELETE FROM sessions")
        selected = self.db.select(sid)
        for kind in ("summary", "events", "history"):
            self.db.read(selected, kind)
        self.assertEqual(before, self.path.read_bytes())

    def test_whole_and_middle(self):
        sid = self.seed(duration=1920)
        self.seed(number=2, duration=1920, pattern=lambda *_: "timeout")
        view = self.db.summary(self.db.select(sid))
        self.assertEqual(view["roles"]["gateway"]["valid"], 1920)
        self.assertEqual(view["roles"]["ref2"]["counts"]["timeout"], 4)
        self.assertEqual(view["pair"]["gatewayReplies"], 4)
        self.assertEqual(view["pair"]["span_s"], 6)
        self.assertEqual(view["pair"]["nominal_s"], 8)
        self.assertFalse(comparable(self.db.select(sid), self.db.select(self.seed(number=3, path_group="other"))))
        chosen = self.db.select(sid, start=62, end=66, roles=("ref1",))
        view = self.db.read(chosen, "events")
        self.assertEqual(set(view["roles"]), {"ref1"})
        self.assertEqual(view["roles"]["ref1"]["expected"], 2)
        self.assertEqual([e["slot"] for e in view["detail"]], [0, 2])
        self.assertIsNone(view["pair"])
        for text in ("PRIVATE_LABEL", sid, "fixture-a", "cohort"):
            self.assertNotIn(text, json.dumps(view))
        for kwargs in (dict(start=-1), dict(end=5), dict(start=False),
                       dict(roles=("ref2",)), dict(limit=33)):
            with self.subTest(kwargs=kwargs), self.assertRaises(Unavailable):
                self.db.read(chosen, "history", **kwargs)

    def test_desktop_review(self):
        sid = self.seed()
        out = review(self.path, sid, EPOCH+60, EPOCH+68)
        self.assertEqual(out["pair"]["rounds"], 4)
        with self.assertRaises(Unavailable):
            review(self.path, sid, EPOCH-1, EPOCH+68)

    def test_time_and_offsets(self):
        access = self.db.select(self.seed(origin=EPOCH+.25, drift=.5))
        start = datetime.fromtimestamp(EPOCH+60.25, timezone.utc)
        zone = timezone(timedelta(hours=-8))
        self.assertNotEqual(start.date(), start.astimezone(zone).date())
        part = self.db.window(access, start.astimezone(zone).timestamp(), EPOCH+62.25, kind="events")
        self.assertEqual(part["start"], EPOCH+60.25)
        self.assertEqual([r["observed_ms"] for r in part["detail"]], [500, 500])
        self.assertEqual(part["roles"]["ref1"]["expected"], 1)
        adjacent = self.db.window(access, EPOCH+62.25, EPOCH+63.25, kind="summary")
        self.assertEqual(adjacent["roles"]["ref1"]["counts"]["timeout"], 1)

    def test_outside_observed_timestamp_is_withheld(self):
        item = self.db.select(self.seed(drift=1.2), start=60, end=61)
        out = self.db.read(item, "events")
        self.assertIsNone(out["detail"][0]["observed_ms"])
        self.assertEqual(out["roles"]["ref1"]["valid"], 1)

    def test_tiers(self):
        full = self.seed(raw=False, duration=125)
        old = self.seed(number=2, raw=False, legacy=True)
        item = self.db.summary(self.db.select(full))
        self.assertEqual(item["roles"]["gateway"]["expected"], 125)
        self.assertEqual(item["pair"]["rounds"], 4)
        partial = self.db.summary(self.db.select(full, start=61, end=69))
        self.assertEqual(partial["sources"]["excluded"], 1)
        self.assertEqual(partial["roles"]["gateway"]["missing"], 8)
        self.assertIsNone(partial["roles"]["gateway"]["noReply"])
        self.assertIsNone(self.db.summary(self.db.select(old))["pair"])
        locked = self.db.select(old, finest=60, fields=("counts",))
        self.assertNotIn("p95", self.db.summary(locked)["roles"]["gateway"])
        with self.assertRaises(Unavailable):
            self.db.summary(locked, start=1)
        with self.assertRaises(Unavailable):
            self.db.read(locked, "events")

    def test_misaligned_and_gap(self):
        def pattern(role, slot):
            if role == "gateway":
                return None if slot == 1 else "unknown" if slot == 2 else 9
            return "timeout" if (role == "ref1") == (slot%4 == 0) else 5
        access = self.db.select(self.seed(pattern=pattern, duration=60))
        view = self.db.summary(access)
        g = view["roles"]["gateway"]
        self.assertEqual((g["missing"], g["unavailable"], g["valid"]), (1, 1, 58))
        self.assertIsNone(view["pair"])
        self.assertTrue(self.db.read(access, "events", limit=1)["truncated"])

    def test_no_cross_window_flags_or_peaks(self):
        def pattern(role, t):
            if t == 0 or t == 119:
                return 999
            return normal(role, t)
        item = self.db.select(self.seed(pattern=pattern), start=1, end=119)
        view = self.db.summary(item)
        self.assertEqual(view["roles"]["gateway"]["maximum"], 12)
        self.assertEqual(view["roles"]["ref1"]["p95"], 12)

    def test_busy_timeout_and_cancel(self):
        access = self.db.select(self.seed())
        with closing(sqlite3.connect(self.path)) as db:
            db.execute("BEGIN EXCLUSIVE")
            with self.assertRaisesRegex(Unavailable, "busy"):
                self.db.summary(access)
            db.rollback()
        for budget in (Budget(deadline=0), Budget(cancelled=lambda: True)):
            with self.assertRaisesRegex(Unavailable, "timeout|cancelled"):
                self.db.summary(access, budget=budget)
        journal = self.path.with_name("series.db-journal")
        journal.write_bytes(b"fixture")
        with self.assertRaisesRegex(Unavailable, "busy"):
            self.db.summary(access)

    def test_committed_change_between_chunks_discards_everything(self):
        sid = self.seed(duration=1200)
        checks = []

        def current():
            checks.append(True)
            if len(checks) == 4:
                with closing(sqlite3.connect(self.path, timeout=.1)) as db, db:
                    db.execute("UPDATE q_profile SET latest=latest+1")
            return True

        access = self.db.select(sid, current=current)
        with self.assertRaisesRegex(Unavailable,"authorization"):
            self.db.summary(access)
        self.assertGreaterEqual(len(checks),4)
        with closing(sqlite3.connect(self.path)) as db:
            self.assertEqual(db.execute("SELECT latest FROM q_profile").fetchone()[0], EPOCH+1201)

    def test_no_fractional_edge_disclosure(self):
        chosen = self.db.select(self.seed())
        view = self.db.window(chosen, EPOCH+59.8, EPOCH+62.4, kind="events")
        self.assertEqual((view["start"],view["end"]),(EPOCH+60,EPOCH+62))
        self.assertEqual(len(view["detail"]),2)

    def test_minute_grant_ignores_raw(self):
        sid = self.seed(legacy=True)
        chosen = self.db.select(sid, finest=60, fields=("counts",))
        output = self.db.summary(chosen)
        self.assertEqual(output["resolution"], "minute")
        self.assertFalse(output["pairing"])
        self.assertNotIn("maximum", output["roles"]["gateway"])

    def test_closed_only(self):
        with self.assertRaises(Unavailable):
            self.db.select(self.seed(closed=False))

    def test_expire_revoke_snapshot(self):
        sid = self.seed()
        old = self.db.select(sid)
        self.clock += 60
        with self.assertRaises(Unavailable):
            self.db.summary(old)
        checks = []
        access = self.db.select(sid, current=lambda: not checks.append(1) and len(checks)<4)
        with self.assertRaisesRegex(Unavailable, "authorization"):
            self.db.summary(access)
        access = self.db.select(sid)
        first = self.db.summary(access)
        second = self.db.summary(self.db.select(sid, generation=2))
        self.assertNotEqual(first["reference"], second["reference"])
        self.seed(number=2)
        with self.assertRaises(Unavailable):
            self.db.summary(access)

    def test_schema_and_decompression_caps(self):
        sid = self.seed()
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("UPDATE q_raw SET data=?", (zlib.compress(b"a"*2**21),))
        with self.assertRaisesRegex(Unavailable, "too_large"):
            self.db.summary(self.db.select(sid))
        with closing(sqlite3.connect(self.path)) as db, db:
            db.execute("PRAGMA user_version=9")
        with self.assertRaises(Unavailable):
            self.db.select(sid)
