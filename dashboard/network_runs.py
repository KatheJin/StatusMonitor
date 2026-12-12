"""Single-writer private history for explicit diagnostic runs, independent of dashboard snapshots."""

from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3
from threading import Lock
import time
from uuid import uuid4

from dashboard.diagnostic_journal import private_root
from reporting.active_network import VERSION, check_vpn_profile, now, perform
from reporting.host_monitor import writer_lock
from reporting.local_network import local_file
from reporting.network_path import vantage
from reporting import proxy_paths
from reporting.network_assessment import assess

STAGES = ("resources", "route", "icmp", "dns", "target", "control", "summary")
FILES = {"network.db", "network.db-journal", "network.writer.lock"}
APP_ID = 0x534D4E44


class Busy(RuntimeError):
    pass


class Runs:
    def __init__(self, path, profile, execute, policy, vpn_index=None):
        self.path, self.profile, self.execute = path, profile, execute
        self.policy = policy
        self.vpn_index = vpn_index
        self.lock = Lock()
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.spent = False

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path, timeout=1)) as db, db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            yield db

    def setup(self):
        with self.db() as db:
            if db.execute("PRAGMA application_id").fetchone()[0] == 0 and not db.execute("SELECT 1 FROM sqlite_master LIMIT 1").fetchone():
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, profile TEXT, observer TEXT, started TEXT, epoch REAL, "
                           "state TEXT, evidence TEXT)")
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("Unexpected archive")
            db.execute("UPDATE runs SET state='interrupted' WHERE state='running'")

    def start(self, path="standard", *, policy=None, vpn_index=None, worker=None):
        policy = self.policy if policy is None else policy
        plan = policy.plan(path)
        with self.lock, self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            latest = db.execute("SELECT state,epoch FROM runs ORDER BY rowid DESC LIMIT 1").fetchone()
            epoch = time.time()
            if self.spent or latest and (latest["state"] == "running" or epoch-latest["epoch"] < 60):
                raise Busy()
            key = uuid4().hex
            db.execute("INSERT INTO runs VALUES (?,?,?,?,?,'running','{}')", (key, plan, vantage(), now(), epoch))
            db.execute("DELETE FROM runs WHERE rowid NOT IN (SELECT rowid FROM runs ORDER BY rowid DESC LIMIT 20)")
            db.commit()
            if self.profile in {"internet-once","path-once","vpn-once"}:
                self.spent = True
            try:
                self.pool.submit(worker or self._run, key, plan, policy, self.vpn_index if vpn_index is None else vpn_index)
            except RuntimeError:
                db.execute("UPDATE runs SET state='interrupted' WHERE id=?", (key,))
                db.commit()
                raise
            return key

    def _run(self, key, plan, policy, vpn_index):
        results = {}
        def save(stage, data):
            results[stage] = {**data, "evidence_id": f"{key}/{stage}"}
            with self.db() as db:
                db.execute("UPDATE runs SET evidence=? WHERE id=?", (json.dumps(results, allow_nan=False), key))
        try:
            if "/" in plan:
                proxy_paths.perform(policy, plan, save)
                expected = proxy_paths.stages(plan)
            else:
                self.execute(plan, save, **({"vpn_index": vpn_index} if plan == "vpn-once" else {}))
                expected = STAGES
            state = "completed" if results.keys() == set(expected) else "incomplete"
        except Exception:
            # No automatic replay. Earlier completed stages remain available.
            state = "incomplete"
        with self.db() as db:
            db.execute("UPDATE runs SET state=? WHERE id=?", (state, key))

    def history(self):
        with self.read_db() as db:
            rows = [dict(row) for row in db.execute("SELECT id,profile,started,state FROM runs ORDER BY rowid DESC LIMIT 20")]
            remaining = db.execute("SELECT max(epoch) FROM runs").fetchone()[0]
        return dict(version=VERSION, profile=self.profile, stages=STAGES, items=rows, choices=self.policy.choices(),
                    endpoints=list(self.policy.endpoints),
                    expected_vpn_index=self.vpn_index,
                    available_after=(remaining + 60 if remaining is not None else 0), spent=self.spent)

    def report(self, key):
        with self.read_db() as db:
            db.execute("BEGIN")
            row = db.execute("SELECT * FROM runs WHERE id=?", (key,)).fetchone()
            if not row:
                raise LookupError()
            report = self.record(row)
            if row["state"] != "running":
                older = db.execute("SELECT * FROM runs WHERE profile=? AND observer=? AND state='completed' "
                                   "AND epoch<? ORDER BY epoch DESC LIMIT 19",
                                   (row["profile"],row["observer"],row["epoch"]))
                report["assessment"] = assess(report, (self.record(r) for r in older))
        return report

    @staticmethod
    def record(row):
        profile = row["profile"]
        return dict(version=VERSION,id=row["id"],profile=profile,started=row["started"],state=row["state"],
                    stages=("comparison","summary") if profile in {"website","paired"} else proxy_paths.stages(profile) if "/" in profile else STAGES,
                    vantage=row["observer"], evidence=json.loads(row["evidence"]))

    def read_db(self):
        return self.db()


@contextmanager
def sessions(directory, profile, *, execute=perform, endpoints=(), allow_system=False, vpn_index=None):
    check_vpn_profile(profile, vpn_index)
    if profile not in {"lab", "gateway", "internet-once", "path-once", "vpn-once"}:
        raise ValueError("Unknown profile")
    policy = proxy_paths.Policy(profile, tuple(endpoints), allow_system)
    root = Path(directory)
    local_file(root / "network.db")
    root = private_root(root, create=not root.exists(), allowed_files=FILES)
    with writer_lock(root / "network"):
        runs = Runs(root / "network.db", profile, execute, policy, vpn_index)
        try:
            runs.setup()
            yield runs
        finally:
            runs.pool.shutdown(wait=True)
