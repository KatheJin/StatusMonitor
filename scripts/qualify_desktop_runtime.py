"""Launch the actual packaged interpreter with a cold cwd and bounded contention on hosted Windows."""
import ctypes as c
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from time import monotonic


def pin_fixture():
    from ctypes import wintypes as w
    k = c.WinDLL("kernel32", use_last_error=True)
    k.GetProcessAffinityMask.argtypes = (w.HANDLE, c.POINTER(c.c_size_t), c.POINTER(c.c_size_t))
    k.SetProcessAffinityMask.argtypes = (w.HANDLE, c.c_size_t)
    allowed, machine = c.c_size_t(), c.c_size_t()
    if not k.GetProcessAffinityMask(-1, c.byref(allowed), c.byref(machine)):
        raise c.WinError(c.get_last_error())
    if not k.SetProcessAffinityMask(-1, allowed.value & -allowed.value):
        raise c.WinError(c.get_last_error())


def exercise():
    import threading
    from unittest.mock import patch
    from reporting import active_network as net, windows_resolver as dns
    from reporting.network_fixture import service
    from reporting.proxy_paths import probe

    pin_fixture()
    assert sys.flags.isolated and (Path(sys.executable).parent / "python314._pth").is_file()
    assert Path(net.__file__).resolve().is_relative_to(Path(sys.executable).parents[1] / "application")
    for _ in range(5):
        row = net.resolve_a("localhost")
        assert row["backend"] == "winsock_async" and row["address"] == "127.0.0.1", row["outcome"]
    # Hold a deterministic synthetic completion pending. Use a real kernel event and the
    # production timeout, cancellation and late completion cleanup, without a DNS packet.
    ended = threading.Event()
    close = dns.Request.close
    def release(request):
        close(request)
        ended.set()
    def start(request):
        def signal(token):
            set_event = c.windll.kernel32.SetEvent
            set_event.argtypes = [c.c_void_p]
            assert set_event(request.io.event)
            return 0
        cancel.side_effect = signal
        return 997
    with patch.object(dns.Request, "start", start), patch.object(dns, "cancel") as cancel, \
         patch.object(dns, "finish", return_value=10103), patch.object(dns.Request, "close", release):
        row = dns.lookup("fixture.invalid", deadline_ms=25)
        assert row["outcome"] == "resolver_timeout" and row["address"] is None
        assert ended.wait(2) and cancel.call_count == 1
    assert net.resolve_a("127.0.0.1")["address"] == "127.0.0.1"
    with service() as url:
        receipt = probe("fixture", url, "loopback", "system", None)
        assert receipt["status"] == 200 and receipt["timings"]["tcp_ms"] is not None
    print("PACKAGED_RUNTIME_OK", flush=True)


def main():
    if os.name != "nt" or os.environ.get("RUNNER_ENVIRONMENT") != "github-hosted":
        raise RuntimeError("Disposable hosted Windows required")
    if sys.argv[1] == "load":
        pin_fixture()
        end = monotonic() + 4
        while monotonic() < end:
            hashlib.sha256(b"fixture").digest()
        return
    if sys.argv[1] == "exercise":
        exercise()
        return
    python = Path(sys.argv[1]).resolve()
    script = Path(__file__).resolve()
    env = {k:os.environ[k] for k in ("SystemRoot","WINDIR","TMP","TEMP","RUNNER_ENVIRONMENT")}
    env["PATH"] = str(Path(env["SystemRoot"]) / "System32")
    with tempfile.TemporaryDirectory(prefix="RC runtime ") as folder:
        cmd = [python, "-I", "-B", script]
        load = subprocess.Popen([*cmd, "load"], cwd=folder, env=env)
        try:
            start = monotonic()
            result = subprocess.run([*cmd, "exercise"], cwd=folder, env=env, capture_output=True, timeout=20)
            if result.returncode or b"PACKAGED_RUNTIME_OK" not in result.stdout:
                raise RuntimeError(result.stderr.decode(errors="replace")[-1500:])
            print("PACKAGED_RUNTIME cold launch + five resolver calls + cancellation + loopback HEAD ms",
                  round((monotonic()-start)*1000))
            assert load.wait(timeout=6) == 0
        finally:
            if load.poll() is None:
                load.kill()
                load.wait()


if __name__ == "__main__":
    main()
