"""External Windows observations. Only used in a fresh hosted runner session."""
import base64
from contextlib import contextmanager, closing
import ctypes
from ctypes import wintypes as w
from hashlib import sha256
import json
import os
from pathlib import Path
import re
import sqlite3
import subprocess
import threading
from time import perf_counter, sleep
from zipfile import ZipFile

import psutil

from scripts.history_app_server import ARGS


def fingerprint(path):
    return sha256(path.read_bytes()).hexdigest()


def powershell(*args):
    shell = Path(os.environ["SystemRoot"]) / "System32/WindowsPowerShell/v1.0/powershell.exe"
    env = {k: v for k, v in os.environ.items() if k.upper() != "PSMODULEPATH"}
    return subprocess.run([shell, "-NoProfile", "-NonInteractive", "-STA", *args],
                          env=env, capture_output=True, timeout=110)


def owned(*paths):
    # Check with the token that actually launches the desktop, not the job's wrapper token.
    script = """
    $ErrorActionPreference = 'Stop'
    $user = [Security.Principal.WindowsIdentity]::GetCurrent().User
    foreach ($file in $input) {
        $acl = if ([IO.Directory]::Exists($file)) {
            [IO.Directory]::GetAccessControl($file)
        } else {
            [IO.File]::GetAccessControl($file)
        }
        if (!$acl.GetOwner([Security.Principal.SecurityIdentifier]).Equals($user)) { exit 1 }
    }
    """
    result = powershell("-Command", script.replace("$input", "@(" + ",".join(
        "'" + str(p).replace("'", "''") + "'" for p in paths) + ")"))
    assert result.returncode == 0 and not result.stderr


def guard():
    if not (__debug__ and os.name == "nt" and os.environ.get("GITHUB_ACTIONS") == "true"
            and os.environ.get("RUNNER_ENVIRONMENT") == "github-hosted"
            and os.environ.get("GITHUB_JOB") == "windows-history-mcp"
            and os.environ.get("GITHUB_REPOSITORY") == "KatheJin/StatusMonitor"
            and os.environ.get("GITHUB_EVENT_NAME") == "pull_request"
            and os.environ.get("GITHUB_BASE_REF") == "main"
            and os.environ.get("GITHUB_HEAD_REF") in (
                "codex/026e1-windows-mcp-acceptance", "codex/026f-mcp-monitor-control")
            and os.environ.get("RUNNER_ARCH") == "X64" and not ctypes.windll.shell32.IsUserAnAdmin()):
        raise RuntimeError("disposable standard user required")
    return fresh_profile()


def fresh_profile():
    """Called only after the harness validates its own hosted job and branch."""
    assert b"S-1-16-8192" in subprocess.check_output(["whoami.exe", "/groups", "/fo", "csv"])
    buf = ctypes.create_unicode_buffer(260)
    assert ctypes.windll.shell32.SHGetFolderPathW(None, 0x1c, None, 0, buf) == 0
    local = Path(buf.value)
    assert local.samefile(os.environ["LOCALAPPDATA"])
    assert local.resolve().is_relative_to(Path(os.environ["USERPROFILE"]).resolve())
    home = local / "StatusMonitor Desktop Alpha"
    assert not os.path.lexists(home) and not active(home)
    temp = Path(os.environ["RUNNER_TEMP"]).resolve(strict=True)
    case = temp / "history-case"
    case.mkdir()
    owned(case)
    return case, home


def active(home):
    name = "Global\\StatusMonitor.Desktop." + sha256(str(home).encode()).hexdigest() + ".Active"
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenEventW.argtypes = [w.DWORD, w.BOOL, w.LPCWSTR]
    api.OpenEventW.restype = w.HANDLE
    api.CloseHandle.argtypes = [w.HANDLE]
    event = api.OpenEventW(0x100000, False, name)
    if event:
        assert api.CloseHandle(event)
        return True
    assert ctypes.get_last_error() == 2
    return False


def verify_tree(app, manifest_hash):
    from desktop.installer.verify import checksums

    manifest = app / "SHA256SUMS.txt"
    assert fingerprint(manifest) == manifest_hash
    hashes = checksums(manifest.read_text(encoding="utf8"))
    files = {p.relative_to(app).as_posix(): fingerprint(p) for p in app.rglob("*")
             if p.is_file() and p != manifest}
    assert files == hashes
    return len(files)


