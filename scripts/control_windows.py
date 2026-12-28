"""End-to-end control of the original build. Only entered through the hosted history guard."""
import asyncio
from contextlib import closing, ExitStack
from hashlib import sha256
import importlib.metadata
import json
import os
import re
import sqlite3
import subprocess
import time
import tomllib

from desktop.control_stdio import START, STATUS, STOP, VERSIONS
from desktop.history_share import load
from desktop.quality_store import unpack
from scripts import history_app_server as app
from scripts.history_native import Desktop, Service, active, owned, powershell

ARGS = ["-I", "-B", "-m", "desktop.mcp", "--control"]
REQUEST = dict(request_id="demo-01", preset="loopback")


class Controller(app.Client):
    server = "status-monitor-control"
    tools = {START, STATUS, STOP}


class Window(Desktop):
    confirm = False

    def close_window(self):
        if self.confirm:
            return powershell("-File", "desktop/acceptance-window.ps1", str(self.child.pid),
                              "history", "control-close")
        return super().close_window()

    def capture(self, case, name):
        self.check()
        path = case / (name + ".png")
        assert not path.exists()
        result = powershell("-File", "desktop/acceptance-window.ps1", str(self.child.pid), "capture", str(path))
        assert result.returncode == 0 and path.stat().st_size > 8192
        print("WINDOW", name, sha256(path.read_bytes()).hexdigest(), flush=True)

    def idle(self, stage):
        self.check()
        engine = self.engine
        cpu = sum(engine.cpu_times()[:2])
        start = time.monotonic()
        time.sleep(2)
        self.check()
        print("IDLE", stage, "engine rss KiB", engine.memory_info().rss//1024,
              "threads", engine.num_threads(), "handles", engine.num_handles(),
              "cpu ms", round((sum(engine.cpu_times()[:2])-cpu)*1000),
              "wall ms", round(1000*(time.monotonic()-start)), "desktop+engine 2, TCP listeners 1", flush=True)

    def approve(self, description, version, service):
        assert version in VERSIONS
        label = self.ui("control-pair")
        assert re.fullmatch("[0-9a-f]{12}", label) and "connection " + label in description
        service.check()
        self.check()
        assert service.proc != self.engine and self.engine.ppid() == self.proc.pid
        print("PAIR verified same connection, protocol", version,
              "client -> adapter, separate desktop -> single engine", flush=True)
        self.ui("control-approve")

    def unshared(self):
        with closing(readonly(self.home / "History/network.db")) as db:
            assert load(db) == []

    def evidence(self, stage, count, *, complete=False):
        path = self.home / "Monitoring/series.db"
        with closing(readonly(path)) as db:
            assert db.execute("PRAGMA integrity_check").fetchone() == ("ok",)
            assert db.execute("SELECT count(*) FROM sessions").fetchone() == (count,)
            key, state, spent, start, end, cfg, setup, duration, drain = db.execute(
                "SELECT s.id,s.state,s.spent,s.start,s.end,p.config,t.setup_ms,t.active,t.drain_ms "
                "FROM sessions s JOIN q_profile p USING(id) JOIN q_timing t USING(id) "
                "ORDER BY s.rowid DESC LIMIT 1").fetchone()
            assert state == ("complete" if complete else "stopped")
            assert json.loads(cfg)["rehearsal"] and 0 < duration <= 60 and 0 <= drain
            rows = [r for data, in db.execute("SELECT data FROM q_raw WHERE id=?", (key,)) for r in unpack(data)]
            assert 1 <= spent <= 180 and all(r["role"] in ("gateway", "ref1", "ref2", "host") for r in rows)
            echo = [r for r in rows if r["role"] != "host"]
            duplicates = len(rows)-len({(r["role"], r["slot"]) for r in rows})
            assert not duplicates and spent == len(echo) and all(0 <= r["slot"] < 60 for r in rows)
            assert all(r["status"] == "reply" for r in echo)
            if complete:
                assert abs(duration+setup/1000-60) < .05
            print("WRITE", stage, "sessions", count, state, "echo", spent, "rows", len(rows),
                  "duplicates", duplicates, "extra", spent-len(echo), "setup/active/drain ms",
                  round(setup), round(1000*duration), round(drain),
                  "finished after cutoff", sum(r["ended"] > end for r in echo), flush=True)
            return start, end, sum(r["role"] == "gateway" for r in echo)


