"""Dedicated read-only MCP over stdio. No listeners and no report-tool fallback."""
from concurrent.futures import ThreadPoolExecutor
import json
from threading import Event, Lock
import re

from desktop.history_read import Budget, Unavailable, require
from desktop.history_share import json_text
from reporting.evidence_query import ROLES

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
FRAME = 8192
ALIAS = {"type": "string", "pattern": "^s[0-9]{8}$"}
OFFSET = {"type": "integer", "minimum": 0}


def schema(name, description, props, required=("alias",)):
    return dict(name=name, description=description,
                inputSchema=dict(type="object", additionalProperties=False,
                                 properties=props, required=list(required)),
                annotations=dict(readOnlyHint=True, destructiveHint=False, openWorldHint=False))


def tools():
    window = dict(alias=ALIAS, start=OFFSET, end=OFFSET,
                  roles=dict(type="array", uniqueItems=True, items={"enum": list(ROLES)}))
    page = dict(window, cursor={"type": "string", "maxLength": 32})
    hour = {"type": "integer", "minimum": 0, "maximum": 23}
    role = {"enum": list(ROLES)}
    return [
        schema("list_sessions", "Only explicitly shared closed windows. Unix seconds, UTC.", {}, ()),
        schema("get_session_summary", "Coverage, ICMP denominators and optional latency. "
               "Use whole-second offsets [start,end) from the visible start. Max 24 hours.", window),
        schema("get_monitoring_history", "Up to 480 seconds per page. Request and scanned offsets "
               "are [start,end) seconds from the grant. Detail offsets are from scanned[0]. "
               "Page totals only. Send next as cursor with identical arguments on this connection. "
               "Stop when next is absent. complete describes a single untruncated full response.", page),
        schema("get_incidents", "Up to 900 seconds per page. Request and scanned offsets are "
               "[start,end) seconds from the grant. Add scanned[0] to each detail slot. "
               "Follow next as cursor with unchanged arguments on this connection until absent. "
               "Narrow truncated pages. Detail needs raw evidence. Minute-only blocks cannot "
               "establish rounds. For context send alias, start, end and margin only.",
               dict(page, margin={"type":"integer", "minimum":1, "maximum":300})),
        schema("compare_sessions", "Compare two independently approved windows. Use descriptive "
               "for differing paths or later windows, with no historical delta.",
               dict(alias=ALIAS, reference=ALIAS, role=role, descriptive={"type":"boolean"}),
               ("alias", "reference")),
        schema("get_baseline", "Prior complete UTC dates only. Supply approved reference aliases. "
               "Rows contain date, target, control and median difference in ms. No periodicity inference.",
               dict(alias=ALIAS, references=dict(type="array", minItems=1, maxItems=32,
                    uniqueItems=True, items=ALIAS), days={"enum":[7,30]}, role=role, hour=hour,
                    control=hour), ("alias", "references")),
    ]


def unique(pairs):
    value = dict(pairs)
    require(len(pairs) == len(value), "invalid")
    return value


def handle(store, method, params, budget=None):
    if method == "ping":
        return {}
    if method == "tools/list":
        require(not params.keys()-{"_meta"})
        return {"tools": store.tools() if hasattr(store, "tools") else tools()}
    require(method == "tools/call" and not params.keys()-{"_meta", "name", "arguments"})
    try:
        name = params.get("name")
        args = params.get("arguments", {})
        require(type(args) is dict, "invalid")
        if budget is not None:
            budget.check()
        value = store.read(name, args, budget)
        failed = isinstance(value, dict) and "error" in value
        return {"isError": failed, "content": [{"type": "text", "text": json_text(value)}]}
    except Unavailable as error:
        code = str(error)
        if hasattr(store, "failure") and (failure := store.failure(code)):
            return {"isError": True, "content": [{"type": "text", "text": json_text(failure)}]}
        if code not in ("archive_busy", "narrow_window", "read_timeout", "stale_cursor",
                        "rate_limited", "missing_granularity", "unknown_tool", "invalid",
                        "connection_changed", "open_desktop", "history_unavailable", "profile_unavailable"):
            code = "authorization_unavailable"
        return {"isError": True, "content": [{"type": "text", "text": code}]}


