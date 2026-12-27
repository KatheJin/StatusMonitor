"""A1 gates 13-20. Run independently of the optional decision package."""
from dataclasses import asdict, replace
import json
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import unittest

from demo.offline.direct import minute, run
from demo.offline.history import Host, Memory, Session, example, legacy, project, scope, series
from reporting.evidence_query import Counts, Data, Error, Pair, Query, facts, query, verify


SUMMARY = Query("summary", "s1")


def read(s, request=SUMMARY, **changes):
    return query(Host(scope(**changes)).bind(), Memory((s,)), request)


class EvidenceTests(unittest.TestCase):
    def test_13_minute(self):
        sample = minute()
        data = sample["summary"]["data"]
        g, a, b = data["counts"]
        self.assertEqual((g["valid"], g["planned"], g["timeout"]), (58, 60, 1))
        self.assertEqual((g["missing"], g["unavailable"]), (1, 1))
        self.assertEqual((a["timeout"], b["timeout"], data["pair"]["replies"]), (30, 30, 30))
        self.assertEqual([e["slot"] for e in sample["gateway_events"]["data"]["events"]],
                         [3, 11, 13])

    def test_13_whole_and_matched(self):
        item = example(3)
        g, a, b = item.data.counts
        self.assertEqual((8, 8, 7, 1), (g.planned, g.valid, g.reply, g.timeout))
        self.assertEqual((4, 4), (a.timeout, b.timeout))
        self.assertEqual(item.data.pair, Pair(0, 6, 4, 4, 6, 8))
        self.assertIsNone(item.data.pair.outage_s)
        self.assertIsNone(g.uncertainty_ms)
        self.assertEqual(item.window.zone, "UTC")
        self.assertEqual(item.ref, example().ref)
        self.assertTrue(all(verify(item, f) for f in facts(item)))

    def test_14_move_timeout(self):
        item = example(2)
        g = item.data.counts[0]
        self.assertEqual((g.timeout, g.valid), (1, 8))
        self.assertEqual(item.data.pair, Pair(0, 6, 3, 4, 6, 8))
        self.assertNotEqual(item.ref, example(3).ref)

    def test_15_standalone(self):
        root = Path(__file__).resolve().parents[1]
        with tempfile.TemporaryDirectory() as temp:
            for name in ("reporting/evidence_query.py", "demo/offline/history.py",
                         "demo/offline/direct.py"):
                path = Path(temp) / name
                path.parent.mkdir(exist_ok=True, parents=True)
                shutil.copyfile(root / name, path)
            child = subprocess.run([sys.executable, "-B", "-I", "-S", "-c", ISOLATED],
                                   cwd=temp, capture_output=True, check=True, timeout=10)
            self.assertEqual(json.loads(child.stdout), json.loads(json.dumps([run(), minute()])))

    def test_16_projection(self):
        for slot, expected in ((3, 4), (2, 3)):
            with self.subTest(slot=slot):
                auth = Host(scope()).bind()
                reader = Memory((series(failure=slot),))
                direct = query(auth, reader, SUMMARY)
                external = project(auth, reader, SUMMARY)
                self.assertEqual(external["data"]["pair"]["replies"], expected)
                self.assertLess(set(external), set(asdict(direct)))
                for k, v in external.items():
                    self.assertEqual(v, asdict(direct)[k])

    def test_17_middle(self):
        raw = series(2400, failure=None, refs="reply")
        dirty = replace(raw, rows=tuple(r if 120 <= r.slot < 2220 else
                        replace(r, status="timeout", rtt_ms=None) for r in raw.rows))
        db = Memory((dirty, series(2400, key=2, gateway="timeout")))
        auth = Host(scope(start=120, end=2220)).bind()
        listing = query(auth, db, Query("sessions"))
        self.assertEqual((listing.window.alias, listing.window.start, listing.window.end),
                         ("s1", 120, 2220))
        self.assertNotIn("total", str(asdict(listing)))
        self.assertEqual(listing, query(auth, Memory((raw,)), Query("sessions")))
        full = query(auth, db, SUMMARY)
        self.assertEqual(full, query(auth, Memory((raw,)), SUMMARY))
        self.assertEqual([c.reply for c in full.data.counts], [2100, 1050, 1050])
        self.assertEqual(query(auth, db, Query("events", "s1")).data.events, ())
        for q in (Query("compare", "s1"), Query("baseline", "s1"), Query("sessions", limit=32),
                  replace(SUMMARY, start=119), replace(SUMMARY, end=2221), Query("events", "s2")):
            with self.subTest(q=q):
                self.assertIsInstance(query(auth, db, q), Error)

    def test_17_buckets(self):
        for q in (replace(SUMMARY, start=1), replace(SUMMARY, end=119),
                  replace(SUMMARY, grain=1), Query("events", "s1")):
            with self.subTest(q=q):
                self.assertEqual(read(series(120), q, finest=60, end=120), Error.GRAIN)
        item = read(series(120), replace(SUMMARY, start=60), finest=60, end=120)
        self.assertEqual(item.data.counts[0].reply, 60)
        self.assertIsNone(item.data.pair)

    def test_17_summary_only(self):
        self.assertEqual(read(series(), replace(SUMMARY, start=1), fields=("counts",)), Error.GRAIN)

    def test_17_fields_and_roles(self):
        item = read(series(), fields=("counts",), roles=("gateway",))
        self.assertEqual(len(item.data.counts), 1)
        self.assertIsNone(item.data.counts[0].maximum_ms)
        self.assertIsNone(item.data.pair)
        self.assertEqual(read(series(), Query("events", "s1"), fields=("counts",)), Error.DENIED)
        self.assertEqual(read(series(), replace(SUMMARY, roles=("ref2",)),
                              roles=("gateway",)), Error.DENIED)

    def test_18_change_during_read(self):
        for change in ("revoked", "regrant", "expires", "snapshot"):
            with self.subTest(change=change):
                host = Host(scope())
                auth = host.bind()

                class Changing:
                    def read(self, *args):
                        data = Memory((series(),)).read(*args)
                        if change == "expires":
                            host.time = 100
                        elif change == "snapshot":
                            host.grant = scope(snapshot=2)
                        else:
                            host.grant = None
                            if change == "regrant":
                                host.grant = scope(generation=2)
                        return data

                self.assertEqual(query(auth, Changing(), SUMMARY), Error.DENIED)
                self.assertEqual(query(auth, Memory((series(),)), SUMMARY), Error.DENIED)

    def test_18_stale_reference_and_spoofs(self):
        old = example()
        new = read(series(), generation=2)
        self.assertNotEqual(new.ref, old.ref)
        self.assertFalse(verify(new, facts(old)[0]))
        claim = facts(new)[1]
        for field, value in (("denominator", 9), ("unit", "ms"), ("start", -1),
                             ("role", "ref2"), ("ref", "made-up"), ("value", True),
                             ("alias", "s2"), ("value", float("nan")), ("predicate", "outage")):
            with self.subTest(field=field):
                self.assertFalse(verify(new, replace(claim, **{field: value})))

    def test_18_opaque(self):
        for op in ("sessions", "summary"):
            for changes in (dict(purpose="report"), dict(revoked=True), dict(expires=0)):
                with self.subTest(op=op, changes=changes):
                    self.assertEqual(read(series(), Query(op), **changes), Error.DENIED)
        self.assertEqual(read(series(), Query("summary", "s2")), read(series(key=2)))
        self.assertEqual(read(series(key=2)), Error.DENIED)

    def test_19_denominators(self):
        for state, expected in (("timeout", (8, 8, 8, 0)), ("unreachable", (8, 8, 8, 0)),
                                ("missing", (8, 0, None, 0)), ("unavailable", (8, 0, None, 0)),
                                ("inactive", (0, 0, None, 8))):
            with self.subTest(state=state):
                item = read(series(failure=None, gateway=state))
                row = item.data.counts[0]
                actual = {f.predicate: (f.value, f.denominator) for f in facts(item)
                          if f.role == "gateway"}
                n, valid, missed, inactive = expected
                self.assertEqual((row.planned, row.valid, row.inactive_s), (n, valid, inactive))
                self.assertEqual(actual.get("coverage"), (valid, n) if n else None)
                self.assertEqual(actual.get("no_reply"), (missed, valid) if valid else None)
                self.assertIsNone(row.maximum_ms)
                self.assertEqual(row.unavailable, 8 if state == "unavailable" else 0)
                self.assertEqual(row.missing, 8 if state == "missing" else 0)

    def test_19_unknown_matched_gateway(self):
        s = series()
        changed = replace(s, rows=(replace(s.rows[0], status="missing", rtt_ms=None,
                                           observed_ms=None), *s.rows[1:]))
        item = read(changed)
        self.assertEqual(item.data.pair.unknown_gateway, 1)
        self.assertFalse(any(f.predicate == "matched_reply" for f in facts(item)))

    def test_19_legacy(self):
        self.assertEqual(read(legacy(), end=60), Error.GRAIN)
        item = read(legacy(), end=60, finest=60)
        self.assertIn("no_pairing", item.data.limits)
        self.assertIsNone(item.data.pair)
        self.assertEqual(item.data.counts[0].valid, 60)

    def test_20_half_open(self):
        left, right = [read(series(), replace(SUMMARY, start=a, end=b))
                       for a, b in ((0, 3), (3, 8))]
        self.assertEqual([x.data.counts[0].valid for x in (left, right)], [3, 5])
        self.assertEqual([x.data.counts[0].timeout for x in (left, right)], [0, 1])
        self.assertEqual([x.data.pair.rounds for x in (left, right)], [2, 2])
        events = read(series(), Query("events", "s1", start=3, limit=1)).data
        self.assertTrue(events.truncated)
        self.assertEqual((events.events[0].slot, events.events[0].observed_ms), (3, 3025))

    def test_20_identity(self):
        a, b = series(), series(key=2, failure=2)
        self.assertEqual(a.label, b.label)
        db = Memory((a, b))
        for key, expected in ((1, 4), (2, 3)):
            auth = Host(scope(session_key=key)).bind()
            self.assertEqual(query(auth, db, SUMMARY).data.pair.replies, expected)

    def test_20_provenance(self):
        s = series()
        other = replace(s, rows=tuple(replace(r, observer="o2")
                                      if r.role == "ref1" else r for r in s.rows))
        self.assertIsNone(read(other).data.pair)
        self.assertIn("different_observers", read(other).data.limits)
        for update, error in ((dict(snapshot=2), Error.DENIED),
                              (dict(observer="o2"), Error.INCOMPARABLE),
                              (dict(observed_ms=8000), Error.INCOMPARABLE)):
            with self.subTest(update=update):
                changed = replace(s, rows=(replace(s.rows[0], **update), *s.rows[1:]))
                self.assertEqual(read(changed), error)

    def test_17_reader_envelope(self):
        for bad in (Data(counts=(Counts("ref1", 1, 0, 0, 0, 0),)),
                    Data(counts=(Counts("gateway", 0, 8, 0, 0, 0, maximum_ms=0),)),
                    Data(counts=(Counts("gateway", 9, 0, 0, 0, 0),)),
                    Data(limits=("private",))):
            with self.subTest(bad=bad):
                class BadReader:
                    def read(self, *args):
                        return bad

                auth = Host(scope(roles=("gateway",))).bind()
                self.assertEqual(query(auth, BadReader(), SUMMARY), Error.INTERNAL)

    def test_typed_errors(self):
        for q in (replace(SUMMARY, start=False), replace(SUMMARY, grain=1.0),
                  replace(SUMMARY, roles=["gateway"]), replace(SUMMARY, limit=0),
                  replace(SUMMARY, end=float("nan")), {"consent": True}):
            self.assertEqual(read(series(), q), Error.INVALID)
        self.assertEqual(read(Session(1)), Error.EMPTY)
        for fault, expected in ((RuntimeError("private"), Error.INTERNAL),
                                (TimeoutError(), Error.TIMEOUT), (Error.BUSY, Error.BUSY),
                                (Error.LARGE, Error.LARGE)):
            class Broken:
                def read(self, *args):
                    if isinstance(fault, Exception):
                        raise fault
                    return fault

            self.assertEqual(query(Host(scope()).bind(), Broken(), SUMMARY), expected)


