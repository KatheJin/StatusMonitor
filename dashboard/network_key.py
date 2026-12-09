"""Current-user DPAPI storage used only by the independent Windows operator process."""
import ctypes
from ctypes import wintypes
import os
import re
import subprocess
from contextlib import suppress

from dashboard.diagnostic_journal import private_root
from reporting.provider import ProviderFailure

FILES = {"openai.dpapi", "openai.new"}


class Blob(ctypes.Structure):
    _fields_ = [("size", wintypes.DWORD), ("data", ctypes.c_void_p)]


def dpapi(data, *, protect):
    if os.name != "nt":
        raise ValueError("Windows DPAPI is required")
    crypto = ctypes.WinDLL("crypt32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    call = crypto.CryptProtectData if protect else crypto.CryptUnprotectData
    ptr = ctypes.POINTER(Blob)
    call.argtypes = [ptr, ctypes.c_void_p, ptr, ctypes.c_void_p, ctypes.c_void_p, wintypes.DWORD, ptr]
    call.restype = wintypes.BOOL
    kernel.LocalFree.argtypes = [ctypes.c_void_p]
    kernel.LocalFree.restype = ctypes.c_void_p
    buffer = ctypes.create_string_buffer(data)
    source = Blob(len(data),ctypes.addressof(buffer))
    target = Blob()
    try:
        if not call(ctypes.byref(source),None,None,None,None,1,ctypes.byref(target)):
            raise ValueError("Windows could not protect or open this credential")
        return ctypes.string_at(target.data,target.size)
    finally:
        ctypes.memset(buffer,0,len(buffer))
        if target.data:
            ctypes.memset(target.data,0,target.size)
            kernel.LocalFree(target.data)


def save(directory, key):
    if not re.fullmatch(r"[!-~]{1,512}", key):
        raise ValueError("Invalid credential")
    cipher = dpapi(key.encode("ascii"),protect=True)
    root = private_root(directory,create=not directory.exists(),allowed_files=FILES)
    tmp = root/"openai.new"
    with tmp.open("xb") as f:
        f.write(cipher)
    try:
        os.replace(tmp, root/"openai.dpapi")
    finally:
        with suppress(FileNotFoundError):
            tmp.unlink()


def load(directory):
    try:
        path = private_root(directory,allowed_files=FILES)/"openai.dpapi"
        with path.open("rb") as f:
            blob = f.read(8193)
        if not 0 < len(blob) <= 8192:
            raise ValueError("Unexpected credential size")
        return dpapi(blob,protect=False).decode("ascii")
    except (ValueError,OSError,subprocess.SubprocessError):
        raise ProviderFailure("key_unavailable") from None
