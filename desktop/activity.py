"""Windows kernel handles coordinate this user's portable and installed processes."""
from contextlib import contextmanager
import ctypes
from ctypes import wintypes
import hashlib
import os

from desktop.features import root


@contextmanager
def active():
    if os.name != "nt":
        yield
        return
    name = "Global\\StatusMonitor.Desktop." + hashlib.sha256(str(root()).encode("utf-8")).hexdigest()
    api = ctypes.WinDLL("kernel32", use_last_error=True)
    api.CreateMutexW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR)
    api.CreateEventW.argtypes = (wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR)
    api.CreateMutexW.restype = api.CreateEventW.restype = wintypes.HANDLE
    api.WaitForSingleObject.argtypes = (wintypes.HANDLE, wintypes.DWORD)
    api.ReleaseMutex.argtypes = api.CloseHandle.argtypes = (wintypes.HANDLE,)
    gate = api.CreateMutexW(None, False, name + ".Gate")
    if not gate:
        raise OSError("Activity guard unavailable")
    try:
        if api.WaitForSingleObject(gate, 700) not in (0, 128):
            raise OSError("Desktop maintenance in progress")
        try:
            marker = api.CreateEventW(None, True, False, name + ".Active")
            if not marker:
                raise OSError("Activity marker unavailable")
        finally:
            api.ReleaseMutex(gate)
    finally:
        api.CloseHandle(gate)
    try:
        yield
    finally:
        api.CloseHandle(marker)
