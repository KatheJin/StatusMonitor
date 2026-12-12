"""SDK client used by the disposable Windows runner against the shipped entry point."""
import asyncio
import json
import os
import sys
from pathlib import Path

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


ARGS = ["-I", "-B", "-m", "desktop.mcp"]


async def raw_handshake():
    # Launch outside the installation directory without relying on an inherited
    # LOCALAPPDATA, PATH or Python environment. Use real pipes and no SDK client.
    command = [sys.executable, *ARGS, "--diagnose"]
    proc = await asyncio.create_subprocess_exec(
        *command, cwd=os.environ["TEMP"], env={"SystemRoot": os.environ["SystemRoot"]},
        stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE)
    try:
        async with asyncio.timeout(30):
            hello = dict(jsonrpc="2.0", method="initialize", id=0, params=dict(
                protocolVersion="2025-11-25", capabilities={"roots": {"listChanged": True}},
                clientInfo={"name": "offline-fixture", "version": "1", "title": "日本語"}))
            proc.stdin.write(json.dumps(hello, ensure_ascii=False).encode() + b"\r\n")
            line = await proc.stdout.readline()
            assert line and not line.startswith(b"\xef\xbb\xbf")
            received = json.loads(line)
            assert received["id"] == 0 and received["result"]["protocolVersion"]
            assert "tools" in received["result"]["capabilities"]
            proc.stdin.write(b'{"jsonrpc":"2.0","method":"notifications/initialized"}\n')
            proc.stdin.write(b'{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}\n')
            assert len(json.loads(await proc.stdout.readline())["result"]["tools"]) == 2
            # A single excessive line terminates the stream without logging its content.
            proc.stdin.write(b"x" * 8193 + b"\n")
            extra, err = await proc.communicate()
            assert proc.returncode == 7 and not extra
            assert err.decode().splitlines() == ["status-monitor-mcp " + s for s in (
                "cwd_other", "env_profile_absent", "guard_acquired", "preflight_ok", "first_line_received", "tools_requested", "frame_too_large")]
    finally:
        if proc.returncode is None:
            proc.kill()
            await proc.wait()


async def verify():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise ValueError("Runner required")
    env = {k:os.environ[k] for k in ("SystemRoot","TEMP","TMP","LOCALAPPDATA","USERPROFILE","PATH") if k in os.environ}
    if sys.argv[1:] != ["--predecessor"]:
        await raw_handshake()
    params = StdioServerParameters(command=sys.executable, args=ARGS, env=env, cwd=str(Path(sys.executable).parent))
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert [tool.name for tool in tools] == ["list_network_runs","read_network_run"]
        listed = await session.call_tool("list_network_runs",{})
        rows = json.loads(listed.content[0].text)["runs"]
        assert len({r["run_id"] for r in rows}) == 2
        statuses = {}
        for row in rows:
            async def read(view):
                result = await session.call_tool("read_network_run", {"run_id": row["run_id"], "view": view})
                assert not result.is_error
                report = json.loads(result.content[0].text)
                assert report["root_cause"] == "unknown" and report["run_id"] == row["run_id"]
                return report
            assessment = await read("assessment")
            evidence = (await read("evidence"))["evidence"]
            statuses[row["observer"]] = {e["value"] for e in evidence.values() if e["metric"] == "transfer"}
            assert all(k in evidence for f in assessment["findings"] for k in f["supporting"] + f["contrary"])
        assert statuses.pop("synthetic") == {503, 200}
        assert list(statuses.values()) == [{200}]
        unshared = await session.call_tool("read_network_run",{"run_id":"f"*32,"view":"evidence"})
        assert unshared.is_error
        print("SHARED",flush=True)
        assert await asyncio.to_thread(sys.stdin.readline) == "revoked\n"
        denied = await session.call_tool("list_network_runs",{})
        assert denied.is_error and denied.content[0].text == "sharing_disabled"
        for row in rows:
            denied = await session.call_tool("read_network_run", {"run_id": row["run_id"], "view": "assessment"})
            assert denied.is_error and denied.content[0].text == "sharing_disabled"
        print("REVOKED",flush=True)


if __name__ == "__main__":
    asyncio.run(verify())