def readonly(path):
    return sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)


def refused(spec, root, profile):
    env, work = app.isolated(root, windows_profile=profile)
    child = subprocess.run([spec["command"], *spec["args"]], env=env, cwd=work,
                           input=b"", capture_output=True, timeout=20)
    assert child.returncode == 2 and not child.stdout
    assert child.stderr.strip() == b"status-monitor-mcp control_unavailable"
    print("REFUSED", root.name, "exit 2", flush=True)


def codex(exe, case, config, window, profile):
    client = Controller(exe, case/"codex", config, immediate=True, windows_profile=profile)
    try:
        tools = client.open()
        owned(case/"codex/profile/config.toml")
        description = tools[START]["description"]
        server = Service(client.p.pid, window.runtime, ARGS)
        window.approve(description, description.split()[-1], server)
        started = client.call(START, REQUEST)
        assert started["state"] == "running" and started["duration_seconds"] == 60
        target = {"task_id": started["task_id"]}
        window.ui("control-running")
        window.capture(case, "codex-running")
        assert client.call(STATUS, target)["state"] == "running"
        assert client.call(STOP, target)["state"] == "stopping"
        window.ui("control-stopped")
        assert client.call(STATUS, target)["state"] == "stopped"
        window.capture(case, "codex-stopped")
        window.evidence("codex", 2)
        window.unshared()
        server.check()
        # Close the control adapter through explicit revocation before thread unload.
        window.ui("control-disable")
        assert server.finish() == 0
        client.unsubscribe()
        client.wait_closed(30)
    finally:
        client.close()
    assert client.calls == 4 and client.p.returncode == 0 and not client.diagnostic_lines
    print("F2 CODEX three tools start/status/stop/status, stopped saved, client 0 adapter 0, no turn", flush=True)


