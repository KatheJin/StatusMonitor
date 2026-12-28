"""Static allow-list and a single read path. No executable tool descriptions."""
from hashlib import sha256
import re

from reporting.evidence_query import Error, Query, query, resolve
from .types import Observation, Reply, Signal, ToolCall, ToolSpec, wire


READ = ("start", "end", "roles", "grain")
HISTORY = (ToolSpec("history", READ), ToolSpec("events", READ + ("limit",)),
           ToolSpec("status"), ToolSpec("knowledge"))
DRILL = (ToolSpec("gateway"), ToolSpec("dns"), ToolSpec("http"))
CODES = {
    "gateway": ("reply", "timeout", "unknown", "unavailable"),
    "dns": ("resolved", "timeout", "unknown", "unavailable"),
    "http": ("200", "503", "timeout", "unknown", "unavailable"),
    "status": ("available", "unsampled", "unknown", "unavailable"),
    "knowledge": ("review_timeline",),
}


class Stop(Exception):
    def __init__(self, state, code):
        self.state = state
        self.code = code


def catalog(scope):
    g = scope.authority.selected
    if scope.local:
        specs = (ToolSpec("summary"),)
        if g.finest == 1 and "events" in g.fields:
            specs += (ToolSpec("events"), ToolSpec("window", ("start", "end")))
        return specs
    specs = tuple(s for s in HISTORY if s.name != "events" or
                  ("events" in g.fields and g.finest == 1))
    return specs + DRILL if scope.rehearsal is True and "gateway" in g.roles else specs


def validate(call, specs, grant, ids, seen):
    if (type(call) is not ToolCall or type(call.call_id) is not str
            or not re.fullmatch(r"[A-Za-z0-9_-]{1,32}", call.call_id)
            or call.call_id in ids or type(call.name) is not str):
        raise Stop("rejected", "invalid_call")
    spec = next((s for s in specs if s.name == call.name), None)
    if spec is None:
        raise Stop("rejected", "unlisted")
    if type(call.args) is not tuple or len(call.args) > len(spec.parameters):
        raise Stop("rejected", "bad_args")
    args = {}
    for entry in call.args:
        if type(entry) is not tuple or len(entry) != 2 or type(entry[0]) is not str:
            raise Stop("rejected", "bad_args")
        key, value = entry
        if key not in spec.parameters or key in args or value is None:
            raise Stop("rejected", "bad_args")
        args[key] = value
    op = "events" if call.name == "events" else "summary"
    if call.name == "window" and set(args) != {"start", "end"}:
        raise Stop("rejected", "bad_args")
    request = Query(op, grant.alias, **args)
    window = resolve(grant, request)
    if type(window) is Error:
        raise Stop("rejected", window.value)
    # Changing a page cap cannot turn a repeat into a new investigation.
    signature = ("summary" if call.name == "window" else call.name, window)
    if signature in seen:
        raise Stop("rejected", "repeat")
    return request, signature


def bounded(result, byte_limit):
    if len(wire(result)) > byte_limit:
        raise Stop("tool_error", "too_large")
    return result


def invoke(call, request, window, scope, registry, wait, byte_limit):
    auth = scope.authority
    if scope.local:
        wait(0)
        reading = registry.reader.observe(auth, call, window, wait)
        wait(0)
        return bounded(reading, byte_limit)
    item = None
    role = call.name
    if call.name in ("history", "events"):
        wait(registry.read_delay_ms)
        value = query(auth, registry.reader, request)
        role = "selection"
        source = "synthetic-icmp"
        if type(value) is Error:
            if value == Error.DENIED:
                raise Stop("rejected", value.value)
            if value not in (Error.EMPTY, Error.GRAIN, Error.INCOMPARABLE):
                raise Stop("timeout" if value == Error.TIMEOUT else "tool_error", value.value)
            status = value.value
            limits = (status,)
        else:
            item = value
            status, limits = "read", item.data.limits
            if item.data.truncated:
                limits += ("truncated",)
    else:
        try:
            reply = registry.simulate(call, wait)
        except Stop:
            wait(0)
            raise Stop("tool_error", "internal") from None
        if type(reply) is not Reply or any(type(v) is not str for v in
                                           (reply.name, reply.call_id, reply.status)):
            raise Stop("tool_error", "malformed")
        if len(wire(reply)) > byte_limit:
            raise Stop("tool_error", "too_large")
        if (reply.call_id, reply.name) != (call.call_id, call.name):
            raise Stop("tool_error", "mismatch")
        status = reply.status
        if status not in CODES[call.name]:
            raise Stop("tool_error", "malformed")
        source = "synthetic-" + call.name
        limits = ("advice_only",) if call.name == "knowledge" else ("fixture_only",)
    ref = item.ref if item else sha256(wire((auth.selected.generation, window, source, status))).hexdigest()
    signal = Signal(ref, window.alias, window.start, window.end, role, status)
    result = Observation(call.call_id, call.name, source, signal, limits, item)
    return bounded(result, byte_limit)
