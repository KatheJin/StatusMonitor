"""Explicit optional-SDK suite. Run with python -m pytest -s tests/mcp_protocol.py."""
import asyncio
from contextlib import asynccontextmanager, closing
from hashlib import sha256
import json
import sqlite3
import subprocess
import sys
from time import monotonic

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from test_network_share import archive, KEY, HIDDEN, SECRET_TEXT


def command(directory):
    return ["-B", "-m", "dashboard.network_mcp", "--history-dir", str(directory), "--run", KEY, "--run", "f" * 32]


@asynccontextmanager
async def client(args):
    params = StdioServerParameters(command=sys.executable, args=args)
    async with stdio_client(params) as (rx, tx), ClientSession(rx, tx) as session:
        await session.initialize()
        yield session


def test_sdk_stdio_tools_and_disclosure(archive):
    before = sha256(archive.read_bytes()).digest()

    async def exercise():
        async with client(command(archive.parent)) as session:
            tools = (await session.list_tools()).tools
            assert [t.name for t in tools] == ["list_network_runs", "read_network_run"]
            assert all(t.annotations.read_only_hint for t in tools)
            async def call(name, args, error=None):
                result = await session.call_tool(name, args)
                assert bool(result.is_error) == bool(error)
                text = result.content[0].text
                assert SECRET_TEXT not in text and "192.0.2.71" not in text
                if error:
                    assert text == error
                    return
                return json.loads(text)
            listed = await call("list_network_runs", {"limit": 1})
            assert [r["run_id"] for r in listed["runs"]] == [KEY]
            views = {}
            for view in ("assessment", "evidence", "advice"):
                views[view] = await call("read_network_run", {"run_id": KEY, "view": view})
            finding, = views["assessment"]["findings"]
            fact = views["evidence"]["evidence"][finding["supporting"][0]]
            print(json.dumps({"tools": [t.name for t in tools], "shared": len(listed["runs"]),
                              "summary": views["assessment"]["summary"], "rule": finding["rule"],
                              "observed": fact, "check": views["advice"]["checks"][0]["options"][0]["check"],
                              "root_cause": views["assessment"]["root_cause"]}, sort_keys=True))
            assert fact["value"] == 503 and views["assessment"]["root_cause"] == "unknown"
            for invalid in ({"limit": 9}, {"limit": True}, {"path": "../archive"}, {"extra": "x" * 512}):
                await call("list_network_runs", invalid, "invalid_arguments")
            for key, code in ((HIDDEN, "run_unavailable"), ("f"*32, "run_unavailable"),
                              ("../network.db", "invalid_arguments"), ("x"*100, "invalid_arguments")):
                await call("read_network_run", {"run_id": key, "view": "evidence"}, code)
            await call("network_start", {}, "unknown_tool")
            with closing(sqlite3.connect(archive)) as lock:
                lock.execute("BEGIN EXCLUSIVE")
                await call("list_network_runs", {}, "archive_busy")
            assert (await call("list_network_runs", {}))["runs"]
        assert sha256(archive.read_bytes()).digest() == before

    asyncio.run(exercise())
    # Separate oversized stored row. No source bytes may be reflected on failure.
    with closing(sqlite3.connect(archive)) as db:
        db.execute("UPDATE runs SET evidence=? WHERE id=?", (json.dumps({"x": "z"*140000}), KEY))
        db.commit()

    async def oversized():
        async with client(command(archive.parent)) as session:
            r = await session.call_tool("read_network_run", {"run_id":KEY, "view":"evidence"})
            assert r.is_error and r.content[0].text == "result_too_large"
    asyncio.run(oversized())
    # A small valid archive row expands into many localized checks above the actual output cap.
    from test_network_assessment import example
    raw = example(5)["evidence"]
    raw["route"] = {"physical_adapter": "adapter"}
    raw["resources"]["observations"] = [{"code":"link_down", "scope":"adapter"}] * 64
    with closing(sqlite3.connect(archive)) as db:
        db.execute("UPDATE runs SET evidence=? WHERE id=?", (json.dumps(raw), KEY))
        db.commit()
    async def oversized_advice():
        async with client(command(archive.parent)) as session:
            result = await session.call_tool("read_network_run", {"run_id": KEY, "view": "advice"})
            assert result.is_error and result.content[0].text == "result_too_large"
    asyncio.run(oversized_advice())
    archive.rename(archive.with_suffix(".released"))


def test_sdk_deadline_recovers_and_eof_exits(archive):
    # A slow local reader in this fixture exercises the actual stdio deadline, with no live resources.
    code = """from dashboard import network_mcp as m
original = m.SharedHistory.read
def slow(self, name, args, stop, deadline):
    if args.get('limit') == 1:
        stop.wait(2)
    return original(self, name, args, stop, deadline)
m.SharedHistory.read = slow
m.SECONDS = 0.25
m.main()
"""
    async def exercise():
        args = ["-B", "-c", code, *command(archive.parent)[3:]]
        async with client(args) as session:
            start = monotonic()
            result = await session.call_tool("list_network_runs", {"limit": 1})
            assert result.is_error and result.content[0].text == "read_timeout" and monotonic() - start < 2
            for _ in range(20):
                result = await session.call_tool("list_network_runs", {})
                if not result.is_error:
                    break
                assert result.content[0].text == "reader_busy"
                await asyncio.sleep(0.05)
            assert not result.is_error
    asyncio.run(exercise())
    for data in (b"", b"x" * 8193 + b"\n"):
        child = subprocess.run([sys.executable, *command(archive.parent)], input=data, capture_output=True, timeout=15)
        assert child.returncode == 0 and child.stdout == b""
