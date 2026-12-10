"""Desktop-only paths, fixed sender launch and revocable per-report disclosure."""
import json
import os
from pathlib import Path
import re
import subprocess
import sys

from dashboard.network_product import Product, ProductJournal
from dashboard.network_share import MAX_RUNS, RUN_ID, ReadError, SharedHistory
from reporting.active_network import check_vpn_profile
from reporting.proxy_paths import Policy, proxy_endpoint

ROOT_NAME = "StatusMonitor Desktop Alpha"


def root():
    return Path(os.environ["LOCALAPPDATA"]) / ROOT_NAME


def path_choice(mode):
    if mode in ("internet-once", "lab", "gateway"):
        return Policy(mode), "standard", None
    if mode == "lab-proxy":
        return Policy("lab"), "compare", None
    if isinstance(mode, str) and re.fullmatch(r"vpn-once:[1-9][0-9]{0,9}", mode):
        index = int(mode.partition(":")[2])
        check_vpn_profile("vpn-once", index)
        return Policy("vpn-once"), "standard", index
    if isinstance(mode, str) and mode.startswith("proxy:") and len(mode) <= 45:
        endpoint = mode[6:]
        scheme, _ = proxy_endpoint(endpoint)
        return Policy("path-once", (endpoint,)), scheme, None
    raise ValueError("Unsupported diagnostic scope")


def product(mock=False):
    directory = root() / ("Simulation" if mock else "AI")
    ProductJournal(directory, initialize_empty=True)

    def launch(ticket):
        if not re.fullmatch("[0-9a-f]{64}", ticket):
            raise ValueError("Invalid approval")
        env = {k: os.environ[k] for k in ("SystemRoot","WINDIR","LOCALAPPDATA","TEMP","TMP","CI","GITHUB_ACTIONS") if k in os.environ}
        subprocess.Popen([sys.executable, "-I", "-B", "-m", "desktop.sender", "mock" if mock else "openai", ticket],
                         cwd=Path(sys.executable).parent, env=env, stdin=subprocess.DEVNULL,
                         stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, close_fds=True,
                         creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    return Product(directory, lambda: mock or (root()/"Credentials"/"openai.dpapi").is_file(), launch)


def grant_reports(runs, ids):
    if not isinstance(ids, list) or len(ids) > MAX_RUNS or any(not isinstance(i, str) or not RUN_ID.fullmatch(i) for i in ids):
        raise ValueError("Invalid report selection")
    with runs.db() as db:
        db.execute("BEGIN IMMEDIATE")
        available = {r[0] for r in db.execute("SELECT id FROM runs WHERE state!='running'")}
        if not set(ids) <= available or len(ids) != len(set(ids)):
            raise ValueError("Report unavailable")
        db.execute("DELETE FROM desktop_shares")
        db.executemany("INSERT INTO desktop_shares(id) VALUES (?)", [(i,) for i in ids])


class DesktopShare(SharedHistory):
    """Resolve current grants for each call, including an already connected client."""
    def __init__(self, directory):
        self.file = Path(directory) / "network.db"

    def read(self, name, args, stop, deadline):
        from contextlib import closing
        with closing(self.database()) as db:
            db.execute("PRAGMA query_only=ON")
            db.execute("PRAGMA trusted_schema=OFF")
            ids = [row[0] for row in db.execute("SELECT id FROM desktop_shares LIMIT 9")]
        if not ids:
            raise ReadError("sharing_disabled")
        return SharedHistory(self.file.parent, ids).read(name, args, stop, deadline)
