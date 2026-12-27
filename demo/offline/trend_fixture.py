"""Closed synthetic sessions for the trend component and isolated Windows acceptance."""
from base64 import urlsafe_b64encode
from contextlib import closing
import json
from pathlib import Path
import sqlite3
import tempfile

from demo.offline.archive import EPOCH, DAY, add, create, key
from desktop.history_compare import desktop_analysis
from desktop.history_read import review


def seed(db, midnight=EPOCH+30*DAY):
    sessions = []
    for n in range(31):
        start = midnight + (n-30)*DAY + 18*3600
        seconds = 7200
        if n == 30:
            seconds = 120
            add(db, n+1, start, seconds)
        else:
            replies = {23:1800, 24:900, 25:899, 26:180, 27:0, 28:0, 29:0}.get(n, 1800)
            if n == 29:
                seconds = 3660
            elif n == 22:
                seconds = 5400
            elif n == 21:
                seconds = 3600

            def pattern(role, t):
                if t < 3600 or role != "ref1":
                    return 10
                if n == 28:
                    return None if t % 4 else "limit"
                if n == 22 and t < 4800:
                    return 80
                if (t-3600)//2 < replies:
                    return 10
                return "timeout" if t % 4 else "unreachable"

            add(db, n+1, start, seconds, pattern, raw=False)
        sessions.append(dict(id=key(n+1), start=start, end=start+seconds, target="Demo", scope="quality"))
    return sessions


def example():
    with tempfile.TemporaryDirectory() as temp:
        path = Path(temp).absolute()/"series.db"
        create(path)
        with closing(sqlite3.connect(path)) as db, db:
            sessions = seed(db)
        focus = sessions[-1]
        args = dict(key=focus["id"], start=focus["start"], end=focus["end"])

        def analyze(mode, days):
            ids = sessions[-days-1:-1]
            encoded = urlsafe_b64encode(b"".join(bytes.fromhex(s["id"]) for s in ids)).decode()
            return desktop_analysis(path, **args, keys=encoded, mode=mode, zone="UTC", days=days)

        return dict(sessions=sessions, review=review(path, **args),
                    matches={str(d): analyze("match", d) for d in (7,30)},
                    week=analyze("days", 7), month=analyze("days", 30))


if __name__ == "__main__":
    print(json.dumps(example(), allow_nan=False))
