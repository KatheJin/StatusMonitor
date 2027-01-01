"""One owned TOML block. Never export configuration, passwords or backup bytes."""
import ctypes
import hashlib
import json
import os
from pathlib import Path
import re
import secrets
import stat
import sys
import tomllib
from contextlib import contextmanager

SERVER = "status-monitor-assistant"
ARGS = ["-I", "-B", "-m", "desktop.mcp", "--assistant"]
BEGIN = b"# Status Monitor desktop v1 (managed)"
END = b"# End Status Monitor desktop v1"
LIMIT = 2 * 1024 * 1024


def safe_local(path):
    if (not path.is_absolute() or str(path).startswith(("//", "\\\\")) or ".." in path.parts
            or os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(str(path.anchor)) not in (2, 3, 6)):
        raise ValueError("local path required")
    for p in [*reversed(path.parents), path]:
        try:
            info = p.lstat()
        except FileNotFoundError:
            continue
        if (stat.S_ISLNK(info.st_mode) or
                getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT or
                (p == path and (not stat.S_ISREG(info.st_mode) or info.st_nlink != 1
                                or info.st_size > LIMIT))):
            raise ValueError("unsafe configuration")


def read(path):
    safe_local(path)
    try:
        return path.read_bytes()
    except FileNotFoundError:
        return b""


def parse(data):
    # No reserialization of external tables. Reject edits even inside our block.
    settings = tomllib.loads(data.decode("utf-8-sig"))
    current = settings.get("mcp_servers", {}).get(SERVER)
    if BEGIN not in data and END not in data and current is None:
        return data, None
    if data.count(BEGIN) != 1 or data.count(END) != 1 or not isinstance(current, dict):
        raise ValueError("configuration conflict")
    left, _, tail = data.partition(BEGIN)
    block, _, right = tail.partition(END)
    if not left.endswith(b"\n") or not right.startswith((b"\r\n", b"\n")):
        raise ValueError("edited marker")
    before = left.removesuffix(b"\n").removesuffix(b"\r")
    after = right[2:] if right.startswith(b"\r\n") else right[1:]
    if before and after and not before.endswith(b"\n"):
        before += b"\n"
    other = before + after
    plain = tomllib.loads(other.decode("utf-8-sig"))
    rest = settings["mcp_servers"]
    rest.pop(SERVER)
    if not rest and "mcp_servers" not in plain:
        settings.pop("mcp_servers")
    if (settings != plain or block.replace(b"\r\n", b"\n") != body(current)
            or set(current) != {"command", "args", "env", "tool_timeout_sec"}
            or current["args"] != ARGS or current["tool_timeout_sec"] != 105
            or set(current["env"]) != {"USERPROFILE", "STATUS_MONITOR_BINDING", "STATUS_MONITOR_PRACTICE"}):
        raise ValueError("edited configuration")
    return other, current


def body(spec):
    def quote(value):
        return json.dumps(value, ensure_ascii=False)
    env = ", ".join(f"{k} = {quote(v)}" for k, v in spec["env"].items())
    return (f'\n[mcp_servers.{SERVER}]\ncommand = {quote(spec["command"])}\n'
            f'args = {quote(spec["args"])}\nenv = {{ {env} }}\ntool_timeout_sec = 105\n').encode()


