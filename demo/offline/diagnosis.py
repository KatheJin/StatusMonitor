"""Generate disposable local rule answers for the browser fixture. No profile discovery."""
from contextlib import closing
import json
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory

from demo.offline.archive import add, create, key
from demo.offline.client_fixture import A, minute
from desktop.diagnosis import analyze


def examples():
    with TemporaryDirectory() as tmp:
        path = Path(tmp) / "series.db"
        create(path)
        with closing(sqlite3.connect(path)) as db, db:
            add(db, 1, A, 60, minute)
            add(db, 2, A, 60, lambda r,t: None if r=="gateway" and t==16 else minute(r,t))
            add(db, 3, A, 60, minute, raw=False)
        for no in range(1,4):
            data = dict(key=key(no), start=A, end=A+60)
            yield dict(id=key(no), start=A, end=A+60, replies={
                question: analyze(path, dict(data, question=question))
                for question in ("when","count","coverage")})


if __name__ == "__main__":
    print(json.dumps(list(examples()), allow_nan=False))
