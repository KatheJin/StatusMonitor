"""Strict local observation contract. Only catalogued fields leave the collector."""
from dataclasses import asdict, dataclass
from datetime import datetime
from hashlib import sha256
import json
import math
from pathlib import Path
import re

from reporting.evidence import utc

VERSION = "monitor-evidence-v1"
OUTCOMES = ("http_ok", "http_redirect", "http_status_error", "dns_failure", "tcp_failure",
            "tls_failure", "request_timeout", "protocol_error")
MAX_RECORDS = 8192
MAX_BYTES = 4 * 1024 * 1024
# Metric: (source, allowed component, unit, upper bound)
CATALOG = {
    "cpu": ("windows", "host", "%", 100),
    "available_memory": ("windows", "host", "B", None),
    "physical_adapters": ("windows", "host", "adapters", None),
    "disk_read": ("windows", "disk-total", "B/s", None),
    "disk_write": ("windows", "disk-total", "B/s", None),
    "disk_queue": ("windows", "disk-total", "requests", None),
    "disk_read_ops": ("windows", "disk-total", "operations", None),
    "disk_write_ops": ("windows", "disk-total", "operations", None),
    "read_latency": ("windows", "disk-total", "ms/op", None),
    "write_latency": ("windows", "disk-total", "ms/op", None),
    "rx": ("windows", "nic", "B/s", None),
    "tx": ("windows", "nic", "B/s", None),
    "rx_capacity": ("windows", "nic", "bit/s", None),
    "tx_capacity": ("windows", "nic", "bit/s", None),
    "link_up": ("windows", "nic", "bool", 1),
    "rx_discards": ("windows", "nic", "packets/s", None),
    "tx_discards": ("windows", "nic", "packets/s", None),
    "rx_errors": ("windows", "nic", "packets/s", None),
    "tx_errors": ("windows", "nic", "packets/s", None),
    "rx_discard_total": ("windows", "nic", "packets", None),
    "tx_discard_total": ("windows", "nic", "packets", None),
    "rx_error_total": ("windows", "nic", "packets", None),
    "tx_error_total": ("windows", "nic", "packets", None),
    "process_cpu": ("windows", "process", "% of one CPU", None),
    "process_read": ("windows", "process", "B/s", None),
    "process_write": ("windows", "process", "B/s", None),
    "suspend": ("power_log", "host", "event", 1),
    "resume": ("power_log", "host", "event", 1),
    "unclean_boot": ("power_log", "host", "event", 1),
    "target_probe_result": ("network_probe", "probe", "outcome", 7),
    "target_probe_http_status": ("network_probe", "probe", "status", 599),
    "control_probe_result": ("network_probe", "probe", "outcome", 7),
    "context_probe_result": ("network_probe", "probe", "outcome", 7),
    "control_reachable": ("control", "path", "bool", 1),
    "up": ("prometheus", "job", "bool", 1),
    "model_ready": ("prometheus", "ai", "bool", 1),
    "backlog": ("prometheus", "ai", "checks", None),
    "container_cpu": ("docker_stats", "container", "% of one CPU", None),
    "container_memory": ("docker_stats", "container", "% of limit", 100),
}
REASONS = {"ok": {None}, "missing": {"unavailable", "no_operations", "no_previous", "no_events"},
           "stale": {"long_gap", "clock_discontinuity"}, "unsupported": {"not_supported"},
           "reset": {"counter_decreased", "interface_changed"}}
REASONS["missing"].update({"process_unavailable", "process_changed", "scope_mismatch"})
COMPONENTS = {"path":{"external-control","isolated-control"}, "container":{"api","worker","ai","db"},
              "job":{"api","worker","ai"}}


def moment(value):
    return utc(datetime.fromisoformat(value))


@dataclass(frozen=True)
class Signal:
    id: str
    source: str
    scope: str
    event_at: str
    observed_at: str
    metric: str
    value: float | int | None
    unit: str
    interval_s: float
    quality: str
    reason: str | None


def signal(metric, scope, at, observed, value, interval=0, quality="ok", reason=None):
    source, component, unit, ceiling = CATALOG[metric]
    valid_scope = (bool(re.fullmatch(r"nic-[a-f0-9]{12}", scope)) if component == "nic"
                   else bool(re.fullmatch(r"proc-(?:[a-f0-9]{12}|unknown)", scope)) if component == "process"
                   else bool(re.fullmatch(r"(?:windows|docker|host)-(?:loopback|docker|gateway|lan|external)-[a-f0-9]{12}",scope)) if component=="probe"
                   else scope in COMPONENTS.get(component,{component}))
    if not valid_scope or quality not in REASONS or reason not in REASONS[quality]:
        raise ValueError("Invalid observation metadata.")
    at, observed = utc(at), utc(observed)
    if at > observed or type(interval) not in (int, float) or not math.isfinite(interval) or interval < 0:
        raise ValueError("Invalid observation clock.")
    if quality == "ok":
        if (unit in {"B/s","ms/op","packets/s","operations"} or metric == "process_cpu") and not 0 < interval <= 60:
            raise ValueError("Unbounded or absent counter interval.")
        if (type(value) not in (int, float) or not math.isfinite(value) or value < 0
                or (ceiling is not None and value > ceiling)
                or (unit in {"bool", "event"} and value not in (0, 1))
                or (unit == "event" and value != 1)):
            raise ValueError("Invalid observation value.")
        if unit=="outcome" and type(value) is not int:
            raise ValueError("Invalid outcome code.")
    elif value is not None:
        raise ValueError("Only valid measurements carry values.")
    stamp = at.isoformat()
    identity = sha256(f"{source}/{scope}/{metric}/{stamp}".encode()).hexdigest()[:24]
    return Signal("e-"+identity, source, scope, stamp, observed.isoformat(), metric, value, unit,
                  interval, quality, reason)


def decode(data):
    if not isinstance(data, dict) or set(data) != {"version", "records"} or data["version"] != VERSION:
        raise ValueError("Unsupported evidence file.")
    rows = data["records"]
    if type(rows) is not list or len(rows) > MAX_RECORDS:
        raise ValueError("Invalid record count.")
    result = []
    seen = set()
    series = set()
    try:
        for row in rows:
            item = signal(row["metric"], row["scope"], moment(row["event_at"]), moment(row["observed_at"]),
                          row["value"], row["interval_s"], row["quality"], row["reason"])
            if item.source in {"prometheus","network_probe"} or asdict(item) != row or item.id in seen:
                raise ValueError("Invalid or repeated evidence.")
            seen.add(item.id)
            series.add((item.metric,item.scope))
            if len(series)>128:
                raise ValueError("Too many distinct series.")
            result.append(item)
    except (KeyError, TypeError, AttributeError, OverflowError) as exc:
        raise ValueError("Invalid evidence record.") from exc
    return result


def read_capture(path):
    with Path(path).open("rb") as stream:
        raw = stream.read(MAX_BYTES + 1)
    if len(raw) > MAX_BYTES:
        raise ValueError("Evidence file too large.")
    return decode(json.loads(raw))


def write_capture(path, records):
    data = {"version": VERSION, "records": [asdict(r) for r in records]}
    decode(data)
    raw = json.dumps(data, separators=(",", ":"), allow_nan=False)
    if len(raw.encode()) > MAX_BYTES:
        raise ValueError("Evidence file too large.")
    with Path(path).open("x", encoding="utf-8") as target:
        target.write(raw)
