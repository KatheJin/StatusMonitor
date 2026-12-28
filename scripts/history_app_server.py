"""Model-free controller for a disposable, credential-free Codex app-server."""
from collections import Counter
import json
import os
from pathlib import Path
import subprocess
import threading
import time
import tomllib

SERVER = "status-monitor-history"
ARGS = ["-I", "-B", "-m", "desktop.mcp", "--history"]
VERSION = "codex-cli 0.180.0-alpha.5.1"
TOOLS = {"list_sessions", "get_monitoring_history", "get_session_summary",
         "get_incidents", "compare_sessions", "get_baseline"}
FEATURES = """apps plugins remote_plugin plugin_sharing hooks daemon_auto_start daemon_updates
browser_use in_app_browser in_app_updates computer_use skill_mcp_dependency_install
external_agent_memory_import shell_snapshot workspace_dependencies statsig_gates
model_catalog_lookup api_key_model_discovery mcp_connection_sharing system_proxy_fallback
analytics_plan_history in_app_local_automation""".split()
OFFLINE = """
cli_auth_credentials_store = "ephemeral"
mcp_oauth_credentials_store = "file"
check_for_update_on_startup = false
web_search = "disabled"
openai_base_url = "file:///offline"
chatgpt_base_url = "file:///offline"
[analytics]
enabled = false
[feedback]
enabled = false
[otel]
exporter = "none"
trace_exporter = "none"
[features]
""" + "".join(f"{key} = false\n" for key in FEATURES)


def isolated(root, *, windows_profile=None):
    root.mkdir()
    for sub in ("home", "profile", "tmp", "empty", "local", "roaming"):
        (root / sub).mkdir()
    system = os.environ["SystemRoot"]
    home = str(root / "home")
    env = dict(HOME=home, USERPROFILE=home, LOCALAPPDATA=str(root / "local"), APPDATA=str(root / "roaming"),
               CODEX_HOME=str(root / "profile"), TEMP=str(root / "tmp"), TMP=str(root / "tmp"),
               PATH=system+"\\System32", SystemRoot=system, WINDIR=system, NO_COLOR="1",
               OTEL_SDK_DISABLED="true", DO_NOT_TRACK="1", GIT_CONFIG_NOSYSTEM="1",
               GIT_CONFIG_GLOBAL="NUL", GIT_TERMINAL_PROMPT="0")
    if windows_profile is not None:
        # Only the disposable runner supplies its OS profile. SHGetFolderPathW uses
        # USERPROFILE even when LOCALAPPDATA is set. Keep both client homes blank.
        env["USERPROFILE"] = str(windows_profile)
    return env, root / "empty"


class Inbox:
    """A single reader owns stdout. Consumers never drain one another's events."""

    def __init__(self):
        self.condition = threading.Condition()
        self.replies = {}
        self.closed = {}
        self.eof = None
        self.failure = None
        self.notices = Counter()

    def accept(self, msg, stamp):
        with self.condition:
            if "id" in msg:
                key = msg["id"]
                if "method" in msg or key in self.replies:
                    self.failure = "unexpected_request_or_duplicate"
                else:
                    self.replies[key] = msg, stamp
            else:
                method = msg.get("method")
                self.notices[method] += 1
                params = msg.get("params", {})
                if method == "thread/closed":
                    self.closed.setdefault(params["threadId"], stamp)
                if method == "mcpServer/startupStatus/updated" and params.get("status") == "failed":
                    self.failure = "mcp_startup"
            self.condition.notify_all()

    def finish(self, stamp, error=None):
        with self.condition:
            self.eof = stamp
            if error:
                self.failure = error
            self.condition.notify_all()

    def read(self, stream):
        try:
            for line in stream:
                self.accept(json.loads(line), time.perf_counter())
        except Exception:
            self.finish(time.perf_counter(), "invalid_output")
        else:
            self.finish(time.perf_counter())

    def get(self, table, key, seconds):
        with self.condition:
            self.condition.wait_for(
                lambda: key in table or self.eof is not None or self.failure, timeout=seconds)
            if self.failure:
                raise RuntimeError(self.failure)
            if key in table:
                return table[key]
            if self.eof is not None:
                raise EOFError("app_server_eof")
            raise TimeoutError("notification" if table is self.closed else "reply")