ISOLATED = """
import sys, os, _thread, json
sys.path.insert(0, os.getcwd())
blocked = ('reporting.agent', 'openai', 'mcp', 'sqlite3', '_sqlite3', 'socket', '_socket',
           'http', 'requests', 'desktop', 'dashboard', 'subprocess', 'psycopg', 'asyncio')
attempts = []
def deny(*args):
    attempts.append(True)
    raise AssertionError('side effect')
class Guard:
    def find_spec(self, name, *args):
        if name == 'reporting' or name in ('demo', 'demo.offline'):
            return
        if name.startswith(blocked) or name.startswith('reporting.') and name != 'reporting.evidence_query':
            deny()
def audit(event, args):
    if event.startswith(('subprocess.', 'socket.', 'sqlite3.', 'os.system', 'os.spawn',
                         'os.mkdir', 'os.rename', 'os.remove', 'ctypes.')):
        deny()
    if event == 'open' and args[2] & (os.O_WRONLY | os.O_RDWR | os.O_CREAT | os.O_TRUNC):
        deny()
_thread.start_new_thread = deny
if hasattr(_thread, 'start_joinable_thread'):
    _thread.start_joinable_thread = deny
sys.meta_path.insert(0, Guard())
sys.addaudithook(audit)
from demo.offline.direct import minute, run
print(json.dumps([run(), minute()]))
assert not attempts
"""
