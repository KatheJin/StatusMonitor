"""Read configuration flags only. Never dereference proxy addresses, PAC URLs or bypass lists."""
import ctypes
import sys


def proxy_settings():
    flags = dict(system_proxy=None, pac=None, auto_detect=None, winhttp=None)
    if sys.platform != "win32":
        return flags
    from ctypes import wintypes as w

    class UserProxy(ctypes.Structure):
        _fields_ = [("auto", w.BOOL), ("pac", ctypes.c_void_p), ("proxy", ctypes.c_void_p),
                    ("bypass", ctypes.c_void_p)]

    class MachineProxy(ctypes.Structure):
        _fields_ = [("access", w.DWORD), ("proxy", ctypes.c_void_p), ("bypass", ctypes.c_void_p)]

    api = ctypes.WinDLL("winhttp")
    free = ctypes.WinDLL("kernel32").GlobalFree
    free.argtypes, free.restype = [ctypes.c_void_p], ctypes.c_void_p
    for proc, record in ((api.WinHttpGetIEProxyConfigForCurrentUser, UserProxy()),
                         (api.WinHttpGetDefaultProxyConfiguration, MachineProxy())):
        proc.argtypes, proc.restype = [ctypes.POINTER(type(record))], w.BOOL
        if proc(ctypes.byref(record)):
            try:
                if isinstance(record, UserProxy):
                    flags.update(system_proxy=bool(record.proxy), pac=bool(record.pac), auto_detect=bool(record.auto))
                else:
                    flags["winhttp"] = {1: "direct", 3: "configured", 4: "automatic"}.get(record.access)
            finally:
                for name in ("pac", "proxy", "bypass"):
                    pointer = getattr(record, name, None)
                    if pointer:
                        free(pointer)
    return flags
