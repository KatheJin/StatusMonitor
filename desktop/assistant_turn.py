"""An explicit, transient handoff to the signed-in official Windows Codex client."""
import json
import os
from pathlib import Path
import re
import subprocess
from threading import Event, Thread, Timer

from desktop.assistant_config import SERVER

HIDDEN = getattr(subprocess, "CREATE_NO_WINDOW", 0)
READS = ("find_sessions", "list_sessions", "get_session_summary", "get_incidents",
         "get_monitoring_history", "get_baseline", "compare_sessions")
DISABLED = ("shell_tool", "unified_exec", "plugins", "apps", "hooks", "browser_use",
            "in_app_browser", "computer_use", "mcp_connection_sharing", "shell_snapshot")
LANGS = {"zh-CN": "Simplified Chinese", "ja-JP": "Japanese", "en-US": "English"}


def environment():
    # The official client owns login. Never inherit provider keys or alternate endpoints.
    names = ("SystemRoot", "WINDIR", "USERPROFILE", "TEMP", "TMP", "LOCALAPPDATA", "APPDATA",
             "SystemDrive", "ProgramFiles", "PROGRAMDATA", "CODEX_HOME")
    return {k: os.environ[k] for k in names if k in os.environ} | {
        "PATH": str(Path(os.environ["SystemRoot"]) / "System32"), "NO_COLOR": "1",
        "OTEL_SDK_DISABLED": "true", "GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": "NUL"}


def official(env):
    ps = Path(env["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    script = ("[Console]::OutputEncoding=[Text.UTF8Encoding]::new($false);"
              "(Get-AppxPackage -Name OpenAI.Codex | Where-Object "
              "{$_.PackageFamilyName -eq 'OpenAI.Codex_2p2nqsd0c76g0'}).InstallLocation")
    output = subprocess.check_output([ps, "-NoProfile", "-NonInteractive", "-Command", script],
                                     timeout=12, stderr=subprocess.DEVNULL, env=env, creationflags=HIDDEN)
    folder = Path(output.decode("utf8").strip())
    if not folder.is_absolute() or not re.fullmatch(r"OpenAI\.Codex_[\w.]+__2p2nqsd0c76g0", folder.name):
        raise OSError("official client unavailable")
    exe = folder / "app/resources/codex.exe"
    if not exe.is_file():
        raise OSError("client unavailable")
    return exe


def arguments(exe, spec, reads=READS):
    args = [str(exe), "exec", "--ephemeral", "--ignore-user-config", "--skip-git-repo-check",
            "--sandbox", "read-only", "--no-subagents", "--web-search", "disabled",
            "--no-read-memories", "--effort", "low", "--json",
            "-c", 'forced_login_method="chatgpt"', "-c", 'model_provider="openai"',
            "-c", 'approval_policy="never"', "-c", "check_for_update_on_startup=false"]
    for feature in DISABLED:
        args.extend(["--disable", feature])
    for key, item in (("command", spec["command"]), ("args", spec["args"]),
                      ("enabled_tools", reads), ("tool_timeout_sec", 105),
                      *(("env."+k, v) for k, v in spec["env"].items())):
        args.extend(["-c", f"mcp_servers.{SERVER}.{key}=" + json.dumps(item, ensure_ascii=False)])
    return [*args, "-"]


def question(lang, alias):
    if lang not in LANGS or not re.fullmatch("s[0-9]{8}", alias):
        raise ValueError("invalid question")
    return (f"In {LANGS[lang]}, diagnose the shared Status Monitor window {alias} for a nontechnical "
            "user. Use only Status Monitor tools, never shell, files or web. Choose your own steps "
            "based on the data. Check for gaps and important events. If evidence is unavailable say so. "
            "For long records use sections to locate affected intervals before zooming in. "
            "Use simultaneous only when observed. Never reconstruct rounds from minute totals. "
            "A single quiet minute cannot establish lasting improvement. "
            "If rehearsal is true, label it a demo and do not assess Internet quality. "
            "Distinguish missing observations from unanswered probes. Do not claim a cause or a website "
            "outage. Give observed local time, scope, uncertainty and a practical next step. No alias, "
            "no links or markup. At most 250 words.")


def evidence(part, alias):
    """A successful transport or a JSON error alone cannot substantiate an answer."""
    if not isinstance(part, dict) or part.get("type") != "text":
        return False
    try:
        value = json.loads(part.get("text"))
    except (TypeError, ValueError):
        return False
    if (not isinstance(value, dict) or "error" in value
            or value.get("alias", alias) != alias):
        return False
    return any(value.get(key) for key in ("roles", "sections", "reference"))


class Turn:
    def __init__(self, directory):
        self.directory = directory
        self.cancelled = Event()
        self.state, self.answer, self.calls, self.process = "idle", "", [], None

    def start(self, spec, lang, alias):
        prompt = question(lang, alias)
        self.state = "analyzing"
        Thread(target=self.run, args=(spec, prompt, alias), daemon=True).start()

    def cancel(self):
        self.cancelled.set()
        self.answer = ""
        self.state = "cancelled"
        proc = self.process
        if proc and proc.poll() is None:
            try:
                proc.terminate()
            except OSError:
                pass

    def view(self):
        if self.cancelled.is_set():
            return dict(phase="cancelled")
        return dict(phase=self.state, count=len(self.calls), answer=self.answer if self.state == "done" else "")

    def run(self, spec, prompt, alias):
        timer = Timer(180, self.cancel)
        timer.daemon = True
        timer.start()
        try:
            env = environment()
            exe = official(env)
            self.directory.mkdir(exist_ok=True)
            auth = subprocess.run([exe, "login", "status"], cwd=self.directory, env=env,
                                  capture_output=True, timeout=12, creationflags=HIDDEN)
            if auth.returncode or b"chatgpt" not in (auth.stderr+auth.stdout).lower():
                self.state = "login"
                return
            if self.cancelled.is_set():
                return
            with subprocess.Popen(arguments(exe, spec), stdin=subprocess.PIPE, stdout=subprocess.PIPE,
                                  stderr=subprocess.DEVNULL, cwd=self.directory, env=env,
                                  creationflags=HIDDEN) as proc:
                self.process = proc
                if self.cancelled.is_set():
                    self.cancel()
                    return
                proc.stdin.write(prompt.encode("utf8"))
                proc.stdin.close()
                self.consume(proc.stdout, alias)
                if proc.wait() or self.cancelled.is_set() or not self.answer:
                    self.state = "failed"
                    return
                self.state = "done"
        except (OSError, ValueError, TypeError, KeyError, AttributeError, subprocess.SubprocessError):
            self.state = "failed"
        finally:
            timer.cancel()
            self.process = None

    def consume(self, stream, alias):
        final, verified, finished = "", False, False
        for line in stream:
            if self.cancelled.is_set():
                return
            event = json.loads(line)
            if event.get("type") == "turn.completed":
                finished = True
            if event.get("type") != "item.completed":
                continue
            item = event["item"]
            if item["type"] == "agent_message":
                final = item["text"]
            if item["type"] == "mcp_tool_call" and item.get("server") == SERVER:
                tool = item["tool"]
                if tool in READS and item.get("status") == "completed":
                    self.calls.append(tool)
                    result = item.get("result") or {}
                    if (item.get("arguments", {}).get("alias") == alias
                            and not result.get("isError") and tool in READS[2:]
                            and any(evidence(part, alias) for part in result.get("content", []))):
                        verified = True
        if finished and verified and type(final) is str:
            self.answer = final.strip()[:2800]