async def sdk(stage, case, window, spec, profile, stack=None, evidence=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    assert importlib.metadata.version("mcp") == "2.3.0"
    env, work = app.isolated(case/stage, windows_profile=profile)
    params = StdioServerParameters(**spec, env=env, cwd=str(work))

    async def call(name, args, error=False):
        reply = await session.call_tool(name, args)
        assert reply.is_error == error
        return json.loads(reply.content[0].text)

    print("SDK stage", stage, flush=True)
    with open(os.devnull, "w") as err:
        async with asyncio.timeout(145), stdio_client(params, errlog=err) as (rx, tx), ClientSession(rx, tx) as session:
            intro = await session.initialize()
            tools = {t.name: t for t in (await session.list_tools()).tools}
            server = Service(os.getpid(), window.runtime, spec["args"])
            if stage == "summary":
                assert set(tools) == app.TOOLS
                item, = (await call("list_sessions", {}))["sessions"]
                start, end, replies = evidence
                assert abs(item["start"]-start) < 1 and abs(item["end"]-end) < 1
                summary = await call("get_session_summary", dict(alias=item["alias"]))
                assert summary["rehearsal"] and summary["roles"]["gateway"]["counts"]["reply"] == replies
                print("F7 separate grant list_sessions/get_session_summary, rehearsal, gateway replies", replies, flush=True)
            else:
                assert set(tools) == Controller.tools
                if stage == "first":
                    denied = await call(START, REQUEST, True)
                    assert denied == {"error": "approval_required"}
                    with closing(readonly(window.home / "Monitoring/series.db")) as db:
                        assert db.execute("SELECT count(*) FROM sessions").fetchone() == (0,)
                    refused(spec, case/"second-client", profile)
                window.approve(tools[START].description, intro.protocol_version, server)
                started = await call(START, REQUEST)
                assert started["state"] == "running" and started["duration_seconds"] == 60
                target = dict(task_id=started["task_id"])
                assert (await call(START, REQUEST))["task_id"] == target["task_id"]
                window.ui("control-running")
                status = await call(STATUS, target)
                assert status["state"] == "running"
                print("SDK start/retry/status", stage, status["elapsed_seconds"], flush=True)
                if stage in ("first", "manual"):
                    if stage == "first":
                        window.capture(case, "sdk-running")
                        assert (await call(STOP, target))["state"] == "stopping"
                    else:
                        window.ui("control-manual")
                    window.ui("control-stopped")
                    assert (await call(STATUS, target))["state"] == "stopped"
                    assert (await call(STOP, target))["state"] == "stopped"
                    server.check()
                    print("F2/F3/F4", stage, "stopped and saved, repeated stop idempotent", flush=True)
                elif stage == "revoke":
                    window.ui("control-disable")
                elif stage == "exit":
                    window.confirm = True
                    stack.close()
                else:
                    assert stage == "detach"
    assert server.finish() == 0
    print("SDK 2.3.0 adapter 0", stage, flush=True)


def qualify(parent, desktop, exe, profile):
    assert os.environ["GITHUB_HEAD_REF"] == "codex/026f-mcp-monitor-control"
    assert os.environ["GITHUB_JOB"] == "windows-history-mcp" and not active(desktop.home)
    case = parent/"control"
    case.mkdir()
    window = Window(desktop.app, desktop.home)
    # Preserve the synthetic E.1 stores created by this job. No existing profile passed guard().
    for name in ("History", "Monitoring"):
        original = window.home/name
        saved = window.home/(name+".verified")
        owned(original)
        assert not os.path.lexists(saved) and original.resolve() == original
        original.rename(saved)
        assert not os.path.lexists(original)
    print("CONTROL clean stores, same portable, same standard user, no installed profile", flush=True)
    spec = {"command": str(window.runtime), "args": ARGS}
    refused(spec, case/"desktop-closed", profile)
    with ExitStack() as stack:
        stack.enter_context(window.opened())
        owned(window.home/"Monitoring/series.db", window.home/"History/network.db")
        config = window.ui("control-copy")
        assert tomllib.loads(config) == {"mcp_servers": {Controller.server: spec}}
        refused(spec, case/"disabled", profile)
        window.idle("before")
        window.ui("control-enable")
        window.idle("enabled")
        asyncio.run(sdk("first", case, window, spec, profile))
        window.evidence("SDK", 1)
        window.unshared()
        codex(exe, case, config, window, profile)
        refused(spec, case/"revoked", profile)
        window.idle("off")
        window.ui("control-enable")
        asyncio.run(sdk("manual", case, window, spec, profile))
        window.evidence("manual", 3)
        asyncio.run(sdk("detach", case, window, spec, profile))
        window.ui("control-detached")
        window.capture(case, "independent")
        refused(spec, case/"no-takeover", profile)
        until = time.monotonic()+70
        with closing(readonly(window.home/"Monitoring/series.db")) as db:
            while db.execute("SELECT count(*) FROM sessions WHERE state='running'").fetchone()[0]:
                assert time.monotonic() < until
                time.sleep(.5)
        window.ui("control-complete")
        window.capture(case, "finished")
        evidence = window.evidence("F5 disconnected", 4, complete=True)
        window.unshared()
        window.ui("grant")
        history = tomllib.loads(window.ui("copy"))["mcp_servers"]
        assert history == {app.SERVER: dict(command=str(window.runtime), args=app.ARGS)}
        asyncio.run(sdk("summary", case, window, history[app.SERVER], profile, evidence=evidence))
        window.ui("revoke")
        window.unshared()
        window.ui("control-home")
        asyncio.run(sdk("revoke", case, window, spec, profile))
        window.evidence("F5 revoked", 5)
        window.ui("control-enable")
        asyncio.run(sdk("exit", case, window, spec, profile, stack=stack))
        window.evidence("F5 closed", 6)
    refused(spec, case/"after-exit", profile)
    assert not active(window.home)