def extract(case):
    info = json.loads((case.parent / "portable/build.json").read_bytes())
    source = os.environ["GITHUB_SHA"]
    assert source == info["source"] == subprocess.check_output(["git", "rev-parse", "HEAD"], text=True).strip()
    tree = subprocess.check_output(["git", "rev-parse", "HEAD^{tree}"], text=True).strip()
    archive = case.parent / "distribution/StatusMonitor-Portable-x64.zip"
    assert fingerprint(archive) == info["sha256"]
    app = case / "StatusMonitor"
    # The previous workflow step verified the distribution, including every internal hash.
    with ZipFile(archive) as z:
        assert len(z.namelist()) == len(set(z.namelist())) == info["files"]
        for name in z.namelist():
            assert name.startswith("StatusMonitor/") and ":" not in name and "\\" not in name
            assert (case / name).resolve().is_relative_to(app)
        z.extractall(case)
    manifest = fingerprint(app / "SHA256SUMS.txt")
    count = verify_tree(app, manifest)
    assert json.loads((app / "version.json").read_bytes())["source"] == source
    print("BUILD", source, tree, info["version"], info["sha256"], "manifest", manifest, count, flush=True)
    return app, manifest


def snapshot(path, reports=False):
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro", uri=True)) as db:
        assert db.execute("PRAGMA integrity_check").fetchall() == [("ok",)]
        tables = ("desktop_shares",) if reports else ("sessions", "q_profile", "q_minute", "q_raw")
        return [sha256(repr(sorted(db.execute(f"SELECT * FROM {name}"), key=repr)).encode()).digest()
                for name in tables]


def listeners(proc):
    return [c.laddr for c in proc.net_connections(kind="tcp") if c.status == psutil.CONN_LISTEN]


def check_tasks():
    result = powershell("-Command", """
    $ErrorActionPreference = 'Stop'
    foreach ($task in Get-ScheduledTask) {
        if ($task.TaskName -match 'StatusMonitor' -or
            ($task.Actions.Execute -join ' ') -match 'StatusMonitor|history-case') {exit 1}
    }
    """)
    assert result.returncode == 0


def image_path(pid):
    # Query the Win32 path directly. Process snapshots can use a different drive spelling.
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
    api.OpenProcess.restype = w.HANDLE
    api.QueryFullProcessImageNameW.argtypes = [w.HANDLE, w.DWORD, w.LPWSTR, ctypes.POINTER(w.DWORD)]
    api.CloseHandle.argtypes = [w.HANDLE]
    handle = api.OpenProcess(0x1000, False, pid)
    assert handle
    try:
        size = w.DWORD(32768)
        path = ctypes.create_unicode_buffer(size.value)
        assert api.QueryFullProcessImageNameW(handle, 0, path, ctypes.byref(size))
        return Path(path.value)
    finally:
        api.CloseHandle(handle)


def find_runtime(parent, runtime, args, *, descendants=False):
    until = perf_counter() + 8
    while True:
        assert parent.is_running()
        children = parent.children(recursive=descendants)
        candidates = []
        for child in children:
            try:
                if child.name().lower() == "python.exe" and child.cmdline()[1:] == args:
                    candidates.append(child)
            except psutil.NoSuchProcess:
                continue
        if candidates or perf_counter() >= until:
            print("PROCESS children", len(children), "matching role", len(candidates), flush=True)
            assert len(candidates) == 1
            child = candidates[0]
            assert image_path(child.pid).samefile(runtime)
            assert child.is_running() and child in parent.children(recursive=descendants)
            return child
        sleep(.2)


class Service:
    """Keep a real handle from before revoke to after shutdown, independent of shared activity."""

    def __init__(self, parent, runtime, args=ARGS):
        self.args = args
        self.parent = psutil.Process(parent)
        # The SDK spawns the interpreter directly. Do not inspect its sibling
        # desktop's WebView subprocesses while verifying that connection.
        self.descendants = parent != os.getpid()
        self.proc = find_runtime(self.parent, runtime, self.args, descendants=self.descendants)
        self.runtime = runtime
        self.check()
        self.api = api = ctypes.WinDLL("kernel32", use_last_error=True)
        api.OpenProcess.argtypes = [w.DWORD, w.BOOL, w.DWORD]
        api.OpenProcess.restype = w.HANDLE
        api.GetExitCodeProcess.argtypes = [w.HANDLE, ctypes.POINTER(w.DWORD)]
        api.WaitForSingleObject.argtypes = [w.HANDLE, w.DWORD]
        api.CloseHandle.argtypes = [w.HANDLE]
        self.handle = api.OpenProcess(0x101000, False, self.proc.pid)
        assert self.handle
        self.code = self.when = None
        self.worker = threading.Thread(target=self.watch, daemon=True)
        self.worker.start()

    def check(self):
        assert self.proc.is_running() and self.proc in self.parent.children(recursive=self.descendants)
        assert image_path(self.proc.pid).samefile(self.runtime) and self.proc.cmdline()[1:] == self.args
        assert not listeners(self.proc)

    def watch(self):
        try:
            if self.api.WaitForSingleObject(self.handle, 600000) == 0:
                self.when = perf_counter()
                code = w.DWORD()
                if self.api.GetExitCodeProcess(self.handle, ctypes.byref(code)):
                    self.code = code.value
        finally:
            self.api.CloseHandle(self.handle)

    def finish(self):
        self.worker.join(12)
        assert self.code is not None and not self.proc.is_running()
        return self.code


