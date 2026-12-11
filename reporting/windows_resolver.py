"""Bounded IPv4 resolution in the existing Windows engine. No interpreter or shell launch."""
import ctypes as c
from ctypes import wintypes as w
import socket
import threading
from time import perf_counter

# Importing socket initializes Winsock for this process.
from _winapi import CloseHandle, WaitForSingleObject, WAIT_OBJECT_0, WAIT_TIMEOUT

create_event = c.WinDLL("kernel32.dll", use_last_error=True).CreateEventW
create_event.argtypes = (c.c_void_p, w.BOOL, w.BOOL, w.LPCWSTR)
create_event.restype = w.HANDLE


class Address(c.Structure):
    pass


AddressPtr = c.POINTER(Address)
Address._fields_ = [
    ("flags", c.c_int), ("family", c.c_int), ("socktype", c.c_int), ("protocol", c.c_int),
    ("length", c.c_size_t), ("canonical", c.c_void_p), ("address", c.c_void_p),
    ("blob", c.c_void_p), ("blob_length", c.c_size_t), ("provider", c.c_void_p), ("next", AddressPtr),
]


class Overlapped(c.Structure):
    _fields_ = [("internal", c.c_size_t), ("high", c.c_size_t), ("offset", w.DWORD),
                ("offset_high", w.DWORD), ("event", w.HANDLE)]


ws = c.WinDLL("ws2_32.dll", winmode=0x800)
def function(name, result, *args):
    fn = getattr(ws, name)
    fn.argtypes, fn.restype = args, result
    return fn


begin = function("GetAddrInfoExW", c.c_int, w.LPCWSTR, w.LPCWSTR, w.DWORD, c.c_void_p,
                 AddressPtr, c.POINTER(AddressPtr), c.c_void_p, c.POINTER(Overlapped),
                 c.c_void_p, c.POINTER(w.HANDLE))
finish = function("GetAddrInfoExOverlappedResult", c.c_int, c.POINTER(Overlapped))
cancel = function("GetAddrInfoExCancel", c.c_int, c.POINTER(w.HANDLE))
free = function("FreeAddrInfoExW", None, AddressPtr)
slots = threading.BoundedSemaphore(2)


class Request:
    def __init__(self, name):
        self.name = c.create_unicode_buffer(name)
        self.hints = Address(family=socket.AF_INET, socktype=socket.SOCK_STREAM, protocol=socket.IPPROTO_TCP)
        self.results = AddressPtr()
        self.token = w.HANDLE()
        self.io = Overlapped(event=create_event(None, True, False, None))
        if not self.io.event:
            raise c.WinError(c.get_last_error())

    def start(self):
        return begin(self.name, None, 12, None, c.byref(self.hints), c.byref(self.results),
                     None, c.byref(self.io), None, c.byref(self.token))

    def close(self):
        if self.results:
            free(self.results)
        CloseHandle(self.io.event)
        slots.release()

    def retire(self):
        # Cancellation is asynchronous. Keep every pointer alive until Winsock signals completion.
        WaitForSingleObject(self.io.event, 0xffffffff)
        finish(c.byref(self.io))
        self.close()


def lookup(name, *, deadline_ms=8000):
    start = perf_counter()
    def answer(outcome, address=None, reason=None, code=None):
        row = dict(outcome=outcome, address=address, elapsed_ms=round((perf_counter()-start)*1000, 3),
                   backend="winsock_async")
        if reason:
            row["reason"] = reason
        if code is not None:
            row["native_code"] = code
        return row

    if not slots.acquire(blocking=False):
        return answer("unavailable", reason="resolver_capacity")
    try:
        request = Request(name)
    except BaseException:
        slots.release()
        raise
    pending = False
    try:
        code = request.start()
        if code == 997:  # WSA_IO_PENDING
            pending = True
            wait = WaitForSingleObject(request.io.event, deadline_ms)
            if wait == WAIT_TIMEOUT:
                return answer("resolver_timeout", reason="lookup_deadline")
            if wait != WAIT_OBJECT_0:
                return answer("unavailable", reason="resolver_execution_error")
            pending = False
            code = finish(c.byref(request.io))
        if code in (11001, 11004):
            return answer("name_not_found", code=code)
        if code in (11002, 11003):
            return answer("resolver_failure", code=code)
        if code == 10060:
            return answer("resolver_timeout", code=code)
        if code:
            return answer("unavailable", reason="resolver_execution_error", code=code)
        node = request.results
        while node:
            row = node.contents
            if row.family == socket.AF_INET and row.address and row.length >= 16:
                return answer("resolved", socket.inet_ntoa(c.string_at(row.address + 4, 4)))
            node = row.next
        return answer("unavailable", reason="resolver_invalid_result")
    finally:
        if pending:
            cancel(c.byref(request.token))
            threading.Thread(target=request.retire, name="DNS completion", daemon=True).start()
        else:
            request.close()
