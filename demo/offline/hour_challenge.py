"""Independent whole-hour labels vs the covered portions of synthetic archives."""
from collections import Counter
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from statistics import median
import tempfile

from demo.offline.archive import DAY, EPOCH, add, create, key
from desktop.history_compare import daily
from desktop.history_read import Archive


PROFILES = {
    "early20": (0, 20), "late20": (40, 60), "middle20": (20, 40),
    "early40": (0, 40), "late40": (20, 60), "middle40": (10, 50),
}
COVERAGE = {
    "full": [(0, 60)], "first": [(0, 30)], "last": [(30, 60)],
    "middle_gap": [(0, 15), (45, 60)],
}


def evaluate():
    records = []
    for timeout in (0, 50, 90):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory).absolute()/"series.db"
            create(path)
            truth = {}
            with closing(sqlite3.connect(path)) as db, db:
                for i, (name, (a, b)) in enumerate(PROFILES.items(), 1):
                    # Determine the label from all 1,800 latent RTTs before masking.
                    values = [80 if a*30 <= k < b*30 else 10 for k in range(1800)]
                    truth[name] = median(values)-10 >= 20

                    def pattern(role, t):
                        if t < 3600 or role != "ref1":
                            return 10
                        slot = (t-3600)//2
                        return "timeout" if slot % 10 < timeout//10 else values[slot]

                    add(db, i, EPOCH+i*DAY+18*3600, 7200, pattern, raw=False)
                add(db, 7, EPOCH+7*DAY)
            archive = Archive(path)
            for crop, parts in COVERAGE.items():
                refs = []
                for i in range(1, 7):
                    for start, end in [(0, 3600), *((3600+a*60, 3600+b*60) for a,b in parts)]:
                        refs.append(archive.select(key(i), alias=f"s{len(refs)+1}", start=start,
                                                   end=end, finest=60))
                result = daily(archive, archive.select(key(7), alias="s99"), refs)
                for name, (_, target, control, delta) in zip(PROFILES, result["rows"][1:], strict=True):
                    assert control["median"] == 10 and target["validRatio"] == 1
                    predicted = None if delta is None else delta >= 20
                    outcome = ("abstain" if predicted is None else
                               ("t" if predicted == truth[name] else "f") + ("p" if predicted else "n"))
                    records.append(dict(profile=name, coverage=crop, timeout=timeout,
                                        truth=truth[name], active=target["active"], valid=target["valid"],
                                        replies=target["replies"], median=target["median"],
                                        delta=delta, outcome=outcome))
    def count(rows):
        c = Counter(r["outcome"] for r in rows)
        return dict(decided=c.total()-c["abstain"], abstain=c["abstain"],
                    fp=c["fp"], fn=c["fn"], tp=c["tp"], tn=c["tn"])
    return dict(total=count(records), by_coverage={k:count(r for r in records if r["coverage"] == k)
                                                  for k in COVERAGE},
                by_timeout={k:count(r for r in records if r["timeout"] == k) for k in (0, 50, 90)},
                records=records)


if __name__ == "__main__":
    print(json.dumps(evaluate()))
