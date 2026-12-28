"""Synthetic Windows client exercise. Only create inside a NEW disposable directory."""
from contextlib import closing, contextmanager
from datetime import datetime, timezone
import sqlite3
from types import SimpleNamespace

from demo.offline.archive import DAY, add, create, key
from desktop.history_share import manage

A = int(datetime(2026, 1, 15, 7, 49, 40, tzinfo=timezone.utc).timestamp())
DAY0 = A - A % DAY
B = DAY0 + DAY + 15 * 3600 - 30  # 23:59:30 JST
ROLES = ["gateway", "ref1", "ref2"]
# Session id, shared Unix start, visible length. Adjacent slots are out of scope.
WINDOWS = {
    "A": (1, A, 60), "gap": (2, A + 180, 60), "long": (3, B, 1020),
    "expired": (4, A + 360, 60), "focus": (5, DAY0 + 11 * 3600, 120),
    "different": (6, A + 540, 60), "later": (7, B + 1200, 60),
    "night": (8, DAY0 + 15 * 3600, 60),
    **{f"day{i}": (10 + i, DAY0 - i * DAY + 9 * 3600, 7200) for i in (3, 2, 1)},
}


def minute(role, slot):
    if role == "gateway":
        return "timeout" if slot in (45, 55) else 3
    if slot in range(6, 26, 2):
        return "timeout"
    if slot == 26:
        return "unreachable"
    return 12 if role == "ref1" else 24


def dense(role, slot):
    if slot < 60:
        return "timeout"
    if slot < 120:
        return None
    if slot < 180:
        return "offline"
    if slot == 185:
        return None
    return 10


def seed(db, write=add):
    # Keep out-of-selection spikes on both sides of the non-aligned minute.
    for i, ms in ((3, 30), (2, 40), (1, 50)):
        write(db, 10 + i, WINDOWS[f"day{i}"][1], 7200,
              lambda r, s, target=ms: 10 if s < 3600 else target, raw=False)
    write(db, 1, A - 4, 68, lambda r, s: minute(r, s - 4) if 4 <= s < 64 else 999)
    write(db, 2, A + 180, 60, lambda r, s: None if (r, s) == ("gateway", 16) else minute(r, s))
    write(db, 4, A + 360, 60, minute, raw=False)
    write(db, 6, A + 540, 60, lambda *_: 11, path_group="other")
    write(db, 9, A + 720, 60, lambda *_: 999)  # never granted
    write(db, 5, WINDOWS["focus"][1], 120, lambda *_: 60)
    write(db, 8, WINDOWS["night"][1], 60, lambda *_: 25)
    write(db, 3, B, 1020, dense)
    write(db, 7, B + 1200, 60, lambda *_: 17)


def seed_with_writer(path):
    """Use the desktop writer in the optional, dependency-equipped stdio lab."""
    from hashlib import sha256
    from desktop import monitor
    from scripts.quality_preview import seed as record

    def write(db, number, origin, duration, pattern, *, path_group="one", raw=True):
        sid = record(db, path, origin, duration, pattern, number)
        with db:
            if not raw:
                db.execute("DELETE FROM q_raw WHERE id=?", (sid,))
            if path_group != "one":
                cohort = sha256(path_group.encode()).hexdigest()
                db.execute("UPDATE q_profile SET cohort=? WHERE id=?", (cohort, sid))

    monitor.setup(path)
    with closing(monitor.connect(path)) as db:
        seed(db, write)


def options(name, **changes):
    number, start, length = WINDOWS[name]
    return dict(key=key(number), start=start, end=start + length, roles=ROLES, minutes=15,
                grain=1, latency=True, compare=name in ("focus", "later", "different", "night")
                or name.startswith("day")) | changes


class SyntheticOwner:
    """Exercise real preview, enable and revoke without profile discovery."""

    def __init__(self, home, *, desktop_writer=False):
        home.mkdir()
        self.path = home / "History" / "network.db"
        self.monitor = SimpleNamespace(path=home / "Monitoring" / "series.db")
        for path in (self.path, self.monitor.path):
            path.parent.mkdir()
        if desktop_writer:
            seed_with_writer(self.monitor.path)
        else:
            create(self.monitor.path)
            with closing(sqlite3.connect(self.monitor.path)) as db, db:
                seed(db)
        with self.db() as db:
            db.executescript("""
                PRAGMA application_id=0x534D4E44;
                PRAGMA user_version=1;
                CREATE TABLE desktop_preferences(name TEXT PRIMARY KEY, value TEXT);
                CREATE TABLE desktop_shares(id TEXT PRIMARY KEY);
            """)

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path)) as db, db:
            yield db

    read_db = db

    def grant(self, name, **changes):
        draft = manage(self, "historyPreview", options(name, **changes))
        manage(self, "historyEnable", {"ticket": draft["ticket"]})

    def revoke(self):
        manage(self, "historyRevoke", {})
