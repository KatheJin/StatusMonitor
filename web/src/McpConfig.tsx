import { useRef, useState } from "react";

type Client = { command: string; args: string[] };
type Translate = (key: string) => string;

export function Snippet({ name, value, t }: { name: string; value: string; t: Translate }) {
  const area = useRef<HTMLTextAreaElement>(null);
  const [message, setMessage] = useState("");
  async function copy() {
    try {
      await navigator.clipboard.writeText(value);
      setMessage("copiedConfig");
    } catch {
      area.current?.focus();
      area.current?.select();
      setMessage("manualCopy");
    }
  }
  return <div>
    <label>{name}
      <textarea ref={area} readOnly spellCheck={false} value={value}
        rows={Math.min(8, value.split("\n").length + 1)} style={{ width: "100%", display: "block" }} />
    </label>
    <button type="button" aria-label={t("copyConfig") + " " + name} onClick={copy}>{t("copyConfig")}</button> <small role="status">{message && t(message)}</small>
  </div>;
}

export function McpConfig({ client, t }: { client: Client; t: Translate }) {
  const { command, args } = client;
  const toml = [
    "[mcp_servers.status-monitor]",
    "command = " + JSON.stringify(command),
    "args = " + JSON.stringify(args),
    "cwd = " + JSON.stringify(command.slice(0, command.lastIndexOf("\\"))),
    "startup_timeout_sec = 30",
  ].join("\n");
  const check = "& '" + command.replaceAll("'", "''") + "' -I -B -m desktop.mcp --check";
  return <>
    <p>{t("mcpSteps")}</p>
    <Snippet name="Codex · config.toml" value={toml} t={t} />
    <Snippet name="MCP · JSON" value={JSON.stringify({ mcpServers: { "status-monitor": client } }, null, 2)} t={t} />
    <p>{t("mcpCheck")}</p>
    <Snippet name="PowerShell" value={check} t={t} />
    <p>{t("mcpFailure")}</p>
  </>;
}
