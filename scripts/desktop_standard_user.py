"""Run desktop acceptance under the hosted runner's own non-admin, medium token."""
import ctypes as c
from ctypes import wintypes as w
import os
from pathlib import Path
import shutil
import subprocess
import sys


def main():
    if os.name != "nt" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Requires a disposable hosted Windows runner")
    # The harness is fixed. No account, password, service or system policy changes.
    target, *args = sys.argv[1:]
    if target == "portable" and len(args) == 2:
        command = [shutil.which("node"), "web/desktop-acceptance.mjs", *args]
    elif target == "performance" and len(args) == 3:
        command = [shutil.which("node"), "web/desktop-performance.mjs", *args]
    elif target == "setup" and not args:
        command = [sys.executable, "desktop/installer/acceptance.py"]
    elif target == "history-mcp" and not args and os.environ.get("GITHUB_JOB") == "windows-history-mcp":
        command = [sys.executable, "-B", "-m", "scripts.history_windows"]
    elif target == "diagnosis" and not args and os.environ.get("GITHUB_JOB") == "windows-diagnosis":
        command = [sys.executable, "-B", "-m", "scripts.diagnosis_windows"]
    else:
        raise ValueError("Unknown desktop qualification")
    if os.environ.get("SM_STANDARD_HARNESS") == "1":
        if c.windll.shell32.IsUserAnAdmin():
            raise RuntimeError("Desktop acceptance requires a non-admin token")
        log = Path(os.environ["RUNNER_TEMP"]) / ("standard-" + target + ".log")
        with log.open("wb") as output:
            return subprocess.call(command, stdout=output, stderr=subprocess.STDOUT)
    if not c.windll.shell32.IsUserAnAdmin():
        return subprocess.call(command)

    kernel = c.WinDLL("kernel32", use_last_error=True)
    adv = c.WinDLL("advapi32", use_last_error=True)

    def function(dll, name, result, *args):
        fn = getattr(dll, name)
        fn.argtypes, fn.restype = args, result
        return fn

    def check(value):
        if not value:
            raise c.WinError(c.get_last_error())

    class Label(c.Structure):
        _fields_ = [("sid", w.LPVOID), ("attributes", w.DWORD)]

    class Startup(c.Structure):
        _fields_ = ([("cb", w.DWORD)] + [(k, w.LPWSTR) for k in ("reserved", "desktop", "title")]
                    + [(k, w.DWORD) for k in ("x","y","cx","cy","xchars","ychars","fill","flags")]
                    + [("show", w.WORD), ("size", w.WORD), ("reserved2", w.LPVOID)]
                    + [(k, w.HANDLE) for k in ("stdin","stdout","stderr")])

    class Info(c.Structure):
        _fields_ = [("process", w.HANDLE), ("thread", w.HANDLE), ("pid", w.DWORD), ("tid", w.DWORD)]

    handle = w.HANDLE
    out = c.POINTER(handle)
    level, token, sid = handle(), handle(), handle()
    info = Info()
    close = function(kernel, "CloseHandle", w.BOOL, handle)
    # SAFER_LEVELID_NORMALUSER removes admin groups and privileges. Set a
    # medium integrity label as well, including on runners without a linked token.
    create_level = function(adv,"SaferCreateLevel",w.BOOL,w.DWORD,w.DWORD,w.DWORD,out,w.LPVOID)
    compute = function(adv,"SaferComputeTokenFromLevel",w.BOOL,handle,handle,out,w.DWORD,w.LPVOID)
    set_info = function(adv,"SetTokenInformation",w.BOOL,handle,c.c_int,w.LPVOID,w.DWORD)
    convert = function(adv,"ConvertStringSidToSidW",w.BOOL,w.LPCWSTR,out)
    size_sid = function(adv,"GetLengthSid",w.DWORD,handle)
    launch = function(adv,"CreateProcessAsUserW",w.BOOL,handle,w.LPCWSTR,w.LPWSTR,w.LPVOID,w.LPVOID,
                      w.BOOL,w.DWORD,w.LPVOID,w.LPCWSTR,c.POINTER(Startup),c.POINTER(Info))
    wait = function(kernel,"WaitForSingleObject",w.DWORD,handle,w.DWORD)
    get_exit = function(kernel,"GetExitCodeProcess",w.BOOL,handle,c.POINTER(w.DWORD))
    log = Path(os.environ["RUNNER_TEMP"]) / ("standard-" + target + ".log")
    if log.exists():
        raise RuntimeError("Expected fresh acceptance log")
    try:
        check(create_level(2, 0x20000, 1, c.byref(level), None))
        check(compute(level, None, c.byref(token), 0, None))
        check(convert("S-1-16-8192", c.byref(sid)))
        label = Label(sid, 0x20)
        check(set_info(token, 25, c.byref(label), c.sizeof(label) + size_sid(sid)))
        startup = Startup()
        startup.cb = c.sizeof(startup)
        os.environ["SM_STANDARD_HARNESS"] = "1"
        cmd = c.create_unicode_buffer(subprocess.list2cmdline([sys.executable, *sys.argv]))
        check(launch(token, sys.executable, cmd, None, None, False, 0, None,
                     os.getcwd(), c.byref(startup), c.byref(info)))
        while wait(info.process, 1000) == 258:
            pass
        code = w.DWORD()
        check(get_exit(info.process, c.byref(code)))
        if log.exists():
            sys.stdout.buffer.write(log.read_bytes())
        return code.value
    finally:
        for h in (info.thread, info.process, token):
            if h:
                close(h)
        if sid:
            function(kernel,"LocalFree",handle,handle)(sid)
        if level:
            function(adv,"SaferCloseLevel",w.BOOL,handle)(level)


if __name__ == "__main__":
    sys.exit(main())
