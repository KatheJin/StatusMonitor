import type { NativeResult } from "./desktopData";

const base = ["-I", "-B", "-m", "desktop.mcp"];

function validPath(path: string) {
  if (!/^[a-z]:\\/i.test(path) || !/\\runtime\\python\.exe$/i.test(path)) return false;
  return path.slice(3).split("\\").every(part =>
    part.length > 0 && !/[. ]$/.test(part) &&
    !/[<>:"/|?*\x00-\x1f\x7f-\x9f\ud800-\udfff]/u.test(part) &&
    !/^(?:con|prn|aux|nul|com[1-9]|lpt[1-9])(?:\.|$)/i.test(part)
  );
}

export function historyConfig(client: NativeResult["client"]) {
  if (!client || typeof client.command !== "string" || !validPath(client.command)
      || !Array.isArray(client.args) || client.args.length !== base.length
      || !base.every((arg, i) => client.args[i] === arg)) return;
  const spec = { command: client.command, args: [...base, "--history"] };
  return {
    toml: [
      "[mcp_servers.status-monitor-history]",
      "command = " + JSON.stringify(spec.command),
      "args = " + JSON.stringify(spec.args),
    ].join("\n"),
    json: [
      '{"mcpServers": {',
      '  "status-monitor-history": {',
      '    "command": ' + JSON.stringify(spec.command) + ",",
      '    "args": ' + JSON.stringify(spec.args),
      '  }',
      '}}',
    ].join("\n"),
  };
}
