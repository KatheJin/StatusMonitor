"""Numeric, local Windows IP Helper operations for ordinary desktop measurements."""
import ctypes as c
from ctypes import wintypes as w
import socket

ip = c.WinDLL("iphlpapi.dll", winmode=0x800, use_last_error=True)


def bind(name, result, *args):
    fn = getattr(ip, name)
    fn.argtypes, fn.restype = args, result
    return fn


dword = w.DWORD
get_table = bind("GetIpForwardTable", dword, c.c_void_p, c.POINTER(dword), w.BOOL)
get_index = bind("GetBestInterface", dword, dword, c.POINTER(dword))
get_interface = bind("GetIfEntry", dword, c.c_void_p)
open_echo = bind("IcmpCreateFile", w.HANDLE)
send_echo = bind("IcmpSendEcho", dword, w.HANDLE, dword, c.c_void_p, w.WORD, c.c_void_p,
                 c.c_void_p, dword, dword)
close_echo = bind("IcmpCloseHandle", w.BOOL, w.HANDLE)


class Forward(c.Structure):
    _fields_ = [(n, dword) for n in ("dest", "mask", "policy", "hop", "index", "kind",
                "protocol", "age", "asn", "metric", "m2", "m3", "m4", "m5")]


class Interface(c.Structure):
    # MIB_IFROW. Keep full storage, including the variable-length description's fixed array.
    _fields_ = [("name", w.WCHAR * 256)] + [(n, dword) for n in
                ("index", "kind", "mtu", "speed", "physical_length")] + [
                ("physical", c.c_ubyte * 8), ("admin", dword), ("oper", dword),
                ("counters", dword * 14), ("description", c.c_ubyte * 256)]


def route():
    size = dword()
    rc = get_table(None, c.byref(size), False)
    for _ in range(3):
        if rc != 122 or not 4 <= size.value <= 4 * 1024 * 1024:
            raise OSError("Route table unavailable")
        buf = c.create_string_buffer(size.value)
        rc = get_table(buf, c.byref(size), False)
        if rc == 0:
            break
    else:
        raise OSError("Route table changed")
    count = dword.from_buffer(buf).value
    if 4 + count * c.sizeof(Forward) > len(buf):
        raise ValueError("Invalid route table")
    active = []
    for row in (Forward * count).from_buffer(buf, 4):
        if row.dest or row.mask or row.policy or row.kind not in (3, 4):
            continue
        nic = Interface(index=row.index)
        if get_interface(c.byref(nic)):
            raise OSError("Interface state unavailable")
        if nic.admin != 1 or nic.oper not in (4, 5):
            continue
        active.append((row.metric, row.index, socket.inet_ntoa(bytes(dword(row.hop)))))
    if not active:
        return {"quality":"missing"}
    active.sort()
    if len(active) > 1 and active[0][0] == active[1][0]:
        return {"quality":"ambiguous"}
    _, index, hop = active[0]
    return {"quality":"ok", "interface_index":index, "gateway":hop}


def destination(address):
    index = dword()
    if get_index(int.from_bytes(socket.inet_aton(address), "little"), c.byref(index)):
        raise OSError("Route lookup unavailable")
    return {"quality":"observed", "address":address, "index":index.value}


def echo(address):
    from ipaddress import IPv4Address, IPv4Network
    target = IPv4Address(address)
    if address != "127.0.0.1" and not any(target in IPv4Network(n) for n in
            ("10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16")):
        raise ValueError("Echo outside approved scope")
    handle = open_echo()
    if handle in (None, c.c_void_p(-1).value):
        raise c.WinError(c.get_last_error())
    try:
        answers = []
        payload = c.create_string_buffer(32)
        for _ in range(3):
            buf = c.create_string_buffer(256)
            n = send_echo(handle, int.from_bytes(target.packed, "little"), payload, 32,
                          None, buf, len(buf), 800)
            status = dword.from_buffer(buf, 4).value if n else (c.get_last_error() or -1)
            label = {0:"Success", 11010:"TimedOut", 11002:"DestinationNetworkUnreachable",
                     11003:"DestinationHostUnreachable", 11004:"DestinationProtocolUnreachable",
                     11005:"DestinationPortUnreachable"}.get(status, "Unavailable")
            answers.append({"status":label, "ms":dword.from_buffer(buf, 8).value if n and status == 0 else None})
        return answers
    finally:
        close_echo(handle)