def replace(path, old, data, backup=False):
    safe_local(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    nonce = secrets.token_hex(8)
    tmp = path.with_name(".sm-" + nonce + ".tmp")
    saved = path.with_name(path.name + ".before-status-monitor-" + nonce + ".bak")
    try:
        with tmp.open("xb") as out:
            out.write(data)
            out.flush()
            os.fsync(out.fileno())
        if read(path) != old:
            raise ValueError("concurrent edit")
        if not path.exists():
            # No clobber, even if the config just appeared.
            os.link(tmp, path)
        elif os.name == "nt":
            # Preserve the original DACL. Save the replaced file beside the config.
            if not ctypes.windll.kernel32.ReplaceFileW(str(path), str(tmp), str(saved) if backup else None,
                                                       0, None, None):
                raise OSError("replace failed")
        else:
            if backup:
                with saved.open("xb") as out:
                    out.write(old)
            os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def package(executable):
    """Read bounded local build metadata only. Never expose profile or executable paths."""
    try:
        if executable.name.lower() != "python.exe" or executable.parent.name.lower() != "runtime":
            return None
        manifest = executable.parent.parent / "version.json"
        safe_local(executable)
        safe_local(manifest)
        if not executable.is_file() or manifest.stat().st_size > 1024:
            return None
        data = json.loads(manifest.read_bytes())
        if (isinstance(data, dict) and data.get("product") == "Status Monitor Desktop"
                and re.fullmatch(r"\d{1,3}\.\d{1,3}\.\d{1,3}", str(data.get("version")))
                and re.fullmatch("[0-9a-f]{40}", str(data.get("source")))):
            return data["version"] + " · " + data["source"][:7]
    except (OSError, ValueError, TypeError):
        pass
    return None


def build_identity():
    source = Path(__file__).with_name("VERSION")
    if source.is_file():
        return source.read_text(encoding="ascii").strip()
    return package(Path(sys.executable)) or "unknown"


BUILD = build_identity()
VERSION = BUILD.split()[0]


def presence(ticket, build=BUILD):
    return ticket + "." + hashlib.sha256(build.encode()).hexdigest()[:20]


def signature(home, executable, ticket):
    return hashlib.sha256(json.dumps([str(home), str(executable), ticket]).encode()).hexdigest().encode()


class Link:
    def __init__(self, home, executable=None, profile=None, config=None, practice=False):
        self.home = home
        self.command = executable or Path(sys.executable)
        self.profile = profile or Path(os.environ["USERPROFILE"])
        self.marker = home / "Assistant" / "registration"
        self.practice = practice
        directory = (home / "Assistant" / "Codex" if practice else
                     Path(os.environ.get("CODEX_HOME") or self.profile / ".codex"))
        self.config = config or directory / "config.toml"

    def spec(self, ticket):
        return dict(command=str(self.command), args=ARGS, env=dict(
            USERPROFILE=str(self.profile), STATUS_MONITOR_BINDING=ticket,
            STATUS_MONITOR_PRACTICE="1" if self.practice else "0"), tool_timeout_sec=105)

    def valid(self, ticket):
        return bool(re.fullmatch("[0-9a-f]{32}", ticket) and
                    read(self.marker) == signature(self.home, self.command, ticket))

    def inspect(self):
        raw = read(self.config)
        other, spec = parse(raw)
        return raw, other, spec

    def state(self, spec):
        if not spec:
            return "off"
        ticket = spec["env"]["STATUS_MONITOR_BINDING"]
        command = Path(spec["command"])
        if not command.is_absolute() or str(command).startswith(("//", "\\\\")) or (
                os.name == "nt" and ctypes.windll.kernel32.GetDriveTypeW(str(command.anchor)) == 4):
            raise ValueError("non-local runtime")
        if spec != self.spec(ticket) or not self.valid(ticket):
            return "repair"
        return "online" if connected(presence(ticket)) else "ready"

    def identity(self, spec):
        result = dict(running=BUILD, registered=None, serving=None, pathValid=False, stale=False)
        if not spec:
            return result
        ticket = spec["env"]["STATUS_MONITOR_BINDING"]
        command = Path(spec["command"])
        registered = package(command)
        result.update(registered=registered, pathValid=registered is not None)
        if connected(ticket):
            if registered and connected(presence(ticket, registered)):
                result["serving"] = registered
            else:
                # A legacy handshake has no build stamp. The files on disk may have changed.
                result["stale"] = True
        return result

    def moved(self, spec):
        """Only a previously owned, missing local executable may be repaired automatically."""
        if not spec:
            return False
        command = Path(spec["command"])
        safe_local(command)
        ticket = spec["env"]["STATUS_MONITOR_BINDING"]
        return (not command.exists() and command.name.lower() == "python.exe"
                and command.parent.name.lower() == "runtime" and package(self.command) is not None
                and re.fullmatch("[0-9a-f]{32}", ticket) is not None
                and read(self.marker) == signature(self.home, command, ticket))

    def update(self, enable):
        raw, other, spec = self.inspect()
        if enable and self.state(spec) in ("ready", "online"):
            return spec
        if not enable and not spec:
            return None
        target = other
        ticket = secrets.token_hex(16)
        new = self.spec(ticket) if enable else None
        if enable:
            if not self.command.is_file() or self.command.name.lower() != "python.exe":
                raise ValueError("runtime absent")
            target += b"\n" + BEGIN + body(new) + END + b"\n"
        if parse(target)[1] != new:
            raise ValueError("verification failed")
        old = read(self.marker)
        replace(self.config, raw, target, backup=True)
        try:
            replace(self.marker, old, signature(self.home, self.command, ticket) if enable else b"")
        except (OSError, ValueError):
            # Restore only if nobody edited the newly written file in the interim.
            replace(self.config, target, raw, backup=True)
            raise
        if self.inspect()[2] != new or (enable and not self.valid(ticket)):
            raise ValueError("registration changed")
        return new


def event(ticket):
    return "Local\\StatusMonitor.Assistant." + ticket


def connected(ticket):
    if os.name != "nt":
        return False
    from ctypes import wintypes as w
    api = ctypes.WinDLL("kernel32")
    api.OpenEventW.restype = w.HANDLE
    handle = api.OpenEventW(0x100000, False, event(ticket))
    if handle:
        api.CloseHandle(w.HANDLE(handle))
    return bool(handle)


@contextmanager
def signal(ticket):
    """Only retain a presence handle during an initialized stdio session."""
    if os.name != "nt":
        yield
        return
    from ctypes import wintypes as w
    api = ctypes.WinDLL("kernel32")
    api.CreateEventW.restype = w.HANDLE
    handle = api.CreateEventW(None, True, False, event(ticket))
    if not handle:
        raise OSError("presence unavailable")
    try:
        yield
    finally:
        api.CloseHandle(w.HANDLE(handle))
