import { expect, test } from "vitest";
import { historyConfig, controlConfig } from "./historyConfig";

const client = { command: "C:\\测试 監視\\runtime\\python.exe", args: ["-I", "-B", "-m", "desktop.mcp"] };

test("history presets preserve the native report descriptor across renders", () => {
  const first = historyConfig(client)!;
  expect(historyConfig(client)).toEqual(first);
  expect(client.args).toHaveLength(4);
  expect(first.toml.split("\n")[0]).toBe("[mcp_servers.status-monitor-history]");
  expect(JSON.parse(first.json)).toEqual({
    mcpServers: { "status-monitor-history": { command: client.command, args: [...client.args, "--history"] } },
  });
});

test("control config carries only an invocation, never a grant", () => {
  const config = controlConfig(client)!;
  expect(JSON.parse(config.json)).toEqual({
    mcpServers: { "status-monitor-control": { command: client.command, args: [...client.args, "--control"] } },
  });
  expect(config.toml.split("\n")).toEqual(["[mcp_servers.status-monitor-control]",
    "command = " + JSON.stringify(client.command), "args = " + JSON.stringify([...client.args, "--control"])]);
  expect(controlConfig({...client, args:[...client.args,"--history"]})).toBeUndefined();
  expect(controlConfig({...client, command:"python.exe"})).toBeUndefined();
});

test("missing and altered native descriptors do not produce runnable examples", () => {
  expect(historyConfig(undefined)).toBeUndefined();
  for (const args of [[], ["-B", "-I", "-m", "desktop.mcp"], client.args.slice(1),
    [...client.args, "--history"], [...client.args, "--diagnose"], [...client.args, "--check"]])
    expect(historyConfig({ ...client, args })).toBeUndefined();
  for (const command of ["", "runtime\\python.exe", "\\\\server\\runtime\\python.exe",
    "C:\\Tools\\python.exe", "C:\\runtime\\cmd.exe", "C:\\a\\..\\runtime\\python.exe",
    "C:\\mixed/path\\runtime\\python.exe",
    ...["\r", "\n", "\t", "\x00", "\x1b", "\x7f", "\u009f", "\ud800", "NUL", "a:b", 'a"'].map(
      s => "D:\\" + s + "\\runtime\\python.exe")])
    expect(historyConfig({ ...client, command })).toBeUndefined();
});