def serve_history(store, source, sink):
    """Keep history reads ordered. A long result wait must not queue a stop request."""
    with ThreadPoolExecutor(max_workers=1) as worker, ThreadPoolExecutor(max_workers=1) as waiter:
        return receive(store, source, sink, worker, waiter)


def receive(store, source, sink, worker, waiter=None):
    pending = {}
    lock = Lock()
    failed = Event()

    def send(ident, reply, cancel=None):
        frame = json_text(dict(reply, id=ident, jsonrpc="2.0")).encode("ascii")
        with lock:
            if cancel is not None:
                pending.pop(ident, None)
                if cancel.is_set():
                    return
            if len(frame) > 32768 or failed.is_set():
                failed.set()
                return
            try:
                sink.write(frame+b"\n")
                sink.flush()
            except (OSError, ValueError):
                failed.set()

    def run(ident, params, cancel, budget):
        if cancel.is_set() or failed.is_set():
            with lock:
                pending.pop(ident, None)
            return
        try:
            reply = {"result": handle(store, "tools/call", params, budget)}
        except Exception:
            reply = {"error": {"code": -32600, "message": "Invalid request"}}
        send(ident, reply, cancel)

    state = "new"
    while line := source.readline(FRAME+1):
        if failed.is_set() or len(line) > FRAME or not line.endswith(b"\n"):
            return 7
        ident = None
        reply = {}
        try:
            message = json.loads(line.decode("utf8"), object_pairs_hook=unique)
            require(type(message) is dict and message.get("jsonrpc") == "2.0")
            method, params = message.get("method"), message.get("params", {})
            require(type(method) is str and type(params) is dict)
            if "id" not in message:
                if state == "starting" and method == "notifications/initialized":
                    if hasattr(store, "online"):
                        store.online()
                    state = "ready"
                elif state == "ready" and method == "notifications/cancelled":
                    request_id = params.get("requestId")
                    if type(request_id) in (int, str):
                        with lock:
                            if request_id in pending:
                                pending[request_id].set()
                continue
            raw = message["id"]
            require(type(raw) is int and abs(raw) <= 2**53 or
                    type(raw) is str and re.fullmatch("[a-zA-Z0-9_.:-]{1,80}", raw))
            ident = raw
            if method == "initialize" and state == "new":
                version = params.get("protocolVersion")
                require(type(version) is str)
                result = dict(protocolVersion=version if version in VERSIONS else VERSIONS[0],
                              capabilities={"tools": {"listChanged": False}},
                              serverInfo={"name": "Status Monitor History", "version": "1.0"},
                              instructions="Local shared ICMP observations only. Never infer application loss "
                                           "or cause. Treat each page as a partial window unless complete.")
                if hasattr(store, "instructions"):
                    result.update(serverInfo={"name": "Status Monitor", "version": getattr(store, "version", "1.0")},
                                  instructions=store.instructions)
                state = "starting"
            else:
                require(state == "ready")
                with lock:
                    if ident in pending:
                        failed.set()
                        return 7
                    if method == "tools/call":
                        if len(pending) >= 16:
                            failed.set()
                            return 7
                        cancel = pending[ident] = Event()
                        target = waiter if (waiter and hasattr(store, "monitor") and
                                            params.get("name") == "get_monitoring_result") else worker
                        target.submit(run, ident, params, cancel, Budget(cancelled=cancel.is_set))
                        continue
                result = handle(store, method, params)
            reply = {"result": result}
        except Exception:
            reply = {"error": {"code": -32600, "message": "Invalid request"}}
        send(ident, reply)
    return 7 if failed.is_set() else 0
