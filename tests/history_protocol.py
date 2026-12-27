"""Optional MCP SDK interoperability. Run explicitly with an existing local SDK."""
import asyncio
from contextlib import asynccontextmanager, closing
import json
from pathlib import Path
import sqlite3
import sys
import tempfile
import time

HERE = Path(__file__).resolve().parent
sys.path[:0] = [str(HERE.parent), str(HERE)]
from desktop.history_read import Archive, Budget, Unavailable
from desktop.history_share import Store, manage
from desktop.history_stdio import serve_history
from test_history_share import Owner, EPOCH, key


def child(directory, slow):
    assert (directory / "synthetic").read_text() == "temporary fixture"

    class ObservedStore(Store):
        def read(self, name, args, budget=None):
            if slow and name == "get_session_summary":
                control = directory / "control"
                behavior = control.read_text()
                if behavior == "expire":
                    budget = Budget(deadline=0)
                else:
                    (directory / "entered").touch()
                    stop = time.monotonic() + 2
                    while time.monotonic() < stop:
                        if budget and budget.cancelled():
                            (directory / ("cancelled-" + behavior)).touch()
                            raise Unavailable("cancelled")
                        time.sleep(.005)
            return super().read(name, args, budget)

    store = ObservedStore(directory/"network.db", Archive(directory/"series.db"))
    return serve_history(store, sys.stdin.buffer, sys.stdout.buffer)


@asynccontextmanager
async def client(directory, slow=False):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client
    args = ["-I", "-B", str(Path(__file__).resolve()), "--child", str(directory), str(int(slow))]
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        handshake = await session.initialize()
        assert handshake.server_info.name == "Status Monitor History"
        assert handshake.protocol_version in ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
        yield session


async def call(s, name, args, error=None):
    result = await s.call_tool(name, args)
    text = result.content[0].text
    assert result.is_error == bool(error)
    assert key(1) not in text and "PRIVATE_LABEL" not in text
    if error:
        assert text == error, (text, error)
        return
    return json.loads(text)


async def wait_for_marker(marker):
    async with asyncio.timeout(1.5):
        while not marker.exists():
            await asyncio.sleep(.01)


async def test_sdk():
    from mcp import MCPError
    from mcp_types import REQUEST_TIMEOUT
    with tempfile.TemporaryDirectory() as temp:
        directory = Path(temp).resolve()
        (directory / "synthetic").write_text("temporary fixture")
        owner = Owner(directory)
        x = owner.grant(compare=True)
        y = owner.grant(key=key(2), start=EPOCH+1500, end=EPOCH+1620, compare=True)
        args = dict(alias=x)
        before = owner.monitor.path.read_bytes()
        async with client(directory) as session:
            tools = (await session.list_tools()).tools
            assert len(tools) == 6 and all(t.annotations.read_only_hint for t in tools)
            assert len((await call(session, "list_sessions", {}))["sessions"]) == 2
            page = await call(session, "get_monitoring_history", args)
            assert page["scanned"] == [0,480] and not page["complete"]
            next_args = dict(args, cursor=page["next"])
            assert (await call(session, "get_monitoring_history", next_args))["scanned"] == [480,960]
            assert (await call(session, "get_incidents", args))["pair"]["rounds"] == 4
            assert (await call(session, "compare_sessions", dict(alias=y,reference=x)))["matched"]
            assert not (await call(session, "get_baseline", dict(alias=y,references=[x])))["validDays"]
            a,b = await asyncio.gather(*(call(session, "get_session_summary", args) for _ in range(2)))
            assert a == b and a["roles"]["ref1"]["valid"] == 600
            await call(session, "get_session_summary", dict(alias="s0"), "authorization_unavailable")
            await call(session, "get_session_summary", dict(args,sql="not allowed"), "invalid")
            await call(session, "read_network_run", {}, "unknown_tool")
            with closing(sqlite3.connect(owner.monitor.path)) as db:
                db.execute("BEGIN EXCLUSIVE")
                await call(session, "get_session_summary", args, "archive_busy")
            manage(owner, "historyRevoke", {})
            await call(session, "get_monitoring_history", next_args, "authorization_unavailable")
            new = owner.grant()
            await call(session, "get_monitoring_history", dict(next_args,alias=new), "stale_cursor")
            await call(session, "get_session_summary", args, "authorization_unavailable")
            args = dict(alias=new)
            await call(session, "get_session_summary", args)
        print("SDK handshake, six tools, paging, concurrent calls, errors and regrant passed", flush=True)
        async with client(directory) as session:
            for _ in range(60):
                await call(session, "list_sessions", {})
            await call(session, "list_sessions", {}, "rate_limited")
        print("SDK rate limit passed", flush=True)
        async with client(directory, True) as session:
            (directory/"control").write_text("expire")
            await call(session, "get_session_summary", args, "read_timeout")
            (directory/"control").write_text("hold")
            pending = asyncio.create_task(session.call_tool("get_session_summary", args))
            await wait_for_marker(directory/"entered")
            pending.cancel()
            try:
                await pending
            except asyncio.CancelledError:
                pass
            else:
                raise AssertionError("request did not cancel")
            await wait_for_marker(directory/"cancelled-hold")
            (directory/"control").write_text("timeout")
            try:
                await session.call_tool("get_session_summary", args, read_timeout_seconds=.25)
            except MCPError as exc:
                assert exc.code == REQUEST_TIMEOUT
            else:
                raise AssertionError("client read did not time out")
            await wait_for_marker(directory/"cancelled-timeout")
            assert (await call(session, "list_sessions", {}))["sessions"]
        print("SDK forced deadline, client timeout, cancellation observed on server and recovery passed", flush=True)
        assert owner.monitor.path.read_bytes() == before


if __name__ == "__main__":
    if sys.argv[1:2] == ["--child"]:
        sys.exit(child(Path(sys.argv[2]), bool(int(sys.argv[3]))))
    asyncio.run(test_sdk())