class Desktop:
    def __init__(self, app, home):
        self.app, self.home = app, home
        self.runtime = app / "runtime/python.exe"

    def ui(self, step):
        print("UI", step, flush=True)
        action, label = ("wait", "Report history") if step == "startup" else ("history", step)
        result = powershell("-File", "desktop/acceptance-window.ps1", str(self.child.pid), action, label)
        if result.returncode:
            # Only expose a fixed source line, never the clipboard, UI tree or exception.
            line = re.search(rb"acceptance-(history|window)\.ps1:(\d+)", result.stderr)
            if line:
                print("UI source", line[1].decode(), int(line[2]), flush=True)
            controls = re.findall(rb"control-line-([0-9]{1,4})", result.stderr)
            if controls:
                print("UI last control at line", int(controls[-1]), flush=True)
            raise RuntimeError("native control unavailable")
        if step in ("copy", "control-copy"):
            print("CLIPBOARD", "manual selection" if b"manual-selection-copy" in result.stderr
                  else "button", flush=True)
            return base64.b64decode(result.stdout.strip(), validate=True).decode("utf8")
        if step == "control-pair":
            return result.stdout.strip().decode("ascii")
        if step == "control-close":
            assert result.stdout.strip() == b"confirmed"
            print("SHUTDOWN owned stop-and-exit question confirmed", flush=True)

    def check(self):
        assert self.child.poll() is None and self.engine.is_running() and active(self.home)
        assert listeners(self.engine) == [self.address] and not listeners(self.proc)

    @contextmanager
    def opened(self):
        keys = ("SystemRoot WINDIR TEMP TMP USERPROFILE LOCALAPPDATA APPDATA ProgramFiles ProgramFiles(x86) "
                "ProgramW6432 SystemDrive ComSpec PSExecutionPolicyPreference CI GITHUB_ACTIONS").split()
        env = {k: os.environ[k] for k in keys if k in os.environ}
        env["PATH"] = os.path.join(env["SystemRoot"], "System32")
        assert not active(self.home)
        self.child = subprocess.Popen([self.app / "StatusMonitor.exe"], cwd=self.app, env=env,
                                      stdin=-3, stdout=-3, stderr=-3)
        self.proc = psutil.Process(self.child.pid)
        try:
            self.ui("startup")
            self.engine = find_runtime(self.proc, self.runtime, ["-I", "-B", "-m", "desktop.engine"])
            self.address = None
            self.address, = listeners(self.engine)
            assert self.address.ip == "127.0.0.1" and self.address.port > 0
            self.check()
            yield
        finally:
            tracked = self.proc.children(recursive=True)
            self.close_window()
            code = self.child.wait(20)
            print("SHUTDOWN desktop exit", code, flush=True)
            assert code == 0
            until = perf_counter()+15
            # An external adapter can outlive the window briefly while it observes pipe EOF.
            while perf_counter() < until and (any(p.is_running() for p in tracked) or active(self.home)):
                sleep(.1)
            assert not any(p.is_running() for p in tracked)
            assert not active(self.home)
            if getattr(self, "address", None):
                assert self.address not in [c.laddr for c in psutil.net_connections("tcp")
                                            if c.status == psutil.CONN_LISTEN]
            print("DESKTOP closed, tracked children gone, listener and activity released", flush=True)

    def close_window(self):
        result = powershell("-Command", f"(Get-Process -Id {self.child.pid}).CloseMainWindow()")
        assert result.returncode == 0 and result.stdout.strip() == b"True"
