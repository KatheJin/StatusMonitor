"""Credential-free approval boundary for the local network dashboard."""
from contextlib import closing, contextmanager
import os
import re
from pathlib import Path
import sqlite3
import subprocess
import sys

from dashboard.diagnostic_journal import Changed, Journal, private_root
from dashboard.network_runs import APP_ID, FILES, Runs
from reporting.local_network import local_file
from reporting.network_plan import build

ROOT = Path(__file__).resolve().parents[1]


def directories():
    base = Path(os.environ["LOCALAPPDATA"])
    if not base.is_absolute():
        raise ValueError("A local user profile is required")
    return tuple(local_file(base/directory/file).parent for directory,file in (
        ("StatusMonitor-network-ai","runs.db"), ("StatusMonitor-network-byok","openai.dpapi"),
        ("StatusMonitor-network-diagnostics","network.db")))


class ProductJournal(Journal):
    app_id = 0x534D4E41


class SavedHistory(Runs):
    """Share the report reader without starting a pool, probe, or archive setup."""
    def __init__(self, directory):
        self.path = private_root(directory, allowed_files=FILES)/"network.db"

    @contextmanager
    def db(self):
        with closing(sqlite3.connect(self.path.as_uri()+"?mode=ro",uri=True,timeout=2)) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID:
                raise ValueError("Unexpected history")
            db.row_factory = sqlite3.Row
            yield db


def prepare(history, run, model, language=None):
    if run.startswith("series.") and hasattr(history, "series_plan") and language:
        return history.series_plan(run, model, language)
    if not re.fullmatch("[0-9a-f]{32}",run):
        raise ValueError("Invalid run identity")
    record = history.report(run)
    if record["state"] != "completed" or "assessment" not in record:
        raise Changed("Completed history required")
    return build(run,record["assessment"],model,language)


def launch(ticket):
    # The browser cannot supply an executable, file, URL, shell argument or secret.
    env = {k:os.environ[k] for k in ("SystemRoot","LOCALAPPDATA","TEMP","TMP","CI","GITHUB_ACTIONS") if k in os.environ}
    subprocess.Popen([sys.executable,"-m","dashboard.network_sender","consume","--ticket",ticket],
                     cwd=ROOT,env=env,stdin=subprocess.DEVNULL,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                     creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0),close_fds=True)


class Product:
    def __init__(self, directory, configured, start=launch):
        self.directory = directory
        self.configured = configured
        self.start = start

    @classmethod
    def local(cls):
        journal, keys, _ = directories()
        return cls(journal, lambda: (keys/"openai.dpapi").is_file() and (journal/"runs.db").is_file())

    def saved(self, ticket):
        if not (self.directory/"runs.db").is_file():
            return None
        try:
            row = ProductJournal(self.directory).get(ticket)
        except LookupError:
            return None
        return dict(status=row["status"],result=row["result"])

    def approve(self, preview, ticket):
        if not self.configured() or not preview["max_requests"] or preview["ticket"] != ticket:
            raise Changed("Review the current configured request")
        journal = ProductJournal(self.directory)
        _, inserted = journal.approve_once(preview)
        if inserted:
            try:
                self.start(ticket)
            except OSError:
                if journal.claim(ticket):
                    journal.finish(ticket,"failed",{"reason":"sender_unavailable","requests":0})
        return self.saved(ticket)
