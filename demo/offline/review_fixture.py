"""Synthetic desktop responses with real calculated values for the offline page test."""
from base64 import urlsafe_b64encode
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from demo.offline.archive import EPOCH, DAY, add, create, key
from desktop.history_compare import desktop_analysis
from desktop.history_read import Archive, review
from desktop.history_share import preview


def example():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp).absolute()/"series.db"
        create(path)
        sessions = []
        with closing(sqlite3.connect(path)) as db, db:
            for n in range(31):
                half = 60 if n in (26, 30) else 2700
                start = EPOCH+n*DAY+19*3600-half
                if n == 30:
                    add(db, n+1, start)
                else:
                    def pattern(role, t):
                        if t < half and n == 26:
                            return None
                        return 19+n%6+(45 if t >= half and n in (24,27,29) else 0)
                    add(db, n+1, start, 2*half, pattern, raw=False)
                sessions.append(dict(id=key(n+1), start=start, end=start+2*half,
                                     target="Demo", scope="quality"))
        args = dict(key=key(31), start=start, end=start+120)

        def analyze(mode, ids=(), **opts):
            encoded = urlsafe_b64encode(b"".join(bytes.fromhex(key(i)) for i in ids)).decode()
            return desktop_analysis(path, **args, keys=encoded, mode=mode, zone="UTC", **opts)

        _, grant = preview(Archive(path), dict(**args, roles=["gateway","ref1","ref2"],
                                              latency=False, compare=False, grain=60, minutes=5))
        return dict(sessions=sessions, review=review(path, **args), preview=grant,
                    matches={str(d): analyze("match",range(31-d,31),days=d) for d in (7,30)},
                    week=analyze("days",range(24,31)), month=analyze("days",range(1,31),days=30),
                    compare=analyze("compare",[1]), context=analyze("context",offset=60,duration=2))


if __name__ == "__main__":
    print(json.dumps(example(), allow_nan=False))
