"""Local network workspace for the Windows application. The native window owns stdin."""
import asyncio
from contextlib import closing, contextmanager
import hmac
import json
import errno
from pathlib import Path
import re
import shutil
import socket
import sqlite3
import sys
from desktop.activity import active
from desktop import comparison, monitor
from dashboard.network_runs import Busy
import subprocess
import threading

from fastapi.responses import JSONResponse
import uvicorn

from dashboard.api import BASE, create_app, with_reference_status
from dashboard.diagnostic_journal import private_root
from dashboard.network_reference import load_references
from dashboard.network_runs import APP_ID, FILES, Runs
from desktop.recovery import file_target, publish_new, schema
from desktop.features import grant_reports, path_choice, product, root
from reporting.active_network import connection_details, perform
from reporting.host_monitor import writer_lock
from reporting.local_network import local_file

ROOT = Path(__file__).resolve().parents[1]
CAPACITY = 32 * 1024 * 1024
MODES = ("lab", "gateway", "internet-once")


class DesktopPolicy:
    endpoints = ()

    def choices(self):
        return ["standard"]

    def plan(self, mode):
        if mode not in MODES:
            raise ValueError("Unknown desktop mode")
        return mode


class DesktopRuns(Runs):
    def __init__(self, path):
        super().__init__(path, "lab", perform, DesktopPolicy())

    def series_plan(self, run, model, language):
        from desktop.series_report import prepare
        if not self.monitor:
            raise ValueError("monitoring_unavailable")
        return prepare(self.monitor.path, run, model, language)

    def setup(self):
        if self.path.exists() and self.path.stat().st_size > CAPACITY:
            raise ValueError("Archive exceeds limit")
        with self.db() as db:
            db.execute("BEGIN IMMEDIATE")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            app_id = db.execute("PRAGMA application_id").fetchone()[0]
            if version == app_id == 0 and not db.execute("SELECT 1 FROM sqlite_schema LIMIT 1").fetchone():
                db.execute("CREATE TABLE runs (id TEXT PRIMARY KEY, profile TEXT, observer TEXT, started TEXT, "
                           "epoch REAL, state TEXT, evidence TEXT)")
                db.execute(f"PRAGMA application_id={APP_ID}")
                db.execute("PRAGMA user_version=1")
            elif version != 1 or app_id != APP_ID:
                raise ValueError("Unsupported desktop history version")
            if db.execute("PRAGMA quick_check(1)").fetchone()[0] != "ok":
                raise ValueError("Damaged desktop history")
            db.execute("CREATE TABLE IF NOT EXISTS desktop_shares(id TEXT PRIMARY KEY)")
            db.execute("CREATE TABLE IF NOT EXISTS desktop_preferences(name TEXT PRIMARY KEY, value TEXT)")
            db.execute("CREATE TABLE IF NOT EXISTS desktop_nodes(id TEXT PRIMARY KEY, config TEXT NOT NULL)")
            schema(db)
            db.execute("DELETE FROM desktop_restored WHERE id NOT IN (SELECT id FROM runs)")
            db.execute("DELETE FROM desktop_shares WHERE id NOT IN (SELECT id FROM runs)")
            db.execute("UPDATE runs SET state='interrupted' WHERE state='running'")

    @contextmanager
    def db(self):
        with super().db() as db:
            page = db.execute("PRAGMA page_size").fetchone()[0]
            db.execute(f"PRAGMA max_page_count={CAPACITY // page}")
            yield db

    def start(self, path="lab"):
        if shutil.disk_usage(self.path.parent).free < CAPACITY:
            raise OSError("Insufficient space")
        policy, choice, index = path_choice(path)
        return super().start(choice, policy=policy, vpn_index=index)

    @contextmanager
    def read_db(self):
        with closing(sqlite3.connect(self.path.as_uri() + "?mode=ro", uri=True, timeout=1)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA query_only=ON")
            if db.execute("PRAGMA application_id").fetchone()[0] != APP_ID or db.execute("PRAGMA user_version").fetchone()[0] != 1:
                raise ValueError("Unsupported desktop history version")
            yield db

    def report(self, key):
        report = super().report(key)
        with self.read_db() as db:
            report["restored"] = bool(db.execute("SELECT 1 FROM desktop_restored WHERE id=?", (key,)).fetchone())
        return report

    def history(self):
        view = super().history()
        with self.read_db() as db:
            details = {r["id"]: r for r in db.execute(
                "SELECT id, CASE WHEN profile='website' THEN coalesce("
                "json_extract(evidence,'$.comparison.local.sample.outcome'), 'insufficient') "
                "ELSE json_extract(evidence,'$.summary.code') END AS outcome, "
                "coalesce(json_extract(evidence,'$.comparison.url'), CASE WHEN profile IN ('internet-once','vpn-once') "
                "THEN json_extract(evidence,'$.target.target') || ' · ' || json_extract(evidence,'$.control.target') END) AS website, "
                "json_extract(evidence,'$.comparison.node') AS node FROM runs "
                "WHERE json_valid(evidence) ORDER BY rowid DESC LIMIT 20")}
            for row in view["items"]:
                item = details.get(row["id"])
                if item:
                    row["outcome"] = item["outcome"]
                    row.update({k: item[k] for k in ("website", "node") if item[k] is not None})
            shared = [r[0] for r in db.execute("SELECT id FROM desktop_shares INNER JOIN runs USING(id) LIMIT 8")]
            lang = db.execute("SELECT value FROM desktop_preferences WHERE name='language'").fetchone()
        return view | {"shared": shared, "language": lang[0] if lang else None}


@contextmanager
def history(directory):
    path = local_file(directory / "network.db")
    private_root(directory, create=not directory.exists(), allowed_files=FILES)
    with writer_lock(directory / "network"):
        runs = DesktopRuns(path)
        try:
            runs.setup()
            yield runs
        finally:
            runs.pool.shutdown(wait=True)


def application(runs, port, token, references, ai=None):
    app = create_app(None, port=port, network=runs, dist=ROOT / "ui", network_references=references, network_product=ai)

    @app.middleware("http")
    async def window_only(request, next_handler):
        supplied = request.headers.get("x-status-window", "")
        if not supplied.isascii() or not hmac.compare_digest(token, supplied):
            return JSONResponse({"error": "window_required"}, 403)
        path = request.url.path
        if path.startswith("/api/") and not path.startswith(BASE + "/network-"):
            return JSONResponse({"error": "unknown_route"}, 404)
        if path == BASE + "/network-ai-approve" and request.method == "POST":
            with runs.read_db() as db:
                if db.execute("SELECT 1 FROM desktop_restored WHERE id=?", (request.query_params.get("id"),)).fetchone():
                    return JSONResponse({"error": "restored_report_read_only"}, 403)
        if path == BASE + "/network-start" and request.method == "POST":
            mode = request.query_params.get("path")
            try:
                path_choice(mode)
            except ValueError:
                return JSONResponse({"error": "unknown_mode"}, 403)
            if mode != "lab" and request.headers.get("x-status-consent") != mode:
                return JSONResponse({"error": "confirmation_required"}, 403)
        return await next_handler(request)
    return app


def control(command, runs, references):
    action = command.get("action")
    if action in ("historyRevoke", "monitorClear") and getattr(runs, "assistant", None):
        if runs.assistant.turn:
            runs.assistant.turn.cancel()
        if runs.assistant.jobs:
            runs.assistant.jobs.revoke()
    if action in ("assistantView", "assistantConnect", "assistantDisconnect", "assistantAnalyze",
                  "assistantCancel", "assistantApprove", "assistantDecline", "assistantArm", "assistantDisarm"):
        if not getattr(runs, "assistant", None):
            from desktop.assistant_host import Host
            runs.assistant = Host(runs)
        return runs.assistant.command(action, json.loads(command.get("value") or "{}"))
    if action in ("diagnosisStart", "diagnosisPoll", "diagnosisCancel"):
        from desktop.diagnosis import handle
        return handle(runs, action, command["value"])
    if action in ("controlView", "controlEnable", "controlSelect", "controlApprove", "controlCancel", "controlDisable"):
        if not runs.monitor:
            raise ValueError("monitoring_unavailable")
        data = json.loads(command.get("value") or "{}")
        if not isinstance(data, dict):
            raise ValueError("invalid")
        if not getattr(runs, "endpoint", None):
            if action != "controlEnable":
                return {"enabled": False, "external": False}
            from desktop.control import Control
            from desktop.control_link import Endpoint
            runs.endpoint = Endpoint(Control(runs.monitor))
        return runs.endpoint.native(action, data)
    if action in ("historyPreview", "historyCancel", "historyEnable", "historyRevoke", "historyStatus"):
        from desktop.history_share import manage
        return manage(runs, action, json.loads(command["value"]))
    if action in ("qualityCsv","qualityReport","qualitySamples"):
        from desktop.quality_export import export, samples
        as_csv = action!="qualityReport"
        target = file_target(command["file"],runs.path.parent.parent,".csv" if as_csv else ".html")
        query = json.loads(command["value"])
        payload = samples(runs.monitor,query) if action=="qualitySamples" else export(runs.monitor,query,command["language"],as_csv)
        publish_new(target,payload)
        return {"saved":True}
    if action == "qualityTiming":
        # Only the one-minute, fixed loopback rehearsal records UI timings. No URLs or payloads.
        mon = runs.monitor
        data = json.loads(command["value"])
        with mon.lock:
            if mon.running() and getattr(mon,"rehearsal",False):
                if any(type(data[k]) is not int or not 0<=data[k]<=1000000 for k in ("ms","bytes")):
                    raise ValueError("timing")
                with closing(monitor.connect(mon.path)) as db,db:
                    db.execute("INSERT INTO q_refresh SELECT ?,?,? WHERE (SELECT count(*) FROM q_refresh "
                               "WHERE id=?)<60",(mon.key,data["ms"],data["bytes"],mon.key))
        return {}
    if action == "monitorActive":
        return bool(runs.monitor and runs.monitor.running())
    if action == "monitorStart":
        return runs.monitor.start(json.loads(command["value"]))
    if action == "monitorStop":
        runs.monitor.request_stop()
        return {"stopping": True}
    if action == "monitorPower":
        return runs.monitor.power(command["value"])
    if action == "monitorClear" and command["value"] == "delete-series":
        if getattr(runs, "diagnosis", None):
            runs.diagnosis.cancel()
        from desktop.history_share import manage
        manage(runs, "historyRevoke", {})
        return runs.monitor.clear()
    if action in {"listNodes","saveNode","deleteNode","testNode","compareWebsite"}:
        data = json.loads(command.get("value") or "null")
        if action == "listNodes":
            with runs.read_db() as db:
                return {"nodes": comparison.nodes(db)}
        if action in {"saveNode","deleteNode"}:
            with runs.db() as db:
                return comparison.configure(db,action,data)
        if action == "testNode":
            node = comparison.node_for(runs,data)
            if not node:
                raise ValueError("Select a node")
            comparison.transport.hello(node)
            return {"connected":True}
        if set(data) != {"url","node","bound","consent"} or data["consent"] is not True:
            raise ValueError("Explicit approval required")
        selection = comparison.Selection(data["url"], comparison.node_for(runs,data["node"]), data["bound"])
        if shutil.disk_usage(runs.path.parent).free < CAPACITY:
            raise OSError("Insufficient space")
        try:
            key = Runs.start(runs,policy=selection,worker=lambda *args: comparison.execute(runs,*args))
        except Busy:
            return {"error":"cooldown"}
        return {"run":key}
    if command.get("action") == "language" and command.get("language") in ("en-US","zh-CN","ja-JP"):
        with runs.db() as db:
            db.execute("INSERT OR REPLACE INTO desktop_preferences VALUES ('language', ?)", (command["language"],))
        return {"saved": True}
    if command.get("action") == "export":
        key = command["id"]
        if not isinstance(key, str) or not re.fullmatch("[0-9a-f]{32}", key):
            raise ValueError("Invalid report")
        target = file_target(command["file"], runs.path.parent.parent, ".json")
        report = with_reference_status(runs.report(key), references)
        publish_new(target, json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False).encode("utf-8"))
        return {"saved": True}
    if command.get("action") == "reference":
        paths = command["paths"]
        if not isinstance(paths, list) or len(paths) not in (1, 2) or any(not isinstance(p,str) for p in paths):
            raise ValueError("Invalid selection")
        selected = [Path(p) for p in paths]
        key = "pilot" if len(selected) == 1 else "pair"
        references[key] = load_references(**{key:selected[0] if key == "pilot" else selected})[key]
        return {"state": references[key]["state"]}
    if command.get("action") == "adapters":
        return {"adapters": connection_details()["vpn_adapters"]}
    if command.get("action") == "share":
        grant_reports(runs, command["ids"])
        return {"saved": True}
    raise ValueError("Unknown desktop action")


