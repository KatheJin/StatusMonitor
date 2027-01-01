"""One local message pipe per runtime and Windows logon. No pickle or impersonation."""
from contextlib import contextmanager
import ctypes as c
from ctypes.wintypes import DWORD, HANDLE, LPCWSTR, LPVOID
import hashlib
import json
import os
import sys
from time import monotonic, sleep

LIMIT = 2048
INVALID = HANDLE(-1).value
kernel = c.WinDLL("kernel32", use_last_error=True)
security = c.WinDLL("advapi32", use_last_error=True)
out = c.POINTER(DWORD)


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.argtypes, fn.restype = args, result
    return fn


create = api(kernel, "CreateNamedPipeW", HANDLE, LPCWSTR, DWORD, DWORD, DWORD, DWORD, DWORD, DWORD, LPVOID)
connect = api(kernel, "CreateFileW", HANDLE, LPCWSTR, DWORD, DWORD, LPVOID, DWORD, DWORD, HANDLE)
mode = api(kernel, "SetNamedPipeHandleState", c.c_int, HANDLE, out, out, out)
accept = api(kernel, "ConnectNamedPipe", c.c_int, HANDLE, LPVOID)
detach = api(kernel, "DisconnectNamedPipe", c.c_int, HANDLE)
read = api(kernel, "ReadFile", c.c_int, HANDLE, LPVOID, DWORD, out, LPVOID)
peek = api(kernel, "PeekNamedPipe", c.c_int, HANDLE, LPVOID, DWORD, out, out, out)
write = api(kernel, "WriteFile", c.c_int, HANDLE, LPVOID, DWORD, out, LPVOID)
close = api(kernel, "CloseHandle", c.c_int, HANDLE)
free = api(kernel, "LocalFree", LPVOID, LPVOID)
open_process = api(kernel, "OpenProcess", HANDLE, DWORD, c.c_int, DWORD)
image = api(kernel, "QueryFullProcessImageNameW", c.c_int, HANDLE, DWORD, c.c_wchar_p, out)
client_id = api(kernel, "GetNamedPipeClientProcessId", c.c_int, HANDLE, out)
server_id = api(kernel, "GetNamedPipeServerProcessId", c.c_int, HANDLE, out)
session = api(kernel, "ProcessIdToSessionId", c.c_int, DWORD, out)
alive = api(kernel, "WaitForSingleObject", DWORD, HANDLE, DWORD)
token = api(security, "OpenProcessToken", c.c_int, HANDLE, DWORD, c.POINTER(HANDLE))
info = api(security, "GetTokenInformation", c.c_int, HANDLE, DWORD, LPVOID, DWORD, out)
sid_text = api(security, "ConvertSidToStringSidW", c.c_int, LPVOID, c.POINTER(LPVOID))
sddl = api(security, "ConvertStringSecurityDescriptorToSecurityDescriptorW", c.c_int,
           LPCWSTR, DWORD, c.POINTER(LPVOID), out)


class Attributes(c.Structure):
    _fields_ = [("size", DWORD), ("descriptor", LPVOID), ("inherit", c.c_int)]


class Groups(c.Structure):
    _fields_ = [("count", DWORD), ("sid", LPVOID), ("flags", DWORD)]


def check(result):
    if not result or result == INVALID:
        raise c.WinError(c.get_last_error())
    return result


def available(handle):
    count = DWORD()
    if not peek(handle, None, 0, None, c.byref(count), None):
        raise ConnectionError
    return count.value


def login(process):
    handle, size, text = HANDLE(), DWORD(), LPVOID()
    check(token(process, 8, c.byref(handle)))
    try:
        info(handle, 28, None, 0, c.byref(size))  # TokenLogonSid
        if not 0 < size.value <= 4096:
            raise PermissionError
        buf = c.create_string_buffer(size.value)
        check(info(handle, 28, buf, size, c.byref(size)))
        groups = Groups.from_buffer(buf)
        if groups.count != 1 or groups.flags & 0xc0000000 != 0xc0000000:
            raise PermissionError
        check(sid_text(groups.sid, c.byref(text)))
        try:
            return c.wstring_at(text)
        finally:
            free(text)
    finally:
        close(handle)


