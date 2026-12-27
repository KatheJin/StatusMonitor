"""Only disposable archives. Compare local calendar windows with actual UTC grant reads."""
from base64 import urlsafe_b64encode
from contextlib import closing, nullcontext
from datetime import datetime, timedelta, timezone
from pathlib import Path
import sqlite3
import tempfile
import unittest
from unittest.mock import patch

from demo.offline.archive import DAY, EPOCH, add, create, key
from demo.offline.trend_fixture import example
from desktop.history_compare import desktop_analysis, interval, quality
from desktop.history_read import Archive, Budget
from desktop.history_share import Store
from test_history_share import Owner


class Trends(unittest.TestCase):
    def test_full_hour_matrix(self):
        data = example()
        for kind in ("week", "month"):
            days = data[kind]["rows"][-7:]
            for (_, part, _, delta), replies in zip(days[:5], [1800, 900, 899, 180, 0], strict=True):
                self.assertEqual((part["valid"], part["replies"]), (1800, replies))
                self.assertEqual(part["quality"], "ok" if replies >= 900 else "few_replies")
                self.assertEqual(delta, 0 if replies >= 900 else None)
            empty, short = days[-2][1], days[-1][1]
            self.assertEqual((empty["valid"], empty["missing"], empty["unavailable"]), (0, 900, 900))
            self.assertEqual((short["quality"], short["valid"], short["replies"]), ("short", 30, 0))
        self.assertEqual((data["week"]["referenceDays"], data["week"]["validDays"]), (2, 2))
        self.assertIsNone(data["week"]["typical"])
        self.assertEqual(data["month"]["rows"][22][3], 70)
        self.assertIsNone(data["month"]["rows"][21][1])

    def test_covered_boundaries(self):
        self.assertEqual(quality(1800, 900, 720, 360), "ok")
        self.assertEqual(quality(1800, 900, 720, 359), "few_replies")
        self.assertEqual(quality(1799, 900, 900, 900), "short")
        self.assertEqual(quality(3600, 1800, 1439, 0), "sparse")
        self.assertEqual(quality(3600, 0, 0, 0), "sparse")
        with tempfile.TemporaryDirectory() as d:
            path = Path(d).absolute()/"series.db"
            create(path)
            with closing(sqlite3.connect(path)) as db, db:
                for i, n in enumerate((720, 719), 1):
                    def pattern(role, t):
                        if t//2 >= n:
                            return "limit" if t % 4 else None
                        return "timeout" if t % 4 else "unreachable"
                    add(db, i, EPOCH, 1800, pattern)
            a = Archive(path)
            for i, end, expected in ((1,1800,"few_replies"), (2,1800,"sparse"), (1,1799,"short")):
                s = a.select(key(i), end=end)
                part = interval(a, [s], (EPOCH, EPOCH+3600), "ref1", Budget())
                self.assertEqual(part["quality"], expected)
                self.assertEqual(part["replies"], 0)
                self.assertEqual(part["valid"]+part["missing"]+part["unavailable"], part["planned"])

    def test_japan_desktop_and_utc_store(self):
        jst = timezone(timedelta(hours=9))

        class Tokyo(datetime):
            @classmethod
            def combine(cls, date, time, tzinfo=None):
                return super().combine(date, time, tzinfo or jst)

            @classmethod
            def fromtimestamp(cls, timestamp, tz=None):
                return super().fromtimestamp(timestamp, tz or jst)

        local = datetime.fromtimestamp(EPOCH).astimezone().utcoffset() == timedelta(hours=9)
        with tempfile.TemporaryDirectory() as d:
            owner = Owner(Path(d).absolute())
            path = owner.monitor.path
            # Jan 3 10:00 and 15:00 UTC. Focus Jan 8 16:00 UTC = Jan 9 01:00 in Japan.
            starts = [EPOCH+2*DAY+h*3600 for h in (10, 15)] + [EPOCH+7*DAY+16*3600]
            with closing(sqlite3.connect(path)) as db, db:
                for i, t in enumerate(starts, 3):
                    add(db, i, t, 3600, lambda r, slot: i*10, raw=False)
            aliases = [owner.grant(key=key(i), start=t, end=t+3600, compare=True, grain=60)
                       for i, t in enumerate(starts, 3)]
            store = Store(owner.path, Archive(path))
            encoded = urlsafe_b64encode(bytes.fromhex(key(3)+key(4))).decode()
            for i, (h, utc, date) in enumerate([(19,10,"2025-01-03"),(0,15,"2025-01-04")]):
                with nullcontext() if local else patch("desktop.history_compare.datetime", Tokyo):
                    ui = desktop_analysis(path, key=key(5), start=starts[-1], end=starts[-1]+3600,
                                          mode="days", keys=encoded, hour=h, zone="local")
                remote = store.read("get_baseline", dict(alias=aliases[-1], references=aliases[:-1], hour=utc))
                self.assertEqual([ui["rows"][k][0] for k in (0,-1)], ["2025-01-02","2025-01-08"])
                self.assertEqual([remote["rows"][k][0] for k in (0,-1)], ["2025-01-01","2025-01-07"])
                a, = [r for r in ui["rows"] if r[1]]
                b, = [r for r in remote["rows"] if r[1]]
                self.assertEqual((a[0], b[0]), (date, "2025-01-03"))
                for row in (a, b):
                    self.assertEqual(row[1]["start"], starts[i])
                    self.assertEqual((row[1]["valid"], row[1]["median"]), (1800, 30+10*i))
