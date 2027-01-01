"""Temporary preferences and monitoring archives. No user environment lookup."""
from contextlib import closing, contextmanager
from pathlib import Path
import sqlite3
import io
import json
import subprocess
import sys
import threading
import tempfile
import unittest

from demo.offline.archive import add, create, EPOCH, key
from desktop.history_read import Archive, Unavailable
from desktop.history_share import Store, manage
from desktop.history_stdio import serve_history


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

    def test_independent_grants(self):
        for history in (False, True):
            for report in (False, True):
                with self.subTest(history=history, report=report):
                    manage(self.owner, "historyRevoke", {})
                    with self.owner.db() as db:
                        db.execute("DELETE FROM desktop_shares")
                        if report:
                            db.execute("INSERT INTO desktop_shares VALUES (?)", (key(7),))
                    if history:
                        self.owner.grant()
                    self.assertEqual(len(self.store.read("list_sessions", {})["sessions"]), int(history))
                    with self.owner.db() as db:
                        self.assertEqual(db.execute("SELECT count(*) FROM desktop_shares").fetchone()[0], int(report))
                    with self.assertRaises(Unavailable):
                        self.store.read("read_network_run", {"run_id":key(7)})

    def test_last_fraction_does_not_authorize_a_whole_minute(self):
        stop = EPOCH + 119.75
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            db.execute("UPDATE sessions SET end=? WHERE id=?", (stop, key(1)))
        alias = self.owner.grant(grain=60, end=stop)
        self.assertEqual(self.store.list()[0]["end"], EPOCH + 60)
        with self.assertRaises(Unavailable):
            self.store.read("get_session_summary", {"alias": alias, "end": 120})

    def test_role_fields_grammar(self):
        alias = self.owner.grant(roles=["gateway"], grain=60, latency=False)
        args = {"alias":alias}
        item = self.store.read("get_session_summary", args)
        self.assertNotIn("median", item["roles"]["gateway"])
        self.assertEqual(list(item["roles"]), ["gateway"])
        for bad in (dict(alias=key(1)), dict(alias="s999"), dict(start=-1), dict(end=1201),
                    dict(end=1800), dict(start=True), dict(start=1), dict(roles=["ref1"]),
                    dict(sql="ignore"), dict(url="ignore"), dict(path="ignore"), dict(consent=True)):
            with self.subTest(bad=bad), self.assertRaises(Unavailable):
                self.store.read("get_monitoring_history", args | bad)
        with self.assertRaises(Unavailable):
            self.store.read("get_incidents", args)
        self.assertNotIn("PRIVATE_LABEL", json.dumps(item))

    def test_expiration_and_change_before_delivery(self):
        alias = self.owner.grant()
        args = {"alias":alias}
        self.store.archive.now = lambda: self.store_time
        self.store_time = 2**34
        with self.assertRaises(Unavailable):
            self.store.read("get_session_summary", args)
        from time import time
        self.store_time = time()
        original = self.store.archive.read

        def revoke(*args, **kwargs):
            data = original(*args, **kwargs)
            manage(self.owner, "historyRevoke", {})
            return data

        self.store.archive.read = revoke
        with self.assertRaises(Unavailable):
            self.store.read("get_session_summary", args)

    def test_regrant_paging(self):
        alias = self.owner.grant()
        args = {"alias":alias}
        page = self.store.read("get_monitoring_history", args)
        self.assertFalse(page["complete"])
        self.assertEqual(page["scanned"], [0,480])
        self.assertEqual(page["roles"]["gateway"]["expected"], 480)
        args["cursor"] = page["next"]
        second = self.store.read("get_monitoring_history", args)
        self.assertEqual(second["scanned"], [480,960])
        for modified in (dict(end=960),dict(roles=["gateway"]),dict(cursor="invented")):
            with self.assertRaises(Unavailable):
                self.store.read("get_monitoring_history", args | modified)
        manage(self.owner, "historyRevoke", {})
        new = self.owner.grant()
        with self.assertRaises(Unavailable):
            self.store.read("get_monitoring_history", args | {"alias":new})
        fresh = self.store.read("get_monitoring_history", {"alias":new})
        self.assertNotEqual(fresh["reference"], page["reference"])

    def test_unrelated_writer_keeps_alias_and_cursor(self):
        args = {"alias": self.owner.grant()}
        first = self.store.read("get_monitoring_history", args)
        ready = threading.Event()
        release = threading.Event()
        def writer():
            with closing(sqlite3.connect(self.owner.monitor.path)) as db:
                with db:
                    db.execute("UPDATE q_profile SET latest=latest+1 WHERE id=?", (key(2),))
                    db.execute("DELETE FROM q_raw WHERE id=?", (key(2),))
                ready.set()
                release.wait(5)
        worker = threading.Thread(target=writer)
        worker.start()
        try:
            self.assertTrue(ready.wait(3))
            self.assertEqual(self.store.list()[0]["alias"], args["alias"])
            self.assertEqual(self.store.read("get_monitoring_history", args)["reference"], first["reference"])
            second = self.store.read("get_monitoring_history", dict(args, cursor=first["next"]))
            self.assertEqual(second["scanned"], [480,960])
        finally:
            release.set()
            worker.join(5)

    def test_mutations_and_replacement_break_alias_and_cursor(self):
        import shutil
        for change in ("minute", "raw", "session", "prune", "replacement"):
            with self.subTest(change=change), tempfile.TemporaryDirectory() as tmp:
                owner = Owner(Path(tmp).absolute())
                path = owner.monitor.path
                store = Store(owner.path, Archive(path))
                args = dict(alias=owner.grant())
                token = store.read("get_monitoring_history", args)["next"]
                if change == "replacement":
                    clone = path.with_suffix(".copy")
                    shutil.copy2(path, clone)
                    clone.replace(path)
                else:
                    with closing(sqlite3.connect(path)) as db, db:
                        db.execute({
                            "minute": "UPDATE q_minute SET data=x'00' WHERE id=? AND slot=900",
                            "raw": "DELETE FROM q_raw WHERE id=? AND slot=1140",
                            "session": "UPDATE sessions SET end=end-1 WHERE id=?",
                            "prune": "DELETE FROM sessions WHERE id=?",
                        }[change], (key(1),))
                for request in (args, dict(args, cursor=token)):
                    with self.assertRaises(Unavailable):
                        store.read("get_monitoring_history", request)

    def test_unrelated_commits_between_pages_and_change_at_delivery(self):
        alias = self.owner.grant()
        args = {"alias": alias}
        page = self.store.read("get_monitoring_history", args)
        with closing(sqlite3.connect(self.owner.monitor.path)) as db:
            for offset in (480, 960):
                def commit():
                    with closing(sqlite3.connect(self.owner.monitor.path)) as writer, writer:
                        writer.execute("UPDATE sessions SET spent=spent+1 WHERE id=?", (key(2),))
                thread = threading.Thread(target=commit)
                thread.start()
                thread.join(5)
                self.assertEqual(db.execute("SELECT spent FROM sessions WHERE id=?", (key(2),)).fetchone()[0],
                                 offset//480)
                page = self.store.read("get_monitoring_history", dict(args, cursor=page["next"]))
                self.assertEqual(page["scanned"][0], offset)
        other = self.owner.grant(key=key(2), start=EPOCH+1500, end=EPOCH+1620)
        original = self.store.archive.read
        def prune_before_return(*a, **kw):
            result = original(*a, **kw)
            with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
                db.execute("DELETE FROM q_minute WHERE id=? AND slot=900", (key(1),))
            return result
        self.store.archive.read = prune_before_return
        with self.assertRaises(Unavailable):
            self.store.read("get_session_summary", args)
        self.assertEqual([row["alias"] for row in self.store.list()], [other])

    def test_unrelated_change_after_scan_rechecks_seal(self):
        args = dict(alias=self.owner.grant())
        expected = self.store.read("get_session_summary", args)
        original = self.store.archive.read

        def commit_elsewhere(*a, **kw):
            result = original(*a, **kw)
            with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
                db.execute("UPDATE sessions SET spent=spent+1 WHERE id=?", (key(2),))
            return result

        self.store.archive.read = commit_elsewhere
        self.assertEqual(self.store.read("get_session_summary", args), expected)

    def test_concurrent_commit_before_scan_rebinds_only_unchanged_grant(self):
        args = {"alias": self.owner.grant()}
        expected = self.store.read("get_session_summary", args)
        original = self.store.archive.read
        budgets = []

        def commit_between_bind_and_read(*a, **kw):
            budgets.append(kw["budget"])
            if len(budgets) == 1:
                with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
                    db.execute("UPDATE sessions SET spent=spent+1 WHERE id=?", (key(2),))
            return original(*a, **kw)

        self.store.archive.read = commit_between_bind_and_read
        self.assertEqual(self.store.read("get_session_summary", args), expected)
        self.assertEqual(len(budgets), 2)
        self.assertIs(budgets[0], budgets[1])
        self.assertEqual(len(self.store.hits), 2)

    def test_retry_does_not_switch_to_a_new_grant_or_reuse_a_cursor(self):
        args = {"alias": self.owner.grant()}
        first = self.store.read("get_monitoring_history", args)
        before = self.store.cursors.copy()
        original = self.store.query
        calls = []

        def revoke_after_query(*a):
            result = original(*a)
            calls.append(result)
            manage(self.owner, "historyRevoke", {})
            self.owner.grant()
            raise Unavailable("archive_busy")

        self.store.query = revoke_after_query
        with self.assertRaisesRegex(Unavailable, "authorization_unavailable"):
            self.store.read("get_monitoring_history", dict(args, cursor=first["next"]))
        self.assertEqual(len(calls), 1)
        self.assertEqual(before, self.store.cursors)

    def test_persistent_busy_is_bounded_and_cancelled_read_is_not_restarted(self):
        from desktop.history_read import Budget
        args = {"alias": self.owner.grant()}
        calls = []

        def busy(*a, **kw):
            calls.append(kw["budget"])
            raise Unavailable("archive_busy")

        self.store.archive.read = busy
        with self.assertRaisesRegex(Unavailable, "archive_busy"):
            self.store.read("get_session_summary", args)
        self.assertEqual(len(calls), 4)
        calls.clear()
        with self.assertRaisesRegex(Unavailable, "cancelled"):
            self.store.read("get_session_summary", args, Budget(cancelled=lambda: bool(calls)))
        self.assertEqual(len(calls), 1)

    def test_snapshot_and_multiple_clients(self):
        args = {"alias":self.owner.grant()}
        other = Store(self.owner.path, Archive(self.owner.monitor.path))
        success = []
        def read(client):
            success.append(client.read("get_session_summary", args)["reference"])
        threads = [threading.Thread(target=read, args=(client,)) for client in (self.store,other)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join(timeout=5)
        self.assertEqual(len(success),2)
        self.assertEqual(len(set(success)),1)
        with self.store.lock, self.assertRaisesRegex(Unavailable,"busy"):
            self.store.read("get_session_summary", args)
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            db.execute("DELETE FROM q_raw")
        for client in (self.store, other):
            with self.assertRaises(Unavailable):
                client.read("get_session_summary",args)

    def test_bad_preference_and_single_use_ticket(self):
        opts = dict(key=key(1), start=EPOCH, end=EPOCH+1200, grain=60,
                    latency=False, roles=["gateway"], minutes=5, compare=False)
        ticket = manage(self.owner, "historyPreview", opts)
        self.assertEqual(self.store.list(), [])
        grant = {"ticket":ticket["ticket"]}
        manage(self.owner, "historyEnable", grant)
        with self.assertRaises(Unavailable):
            manage(self.owner, "historyEnable", grant)
        with self.owner.db() as db:
            items = json.loads(db.execute("SELECT value FROM desktop_preferences").fetchone()[0])
            items[0]["compare"] = "private-marker"
            db.execute("UPDATE desktop_preferences SET value=?", (json.dumps(items),))
        with self.assertRaises(Unavailable):
            self.store.read("list_sessions", {})
        manage(self.owner, "historyRevoke", {})
        self.assertFalse(self.store.list())

    def test_rate(self):
        for _ in range(60):
            self.store.read("list_sessions", {})
        with self.assertRaisesRegex(Unavailable,"rate_limited"):
            self.store.read("list_sessions", {})

    def test_stdio_subprocess(self):
        alias = self.owner.grant(compare=True)
        later = self.owner.grant(key=key(2),start=EPOCH+1500,end=EPOCH+1620,compare=True)
        calls = [("initialize", {"protocolVersion":"2025-06-18","capabilities":{}}),
                 ("notifications/initialized",{}), ("tools/list",{})]
        for tool in ("list_sessions", "get_session_summary","get_incidents","get_monitoring_history",
                     "compare_sessions","get_baseline","read_network_run"):
            arguments = {"list_sessions": {}, "compare_sessions": dict(alias=later,reference=alias),
                         "get_baseline": dict(alias=later,references=[alias])}
            calls.append(("tools/call",dict(name=tool,arguments=arguments.get(tool,dict(alias=alias)))))
        body = b"".join((json.dumps(dict(jsonrpc="2.0",method=m,params=p,
                                        **({} if i==1 else {"id":i})))+"\n").encode()
                        for i,(m,p) in enumerate(calls))
        proc = subprocess.run([sys.executable,"-B","-S","-c",CHILD,str(self.owner.path.parent)],
                              input=body, capture_output=True, timeout=10, check=True)
        self.assertEqual(proc.stderr,b"")
        frames = [json.loads(line)["result"] for line in proc.stdout.splitlines()]
        self.assertEqual(frames[0]["protocolVersion"],"2025-06-18")
        self.assertEqual(len(frames[1]["tools"]),6)
        self.assertTrue(all(t["annotations"]["readOnlyHint"] for t in frames[1]["tools"]))
        self.assertTrue(all(not r["isError"] for r in frames[2:-1]))
        self.assertTrue(frames[-1]["isError"])
        self.assertNotIn(key(1).encode(), proc.stdout)
        self.assertNotIn(b"PRIVATE_LABEL",proc.stdout)

    def test_bad_frames(self):
        output = io.BytesIO()
        for data in (b"x"*8193+b"\n",b"unfinished"):
            self.assertEqual(serve_history(self.store, io.BytesIO(data),output),7)
        self.assertEqual(output.getvalue(),b"")
        serve_history(self.store,io.BytesIO(b'{"id":0,"id":1,"secret":"marker"}\n'),output)
        self.assertNotIn(b"marker",output.getvalue())


CHILD = """
import sys
from pathlib import Path
from desktop.history_read import Archive
from desktop.history_share import Store
from desktop.history_stdio import serve_history
folder=Path(sys.argv[1])
store=Store(folder/"network.db",Archive(folder/"series.db"))
assert not set(sys.modules)&{"socket","openai","desktop.monitor","reporting.agent"}
sys.exit(serve_history(store,sys.stdin.buffer,sys.stdout.buffer))
"""

class Projection(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.owner = Owner(Path(directory.name).absolute())
        self.archive = Archive(self.owner.monitor.path)
        self.store = Store(self.owner.path, self.archive)

    def test_context_and_compare_guards(self):
        x = self.owner.grant(compare=True)
        y = self.owner.grant(key=key(2),start=EPOCH+1500,end=EPOCH+1620)
        for name,args in (("compare_sessions",dict(alias=y,reference=x)),
                          ("get_baseline",dict(alias=x,references=[y]))):
            with self.assertRaises(Unavailable):
                self.store.read(name,args)
        y = self.owner.grant(key=key(2),start=EPOCH+1500,end=EPOCH+1620,compare=True)
        compare=self.store.read("compare_sessions", dict(alias=y,reference=x))
        self.assertTrue(compare["matched"])
        ctx = self.store.read("get_incidents",dict(alias=x,start=60,end=68,margin=60))
        self.assertEqual(ctx["during"]["pair"]["rounds"],4)
        self.assertTrue(ctx["before"]["end"]==ctx["during"]["start"])
        with self.assertRaises(Unavailable):
            self.store.read("get_incidents",dict(alias=x,start=-1,end=68,margin=60))

    def test_three_consumers_month(self):
        from base64 import urlsafe_b64encode
        from demo.offline.archive import DAY
        from desktop.history_compare import daily, desktop_analysis
        from desktop.history_share import bind
        with closing(sqlite3.connect(self.owner.monitor.path)) as db, db:
            for i in range(31):
                add(db, i+3, EPOCH+i*DAY+19*3600-1800, 3600, raw=False)
        aliases = []
        for i in range(31):
            start = EPOCH+i*DAY+19*3600-1800
            aliases.append(self.owner.grant(key=key(i+3),start=start,end=start+3600,compare=True))
        windows = [bind(self.archive,i) for i in self.store.grants()]
        out = daily(self.archive,windows[-1],windows[:-1],days=30)
        args = dict(alias=aliases[-1],references=aliases[:-1],days=30)
        projected = self.store.read("get_baseline",args)
        self.assertEqual(out, projected)
        encoded = urlsafe_b64encode(b"".join(bytes.fromhex(key(i+3)) for i in range(30)))
        shown = desktop_analysis(self.owner.monitor.path,key=key(33),start=start,end=start+3600,
                                 mode="days",keys=encoded.decode(),days=30,zone="UTC")
        for k in ("validDays","higher","typical","samples","medianDelta","referenceDays"):
            self.assertEqual(shown[k],out[k])
        self.assertEqual(out["validDays"],30)
        for a,b in zip(shown["rows"],out["rows"],strict=True):
            self.assertEqual((a[0],a[3]),(b[0],b[3]))
            for i in (1,2):
                self.assertEqual({**a[i],"sources":[]},{**b[i],"sources":[]})
        manage(self.owner,"historyRevoke",{})
        with self.assertRaises(Unavailable):
            self.store.read("get_baseline",args)