async def serve(channel, *, mock=False):
    token = channel.readline(128).strip()
    if not re.fullmatch("[0-9a-f]{64}", token):
        raise ValueError("Invalid window session")
    # These values arrive on the native parent's private pipe. No file selector exists in HTTP.
    grant = json.loads(channel.readline(32768))
    if not isinstance(grant, list) or len(grant) not in (0, 1, 2):
        raise ValueError("Invalid saved reference")
    paths = [Path(item) for item in grant]
    references = load_references(pilot=paths[0] if len(paths) == 1 else None,
                                 pair=paths if len(paths) == 2 else None)
    directory = root() / "History"
    with history(directory) as runs, closing(socket.socket()) as listener:
        listener.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        listener.bind(("127.0.0.1", 0))
        listener.listen(16)
        port = listener.getsockname()[1]
        try:
            ai = product(mock)
        except (OSError, sqlite3.Error, ValueError, subprocess.SubprocessError):
            ai = None
        try:
            store = private_root(root() / "Monitoring", allowed_files=monitor.FILES)
            runs.monitor = monitor.Monitor(store / "series.db")
        except (OSError, ValueError, sqlite3.Error, subprocess.SubprocessError):
            runs.monitor = None
        # The renderer can be suspended before its first poll, or never visit Settings.
        if runs.monitor:
            try:
                from desktop.assistant_host import Host
                runs.assistant = Host(runs)
                runs.assistant.activate()
            except (OSError, ValueError, KeyError):
                pass  # A missing or conflicting client must not block manual monitoring.
        app = application(runs, port, token, references, ai)
        server = uvicorn.Server(uvicorn.Config(app, access_log=False, log_config=None, log_level="error",
                                               loop="asyncio", http="h11", ws="none", lifespan="on",
                                               proxy_headers=False, timeout_keep_alive=2, limit_concurrency=24))
        task = asyncio.create_task(server.serve(sockets=[listener]))
        while not server.started and not task.done():
            await asyncio.sleep(.02)
        if not server.started:
            await task
            raise RuntimeError("Server unavailable")
        print(port, flush=True)
        def closed():
            try:
                for line in iter(lambda: channel.readline(32769), ""):
                    if len(line) > 32768 or not line.endswith("\n"):
                        break
                    try:
                        answer = control(json.loads(line), runs, references)
                    except (monitor.End, OSError, ValueError, LookupError, TypeError, AttributeError, sqlite3.Error, subprocess.SubprocessError, OverflowError):
                        answer = {"error":"unavailable"}
                    print(json.dumps(answer, ensure_ascii=True), flush=True)
            finally:
                if getattr(runs, "assistant", None):
                    runs.assistant.close()
                if getattr(runs, "diagnosis", None):
                    runs.diagnosis.cancel()
                if runs.monitor:
                    if getattr(runs, "endpoint", None):
                        runs.endpoint.native("controlDisable", {})
                    runs.monitor.close()
                server.should_exit = True
        threading.Thread(target=closed, daemon=True).start()
        await task


