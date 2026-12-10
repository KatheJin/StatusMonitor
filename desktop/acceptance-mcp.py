"""SDK client used by the disposable Windows runner against the shipped entry point."""
import asyncio
import json
import os
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


async def verify():
    if os.environ.get("GITHUB_ACTIONS") != "true":
        raise ValueError("Runner required")
    env = {k:os.environ[k] for k in ("SystemRoot","TEMP","TMP","LOCALAPPDATA","USERPROFILE","PATH") if k in os.environ}
    params = StdioServerParameters(command=sys.executable,args=["-I","-B","-m","desktop.mcp"],env=env)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        tools = (await session.list_tools()).tools
        assert [tool.name for tool in tools] == ["list_network_runs","read_network_run"]
        listed = await session.call_tool("list_network_runs",{})
        rows = json.loads(listed.content[0].text)["runs"]
        assert len(rows) == 1
        reading = await session.call_tool("read_network_run",{"run_id":rows[0]["run_id"],"view":"assessment"})
        assert not reading.is_error and json.loads(reading.content[0].text)["root_cause"] == "unknown"
        unshared = await session.call_tool("read_network_run",{"run_id":"f"*32,"view":"evidence"})
        assert unshared.is_error
        print("SHARED",flush=True)
        assert await asyncio.to_thread(sys.stdin.readline) == "revoked\n"
        denied = await session.call_tool("list_network_runs",{})
        assert denied.is_error and denied.content[0].text == "sharing_disabled"
        print("REVOKED",flush=True)


if __name__ == "__main__":
    asyncio.run(verify())