def desktop_state(practice=False):
    """Diagnostic hints only. Neither mutex grants access to a control channel."""
    mutex = api(kernel, "OpenMutexW", HANDLE, DWORD, c.c_int, LPCWSTR)

    def present(name):
        handle = mutex(0x100000, False, name)
        if handle:
            close(handle)
            return True
        if c.get_last_error() != 2:
            raise PermissionError
        return False

    handle, size, text = HANDLE(), DWORD(), LPVOID()
    check(token(HANDLE(-1), 8, c.byref(handle)))
    try:
        buf = c.create_string_buffer(512)
        check(info(handle, 1, buf, len(buf), c.byref(size)))  # TokenUser, not TokenLogonSid
        check(sid_text(LPVOID.from_buffer(buf), c.byref(text)))
        try:
            name = "Local\\StatusMonitor.Desktop.Alpha." + c.wstring_at(text)
        finally:
            free(text)
    finally:
        close(handle)
    if practice:
        name += ".Practice"
    if not present(name):
        return "desktop_closed"
    path = os.path.normcase(os.path.abspath(sys.executable))
    tag = hashlib.sha256(path.encode()).hexdigest()
    return "control_unavailable" if present(name + "." + tag) else "different_version"


def endpoint(channel="Control"):
    sid = login(HANDLE(-1))
    path = os.path.normcase(os.path.realpath(sys.executable))
    tag = hashlib.sha256((path + ":" + sid).encode()).hexdigest()
    return r"\\.\pipe\StatusMonitor." + channel + "." + tag, sid


@contextmanager
def peer(pipe, server):
    """Pin the peer process and verify both directions, including the actual image."""
    pid, ours, theirs = DWORD(), DWORD(), DWORD()
    check((client_id if server else server_id)(pipe, c.byref(pid)))
    process = check(open_process(0x101000, False, pid))
    try:
        size = DWORD(32768)
        path = c.create_unicode_buffer(size.value)
        check(image(process, 0, path, c.byref(size)))
        check(session(os.getpid(), c.byref(ours)))
        check(session(pid, c.byref(theirs)))
        if (ours.value != theirs.value or login(process) != login(HANDLE(-1))
                or not os.path.samefile(path.value, sys.executable)):
            raise PermissionError

        def verify():
            if alive(process, 0) != 258:  # WAIT_TIMEOUT
                raise ConnectionError
            return pid.value
        verify()
        yield verify
    finally:
        close(process)


def listener(channel="Control"):
    name, sid = endpoint(channel)
    desc = LPVOID()
    # Logon only. Individual rights exclude FILE_CREATE_PIPE_INSTANCE.
    check(sddl(f"D:P(A;;0x12019b;;;{sid})", 1, c.byref(desc), None))
    try:
        attrs = Attributes(c.sizeof(Attributes), desc, False)
        # FIRST_PIPE_INSTANCE | DUPLEX, REJECT_REMOTE | MESSAGE | READMODE_MESSAGE | NOWAIT
        return check(create(name, 0x80003, 0xf, 1, LIMIT, LIMIT, 500, c.byref(attrs)))
    finally:
        free(desc)


@contextmanager
def client(channel="Control"):
    # SECURITY_SQOS_PRESENT | SECURITY_IDENTIFICATION
    pipe = check(connect(endpoint(channel)[0], 0x12019b, 0, None, 3, 0x110000, None))
    try:
        check(mode(pipe, c.byref(DWORD(3)), None, None))
        with peer(pipe, False) as verify:
            yield pipe, verify
    finally:
        close(pipe)


def send(pipe, obj):
    data = json.dumps(obj, allow_nan=False, separators=(",", ":")).encode("ascii")
    size = DWORD()
    if len(data) > LIMIT or not write(pipe, data, len(data), c.byref(size), None) or size.value != len(data):
        raise ConnectionError


def unique(pairs):
    value = dict(pairs)
    if len(value) != len(pairs):
        raise ValueError
    return value


def receive(pipe, verify, valid=lambda: True, timeout=6):
    end = monotonic() + timeout
    buf, size = c.create_string_buffer(LIMIT), DWORD()
    while valid() and monotonic() < end:
        verify()
        if read(pipe, buf, LIMIT, c.byref(size), None):
            obj = json.loads(buf.raw[:size.value].decode("ascii"), object_pairs_hook=unique)
            if type(obj) is not dict:
                raise ValueError
            return obj
        if c.get_last_error() != 232:  # ERROR_NO_DATA
            raise ConnectionError
        sleep(.04)
    raise TimeoutError


def listen(pipe, stop, serve):
    try:
        while not stop.is_set():
            connected = accept(pipe, None)
            err = c.get_last_error()
            if not connected and err == 536:  # ERROR_PIPE_LISTENING
                stop.wait(.05)
                continue
            if not connected and err not in (535, 232):
                raise ConnectionError
            try:
                if connected or err == 535:
                    with peer(pipe, True) as verify:
                        serve(pipe, verify)
            except (OSError, ValueError, RecursionError):
                pass
            finally:
                detach(pipe)
    finally:
        close(pipe)
