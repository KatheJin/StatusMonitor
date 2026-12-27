"""Independent calendar expectations, including deliberately missing control hours."""
from contextlib import closing
from pathlib import Path
import sqlite3
import tempfile
import unittest

from demo.offline.archive import EPOCH, DAY, add, create, key
from desktop.history_compare import daily
from desktop.history_read import Archive, Unavailable


class Comparisons(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.path = Path(temp.name).absolute()/"series.db"
        create(self.path)
        self.archive = Archive(self.path)

    def generate(self, raised=(), missing=(), changed=(), n=7):
        with closing(sqlite3.connect(self.path)) as db, db:
            for i in range(n+1):
                start = EPOCH+i*DAY+19*3600
                skip = i in missing
                add(db, i+1, start if skip else start-60, 60 if skip else 120,
                    lambda r, t: 100 if (i in raised and t>=60) or i==n else 10,
                    raw=False, path_group="changed" if i in changed else "a")
        windows = [self.archive.select(key(i+1), alias=f"s{i+1}") for i in range(n+1)]
        return windows[-1], windows[:-1]

    def test_week(self):
        for peaks, count in (((),0), ((2,),1), ((0,2,6),3)):
            with self.subTest(peaks=peaks):
                focus, refs = self.generate(peaks, missing=(1,))
                result = daily(self.archive, focus, refs)
                self.assertEqual(result["validDays"], 6)
                self.assertEqual(result["higher"], count)
                self.assertEqual(result["typical"], 10)
                self.assertEqual(result["rows"][0][0], "2025-01-01")
                self.assertIsNone(result["rows"][1][2])
                self.assertIsNone(result["rows"][1][3])
                self.assertEqual(result["rows"][0][1]["planned"], 30)
                self.assertEqual(result["rows"][0][1]["valid"], 30)
                with closing(sqlite3.connect(self.path)) as db, db:
                    for statement in ("DELETE FROM q_raw","DELETE FROM q_minute",
                                      "DELETE FROM q_profile","DELETE FROM sessions"):
                        db.execute(statement)

    def test_no_future_or_unselected_dates(self):
        focus, refs = self.generate()
        output = daily(self.archive, focus, [refs[0], refs[2], focus])
        self.assertEqual(output["samples"], 60)
        self.assertIsNone(output["typical"])
        self.assertEqual(output["validDays"], 2)
        self.assertIsNone(output["rows"][-1][1])

    def test_permission_and_path(self):
        focus, refs = self.generate(changed=(4,))
        with self.assertRaisesRegex(Unavailable, "incomparable"):
            daily(self.archive, focus, refs)
        for grant in (dict(fields=("counts",)), dict(roles=("ref2",)), dict(current=lambda:False)):
            with self.subTest(grant=grant), self.assertRaises(Unavailable):
                daily(self.archive, focus, [self.archive.select(key(1), **grant)])
