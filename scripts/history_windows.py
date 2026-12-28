"""Hosted-only native desktop to stdio acceptance. Never run against an installed profile."""
import asyncio
from contextlib import closing
import importlib.metadata
import json
import os
from pathlib import Path
import sqlite3
import subprocess
import time
import tomllib
import traceback

from desktop.history_share import load
from scripts.history_app_server import Client, ARGS, SERVER, TOOLS, VERSION, isolated
from scripts.history_case import after_regrant, after_revoke, grants, read_windows, seed
from scripts.history_native import (
    Desktop, Service, check_tasks, extract, fingerprint, guard, owned, snapshot, verify_tree,
)

URL = ("https://github.com/openai/codex/releases/download/rust-v0.180.0-alpha.5.1/"
       "codex-x86_64-pc-windows-msvc.exe")
DIGEST = "0b53216fc02efdb798c4fb386ed67521fac391196b29a6e8d2eaef70151de486"


def download(case):
    exe = case / "codex.exe"
    assert not exe.exists()
    print("Fetching official release", VERSION, flush=True)
    curl = Path(os.environ["SystemRoot"]) / "System32/curl.exe"
    subprocess.run([curl, "-q", "--proto", "=https", "--proto-redir", "=https", "--fail", "--silent",
                    "--location", "--max-time", "240", "--output", exe, URL],
                   check=True, capture_output=True, timeout=250)
    assert fingerprint(exe) == DIGEST
    print("CODEX verified", DIGEST, flush=True)
    return exe


def preflight(spec, folder, windows_profile, *, enabled=False):
    env, work = isolated(folder, windows_profile=windows_profile)
    result = subprocess.run([spec["command"], *spec["args"]], input=b"", env=env, cwd=work,
                            capture_output=True, timeout=25)
    print("PREFLIGHT", "granted" if enabled else "revoked", "exit", result.returncode,
          "stdout bytes", len(result.stdout), flush=True)
    assert not result.stdout
    if enabled:
        assert result.returncode == 0 and not result.stderr
    else:
        assert result.returncode == 2 and result.stderr.strip() == b"status-monitor-mcp sharing_disabled"
        print("RECONNECT refused before handshake, sharing_disabled 2", flush=True)


async def sdk(spec, folder, origin, *, windows_profile=None):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    env, work = isolated(folder, windows_profile=windows_profile)
    assert importlib.metadata.version("mcp") == "2.3.0"
    params = StdioServerParameters(**spec, env=env, cwd=str(work))
    start = time.perf_counter()
    with open(os.devnull, "w") as err:
        async with asyncio.timeout(60):
            async with stdio_client(params, errlog=err) as (rx, tx), ClientSession(rx, tx) as session:
                await session.initialize()
                print("SDK handshake complete", flush=True)
                tools = (await session.list_tools()).tools
                assert {t.name for t in tools} == TOOLS and all(t.annotations.read_only_hint for t in tools)
                server = Service(os.getpid(), Path(spec["command"]))
                result = await session.call_tool("list_sessions", {})
                assert not result.is_error
                ids = grants(json.loads(result.content[0].text)["sessions"], origin, both=True)
                summary = await session.call_tool("get_session_summary", dict(alias=ids[origin]))
                assert not summary.is_error
                row = json.loads(summary.content[0].text)
                assert row["roles"]["gateway"]["counts"]["reply"] == 58
                last = time.perf_counter()
    assert server.finish() == 0
    print("SDK 2.3.0 six tools, two reads, clean return 0, service 0, last/exit ms",
          round(1000*(last-start)), round(1000*(server.when-start)), flush=True)