class Client:
    server = SERVER
    tools = TOOLS

    def __init__(self, exe, folder, config, *, immediate=False, windows_profile=None):
        env, work = isolated(folder, windows_profile=windows_profile)
        assert __debug__ and exe.is_absolute()
        version = subprocess.check_output([exe, "--version"], env=env, cwd=work,
                                          stderr=subprocess.DEVNULL, timeout=15)
        assert version.decode().strip() == VERSION
        prefix = "thread_unload_delay_secs = 0\n" if immediate else ""
        data = prefix + OFFLINE + config + "\n"
        assert set(tomllib.loads(data)["mcp_servers"]) == {self.server}
        (folder / "profile/config.toml").write_bytes(data.encode("utf8"))
        self.delay = 0 if immediate else 60
        self.inbox = Inbox()
        self.calls = self.index = self.diagnostic_lines = 0
        self.times = {"launch": time.perf_counter()}
        self.p = subprocess.Popen([exe, "app-server", "--stdio", "--strict-config"],
                                  stdin=-1, stdout=-1, stderr=-1, cwd=work, env=env)
        self.reader = threading.Thread(target=self.inbox.read, args=(self.p.stdout,), daemon=True)
        self.reader.start()
        threading.Thread(target=self.drain, daemon=True).start()

    def drain(self):
        for _ in self.p.stderr:
            self.diagnostic_lines += 1

    def send(self, method, params, notify=False, timeout=40):
        if method not in {"initialize", "initialized", "config/read", "thread/start",
                          "mcpServerStatus/list", "mcpServer/tool/call", "thread/unsubscribe"}:
            raise ValueError("unsupported method")
        self.index += 1
        key = self.index
        request = dict(method=method, params=params)
        if not notify:
            request["id"] = key
        self.p.stdin.write(json.dumps(request).encode() + b"\n")
        self.p.stdin.flush()
        if notify:
            return
        msg, stamp = self.inbox.get(self.inbox.replies, key, timeout)
        with self.inbox.condition:
            del self.inbox.replies[key]
        self.times[method] = stamp
        if "error" in msg:
            raise RuntimeError(method, msg["error"]["code"])
        return msg["result"]

    def open(self, tools=None):
        self.send("initialize", dict(clientInfo=dict(name="history_test", version="1.0"),
                                     capabilities={"experimentalApi": True}))
        self.send("initialized", {}, True)
        config = self.send("config/read", {"includeLayers": True})
        actual = config["config"].get("thread_unload_delay_secs")
        layers = [item["config"]["thread_unload_delay_secs"] for item in config.get("layers") or []
                  if "thread_unload_delay_secs" in item.get("config", {})]
        self.configured = actual if actual is not None else next(iter(layers), None)
        assert (60 if self.configured is None else self.configured) == self.delay
        thread = self.send("thread/start", dict(ephemeral=True, sandbox="read-only"))
        self.tid = thread["thread"]["id"]
        for _ in range(48):
            result = self.send("mcpServerStatus/list", dict(threadId=self.tid, serverName=self.server))
            if result["data"] and result["data"][0]["tools"]:
                break
            time.sleep(.25)
        server, = result["data"]
        assert server["name"] == self.server and not server.get("httpUrl") and not server.get("pluginId")
        assert set(server["tools"]) == (self.tools if tools is None else tools)
        return server["tools"]

    def call(self, name, args, error=None):
        assert name in self.tools
        raw = self.send("mcpServer/tool/call", dict(threadId=self.tid, server=self.server,
                                                    tool=name, arguments=args))
        self.calls += 1
        item, = raw["content"]
        text = item["text"]
        assert item["type"] == "text" and len(text) <= 16384
        assert bool(raw.get("isError")) == bool(error)
        if error:
            assert text == error
        else:
            return json.loads(text)

    def unsubscribe(self):
        self.times["unsubscribe_sent"] = time.perf_counter()
        response = self.send("thread/unsubscribe", {"threadId": self.tid}, timeout=15)
        assert response["status"] == "unsubscribed"

    def wait_closed(self, seconds):
        return self.inbox.get(self.inbox.closed, self.tid, seconds)

    def close(self):
        self.times["stdin_close"] = time.perf_counter()
        self.p.stdin.close()
        try:
            self.p.wait(20)
        except subprocess.TimeoutExpired:
            self.p.terminate()
            self.p.wait(10)
            raise
        self.times["client_exit"] = time.perf_counter()
        self.reader.join(5)
        assert self.p.returncode == 0 and not self.reader.is_alive() and not self.inbox.failure
        assert self.inbox.eof is not None
