"""Windows desktop sampler. No WMI processes, adapter names or hardware addresses."""
import ctypes as c
from ctypes import wintypes as w
import math
import time

from reporting.host import sampled_rate
from reporting import windows_network as net

kernel = c.WinDLL("kernel32", winmode=0x800)
pdh = c.WinDLL("pdh", winmode=0x800)
U = c.c_ulonglong
D = w.DWORD
P = c.c_void_p


class Memory(c.Structure):
    _fields_ = [("length", D), ("load", D), ("total", U), ("available", U), ("rest", U * 5)]


class Row(c.Structure):
    # MIB_IF_ROW2, including the trailing queue length for correct table stride.
    _fields_ = [
        ("luid", U), ("index", D), ("guid", c.c_byte * 16), ("names", w.WCHAR * 514),
        ("length", D), ("addresses", c.c_byte * 64), ("mtu", D), ("kind", D),
        ("media", D * 5), ("flags", c.c_ubyte), ("oper", D), ("admin", D), ("connect", D),
        ("network", c.c_byte * 16), ("connection", D), ("tx_link", U), ("rx_link", U),
        ("rx", U), ("in_packets", U * 3), ("rx_errors", U), ("in_other", U * 4),
        ("tx", U), ("out_packets", U * 3), ("tx_errors", U), ("tail", U * 4),
    ]


class Table(c.Structure):
    _fields_ = [("count", D), ("first", Row)]


get_table = net.bind("GetIfTable2", D, c.POINTER(P))
free_table = net.bind("FreeMibTable", None, P)


def physical(*, identity=False):
    ptr = P()
    if get_table(c.byref(ptr)):
        raise OSError("interface_table")
    try:
        header = Table.from_address(ptr.value)
        if header.count > 4096 or c.sizeof(Row) != 1352:
            raise ValueError("interface_format")
        rows = (Row * header.count).from_address(ptr.value + Table.first.offset)
        if identity:
            # Only the monitoring route guard uses this identity. Never persist the raw GUID.
            return {r.index: (r.luid, bytes(r.network)) for r in rows
                    if r.oper == 1 and r.flags & 1 and r.kind in (6, 71) and not r.flags & 18}
        return {r.index: dict(rx=r.rx, tx=r.tx, rx_errors=r.rx_errors, tx_errors=r.tx_errors,
                              up=r.oper == 1, rx_link=speed(r.rx_link), tx_link=speed(r.tx_link))
                for r in rows if r.flags & 1 and r.kind in (6, 71) and not r.flags & 18}
    finally:
        free_table(ptr)


def speed(value):
    return value if 0 < value < 2**63 else None


class Value(c.Structure):
    _fields_ = [("status", D), ("number", c.c_double)]


DISK = {"disk_read": "Disk Read Bytes/sec", "disk_write": "Disk Write Bytes/sec",
        "read_latency": "Avg. Disk sec/Read", "write_latency": "Avg. Disk sec/Write",
        "reads": "Disk Reads/sec", "writes": "Disk Writes/sec"}


class Counters:
    def __init__(self):
        self.previous = None
        self.query = P()
        self.handles = {}
        if not pdh.PdhOpenQueryW(None, 0, c.byref(self.query)):
            for name, label in DISK.items():
                handle = P()
                path = "\\PhysicalDisk(_Total)\\" + label
                if not pdh.PdhAddEnglishCounterW(self.query, path, 0, c.byref(handle)):
                    self.handles[name] = handle
        self.disk_ready = False

    def close(self):
        if self.query:
            pdh.PdhCloseQuery(self.query)
            self.query = P()

    def sample(self, cadence, reset):
        now = time.monotonic()
        old, cpu, cards = self.previous, None, {}
        gap = now - old[0] if old else 0
        valid = old and not reset and 0 < gap <= cadence * 1.5
        idle, system, user = U(), U(), U()
        values = dict(cpu=None, available_memory=None, **dict.fromkeys(DISK))
        if kernel.GetSystemTimes(c.byref(idle), c.byref(system), c.byref(user)):
            cpu = (system.value + user.value, idle.value)
            if valid and old[1]:
                total, free = (a - b for a, b in zip(cpu, old[1]))
                if total > 0 and 0 <= free <= total:
                    values["cpu"] = round(100 * (1 - free / total), 2)
        memory = Memory(length=c.sizeof(Memory))
        if kernel.GlobalMemoryStatusEx(c.byref(memory)):
            values["available_memory"] = memory.available
        ready = bool(self.query and not pdh.PdhCollectQueryData(self.query))
        if valid and self.disk_ready and ready:
            for name, counter in self.handles.items():
                out = Value()
                if not pdh.PdhGetFormattedCounterValue(counter, 0x200, None, c.byref(out)):
                    if out.status in (0, 1) and math.isfinite(out.number) and out.number >= 0:
                        values[name] = out.number
            for op in ("read", "write"):
                key = op + "_latency"
                if values[key] is not None:
                    values[key] = values[key] * 1000 if values[op + "s"] else None
        self.disk_ready = ready
        try:
            cards = physical()
        except (OSError, ValueError):
            pass
        interfaces = []
        for index, card in sorted(cards.items())[:16]:
            prev = old[2].get(index, {}) if valid else {}
            detail = dict(card, index=index)
            for field in ("rx", "tx", "rx_errors", "tx_errors"):
                rate, q, _ = sampled_rate(card[field], prev.get(field), gap, cadence * 1.5, None, None)
                detail[field + "_rate"] = rate
                detail[field + "_quality"] = q
            interfaces.append(detail)
        for field in ("rx", "tx"):
            rates = [d[field + "_rate"] for d in interfaces if d["up"]]
            values[field] = sum(rates) if rates and None not in rates and len(cards) <= 16 else None
        self.previous = now, cpu, cards
        return dict(values=values, interfaces=interfaces, truncated=len(cards) > 16,
                    interval=round(gap, 3) if valid else None)