def codex(exe, case, config, spec, origin, desktop, *, windows_profile=None):
    session = Client(exe, case / "client", config, windows_profile=windows_profile)
    times = session.times
    try:
        session.open()
        owned(case / "client/profile/config.toml")
        server = Service(session.p.pid, desktop.runtime)
        print("CODEX six tools, verified package child, delay", session.delay, flush=True)
        old, bookmark = read_windows(session.call, origin)
        times["before_revoke"] = time.perf_counter()
        print("READ 96/120, gateway 58/60, references 19/30 each, paired 11/11, "
              "span 20, nominal 22, outage unknown, comparison +2 ms, insufficient baseline", flush=True)
        desktop.ui("revoke")
        times["revoke_observed"] = time.perf_counter()
        after_revoke(session.call, old, bookmark)
        times["denied"] = time.perf_counter()
        server.check()
        preflight(spec, case / "disabled", windows_profile)
        desktop.ui("grant")
        after_regrant(session.call, origin, old, bookmark)
        times["last_read"] = time.perf_counter()
        server.check()
        print("REVOKE same service, empty list, old alias and cursor denied, new grant only", flush=True)
        session.unsubscribe()
        times["thread_closed"] = session.wait_closed(90)
        code = server.finish()
        times["service_exit"] = server.when
    finally:
        session.close()
    times["stdout_eof"] = session.inbox.eof
    print("SHUTDOWN", json.dumps({k: round(1000*(v-times["launch"]), 2) for k, v in times.items()}),
          "calls", session.calls, "client", session.p.returncode, "service", code,
          "timeouts 0 driver terminations 0 diagnostic lines", session.diagnostic_lines, flush=True)
    assert times["unsubscribe_sent"] <= times["thread_closed"] < times["stdin_close"]
    assert times["unsubscribe_sent"] <= server.when < times["stdin_close"]
    # Separate process reclamation from graceful EOF. Only the pinned, independently
    # reproduced Windows unload signature is a compatibility observation.
    if code == 1:
        assert session.diagnostic_lines == 0 and server.when >= times["thread_closed"] - .1
        assert abs(times["thread_closed"] - times["unsubscribe_sent"] - session.delay) < 10
        assert abs(server.when - times["thread_closed"]) < 2
        print("::warning::Non-graceful MCP exit 1 near Codex thread unload. "
              "Termination mechanism unproven. This is not a clean EOF.", flush=True)
    else:
        assert code == 0
    desktop.check()
    desktop.ui("settings-revoke")
    preflight(spec, case / "final", windows_profile)
    desktop.check()
    print("COEXIST desktop still active after client exit, final revoke effective", flush=True)


def main():
    case, home = guard()
    # Only here, after verifying a fresh account store, retain the runner's Windows
    # profile for Known Folder resolution. Never point a test at an existing archive.
    windows_profile = Path(os.environ["USERPROFILE"])
    check_tasks()
    app, manifest = extract(case)
    desktop = Desktop(app, home)
    # Fetch once, before starting any grant clock. A fetch failure still permits SDK evidence.
    try:
        exe = download(case)
    except (OSError, subprocess.SubprocessError, AssertionError) as exc:
        print("CODEX acquisition failed", type(exc).__name__, flush=True)
        exe = None
    path = home / "Monitoring/series.db"
    report = home / "History/network.db"
    # The original app creates private folders and ACLs itself, even for this blank profile.
    with desktop.opened():
        owned(home, path, report)
    reports = snapshot(report, reports=True)
    origin = int(time.time()//60)*60-180
    print("MAP UTC t=floor(now/60)*60-180", origin,
          "unshared [-1200,-1080), cursor [-1080,-60), A [0,60)", flush=True)
    seed(path, origin, recent=False)
    initial = snapshot(path)
    with desktop.opened():
        desktop.ui("cancel")
        with closing(sqlite3.connect(report.as_uri()+"?mode=ro", uri=True)) as db:
            assert load(db) == []
        desktop.ui("confirm")
    assert initial == snapshot(path)
    seed(path, origin, recent=True)
    before = snapshot(path)
    with desktop.opened():
        desktop.ui("grant")
        config = desktop.ui("copy")
        parsed = tomllib.loads(config)
        assert parsed == {"mcp_servers": {SERVER: {"command": str(desktop.runtime), "args": ARGS}}}
        spec = parsed["mcp_servers"][SERVER]
        print("COPY native clipboard TOML verified, exact command and five arguments", flush=True)
        preflight(spec, case / "enabled", windows_profile, enabled=True)
        asyncio.run(sdk(spec, case / "sdk", origin, windows_profile=windows_profile))
        desktop.check()
        # The paid model API is never involved. No turn, sign-in or user configuration.
        if exe is None:
            desktop.ui("revoke")
            preflight(spec, case / "disabled", windows_profile)
            raise RuntimeError("official client unavailable")
        codex(exe, case, config, spec, origin, desktop, windows_profile=windows_profile)
    with desktop.opened():
        desktop.ui("review")
    assert snapshot(path) == before and snapshot(report, reports=True) == reports
    verify_tree(app, manifest)
    check_tasks()
    print("FINAL native evidence reopened, recording rows and report shares unchanged, "
          "package intact, no product tasks", flush=True)
    if os.environ["GITHUB_HEAD_REF"] == "codex/026f-mcp-monitor-control":
        from scripts.control_windows import qualify
        qualify(case, desktop, exe, windows_profile)
        verify_tree(app, manifest)
        check_tasks()
        print("CONTROL FINAL unchanged package, no product tasks or active holders", flush=True)


def failure_locations(exc):
    frames = [(Path(f.filename).stem, f.lineno) for f in traceback.extract_tb(exc.__traceback__)
              if Path(f.filename).name.startswith(("history_", "control_", "client_contract"))]
    print("FAILED", type(exc).__name__, frames, flush=True)
    if isinstance(exc, BaseExceptionGroup):
        for inner in exc.exceptions:
            failure_locations(inner)


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Emit only test locations and error categories, never stdout, argv or profile data.
        failure_locations(exc)
        raise SystemExit(1) from None