def startup_error(exc):
    if isinstance(exc, sqlite3.Error):
        code = getattr(exc, "sqlite_errorcode", 0) & 255
        if code in (sqlite3.SQLITE_BUSY, sqlite3.SQLITE_LOCKED):
            return "history_locked"
        if code in (sqlite3.SQLITE_CORRUPT, sqlite3.SQLITE_NOTADB):
            return "history_damaged"
        if code == sqlite3.SQLITE_FULL:
            return "storage_full"
    if isinstance(exc, OSError) and exc.errno == errno.ENOSPC:
        return "storage_full"
    if isinstance(exc, (PermissionError, subprocess.SubprocessError)):
        return "history_access"
    if isinstance(exc, ValueError):
        return {"Damaged desktop history": "history_damaged",
                "Unsupported desktop history version": "history_version"}.get(str(exc), "history_access")
    return "history_unavailable"


if __name__ == "__main__":
    try:
        if sys.argv[1:] not in ([], ["--simulate-ai"]):
            sys.exit(2)
        with active():
            asyncio.run(serve(sys.stdin, mock=sys.argv[1:] == ["--simulate-ai"]))
    except (OSError, sqlite3.Error, ValueError, RuntimeError, subprocess.SubprocessError) as exc:
        print("ERR " + startup_error(exc), flush=True)
        sys.exit(2)
