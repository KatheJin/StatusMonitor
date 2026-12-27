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
                add(db, i+1, start if skip else start-1800, 1800 if skip else 3600,
                    lambda r, t: 100 if (i in raised and t>=1800) or i==n else 10,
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
                self.assertEqual(result["rows"][0][1]["planned"], 900)
                self.assertEqual(result["rows"][0][1]["valid"], 900)
                with closing(sqlite3.connect(self.path)) as db, db:
                    for statement in ("DELETE FROM q_raw","DELETE FROM q_minute",
                                      "DELETE FROM q_profile","DELETE FROM sessions"):
                        db.execute(statement)

    def test_no_future_or_unselected_dates(self):
        focus, refs = self.generate()
        output = daily(self.archive, focus, [refs[0], refs[2], focus])
        self.assertEqual(output["samples"], 1800)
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

    def test_month(self):
        focus, refs = self.generate((2, 12, 22), (4, 9), n=30)
        result = daily(self.archive, focus, refs, days=30)
        self.assertEqual((len(result["rows"]), result["validDays"], result["higher"]), (30, 28, 3))
        self.assertEqual((result["referenceDays"], result["samples"]), (30, 27000))
        self.assertEqual(result["medianDelta"], 0)
        self.assertEqual(result["rows"][2][1]["sources"], ["s3"])

    def test_weighted_distribution(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            add(db, 1, EPOCH+19*3600, 120, lambda *_:10, raw=False)
            add(db, 2, EPOCH+19*3600+180, 60, lambda *_:200, raw=False)
            add(db, 3, EPOCH+DAY, 60)
        refs = [self.archive.select(key(i),alias=f"s{i}") for i in (1,2)]
        focus = self.archive.select(key(3),alias="s3")
        row = daily(self.archive, focus, refs)["rows"][-1][1]
        self.assertEqual((row["median"], row["p95"], row["active"]), (10,200,180))
        self.assertEqual(row["jitter"], 0)
        with self.assertRaisesRegex(Unavailable, "overlapping"):
            daily(self.archive, focus, [refs[0],self.archive.select(key(1),alias="s9")])

    def test_contrast_and_descriptive_only(self):
        from desktop.history_compare import contrast
        focus, refs = self.generate(changed=(5,))
        self.assertEqual(contrast(self.archive, focus, refs[0])["medianDelta"],90)
        for a,b in ((refs[0],focus),(focus,refs[5])):
            with self.assertRaisesRegex(Unavailable,"incomparable"):
                contrast(self.archive,a,b)
            self.assertIsNone(contrast(self.archive,a,b,descriptive=True)["medianDelta"])

    def test_event_context(self):
        from desktop.history_compare import around
        with closing(sqlite3.connect(self.path)) as db, db:
            add(db, 1, duration=180, pattern=lambda _,s: 200 if s==62 else 10)
            add(db, 2, duration=180, pattern=lambda r,s:
                200 if s==dict(gateway=62,ref1=64,ref2=66)[r] else 10)
            add(db, 3, duration=180, raw=False)
        for i, expected in ((1,1),(2,0),(3,None)):
            with self.subTest(i=i):
                current = self.archive.select(key(i))
                result = around(self.archive,current,60,120)
                self.assertEqual(result["during"]["sameSlotHigh"],expected)
                self.assertEqual(result["before"]["roles"]["ref1"]["valid"],30)
                self.assertEqual(result["after"]["start"],EPOCH+120)
        clipped = around(self.archive,self.archive.select(key(1)),0,30)
        self.assertIsNone(clipped["before"])
        self.assertTrue(clipped["clipped"][0])

    def test_local_hour_boundaries(self):
        from datetime import datetime, date
        from desktop.history_compare import bounds
        a,b = bounds(date(2025,1,1),23,"local")
        self.assertEqual(datetime.fromtimestamp(a), datetime(2025,1,1,23))
        self.assertEqual(datetime.fromtimestamp(b), datetime(2025,1,2,0))
        self.assertEqual(bounds(date(2025,1,1),0,"UTC"), (EPOCH,EPOCH+3600))

    def test_short_is_reviewable_not_typical(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            for i in range(4):
                add(db, i+1, EPOCH+i*DAY+19*3600-60, raw=False)
        windows = [self.archive.select(key(i), alias=f"s{i}") for i in range(1,5)]
        result = daily(self.archive, windows[-1], windows[:-1])
        self.assertEqual(result["validDays"], 0)
        self.assertIsNone(result["typical"])
        row = result["rows"][-1][1]
        self.assertEqual((row["active"], row["valid"], row["planned"]), (60, 30, 30))
        self.assertEqual((row["validRatio"], row["timeRatio"], row["quality"]), (1, .0167, "short"))
        self.assertIsNotNone(row["median"])
        self.assertIsNone(result["rows"][0][1])

    def test_sparse_misaligned_legacy_and_midnight(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            add(db, 1, EPOCH+23*3600+7, 3600, lambda r,t: 12 if t%10==0 else None, raw=False)
            add(db, 2, EPOCH+DAY+23*3600, 7200, lambda r,t: 18, raw=False, legacy=True)
            add(db, 3, EPOCH+3*DAY+23*3600, 3600, lambda r,t: "timeout" if t>30 else 9)
            add(db, 4, EPOCH+5*DAY, 120)
        refs = [self.archive.select(key(i),alias=f"s{i}") for i in range(1,5)]
        result = daily(self.archive, refs[-1], refs[:-1], hour=23, control=0)
        rows = result["rows"]
        self.assertEqual(rows[-5][1]["quality"], "sparse")
        self.assertGreater(rows[-5][1]["missing"], 0)
        self.assertEqual(rows[-4][1]["quality"], "ok")
        self.assertEqual(rows[-3][2]["active"], 3600)
        self.assertEqual(rows[-2][1]["quality"], "few_replies")
        self.assertEqual((result["referenceDays"], result["validDays"]), (1,0))

    def test_explicit_matching_uses_metadata_only(self):
        from base64 import urlsafe_b64encode
        from desktop.history_compare import desktop_analysis
        with closing(sqlite3.connect(self.path)) as db, db:
            add(db, 1, EPOCH+19*3600)
            add(db, 2, EPOCH+19*3600+1)
            add(db, 3, EPOCH+18*3600, path_group="elsewhere")
            add(db, 4, EPOCH+12*3600)
            add(db, 5, EPOCH+DAY)
            db.execute("UPDATE q_minute SET data=x'00'")
        before = self.path.read_bytes()
        encoded = urlsafe_b64encode(b"".join(bytes.fromhex(key(i)) for i in range(1,5)))
        result = desktop_analysis(self.path, key=key(5), start=EPOCH+DAY, end=EPOCH+DAY+120,
                                  mode="match", keys=encoded.decode(), zone="UTC")
        self.assertEqual(result, {"reasons": ["match", "overlap", "path", "outside"]})
        self.assertEqual(self.path.read_bytes(), before)
