"""Temporary preferences and monitoring archives. No user environment lookup."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import tempfile
import unittest

from demo.offline.archive import add, create, EPOCH, key
from desktop.history_read import Archive, Unavailable
from desktop.history_share import Store, manage


class Owner:
    def __init__(self, directory):
        self.path = directory/"network.db"
        self.monitor = type("PathOnly", (), {"path": directory/"series.db"})
        create(self.monitor.path)
        with closing(sqlite3.connect(self.monitor.path)) as db, db:
            add(db, duration=1200)
            add(db, number=2, origin=EPOCH+1500)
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

    def grant(self, **changes):
        opts = dict(key=key(1), start=EPOCH, end=EPOCH+1200, grain=1,
                    latency=True, roles=["gateway","ref1","ref2"], minutes=5, compare=False)
        ticket = manage(self, "historyPreview", opts | changes)
        return manage(self, "historyEnable", {"ticket": ticket["ticket"]})["alias"]


class Sharing(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.owner = Owner(Path(directory.name).absolute())
        self.store = Store(self.owner.path, Archive(self.owner.monitor.path))

    def test_preview_grant_read_revoke(self):
        self.assertEqual(self.store.list(), [])
        with self.assertRaises(Unavailable):
            manage(self.owner, "historyEnable", {"ticket":"invented"})
        alias = self.owner.grant(start=EPOCH+59, end=EPOCH+69)
        self.assertEqual([x["alias"] for x in self.store.list()], [alias])
        result = self.store.read("get_session_summary", {"alias":alias})
        self.assertEqual(result["roles"]["gateway"]["valid"], 10)
        manage(self.owner, "historyRevoke", {})
        with self.assertRaises(Unavailable):
            self.store.read("get_session_summary", {"alias":alias})
        self.assertEqual(self.store.list(), [])
