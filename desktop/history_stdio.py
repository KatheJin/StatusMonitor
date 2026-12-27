"""Dedicated read-only MCP over stdio. No listeners and no report-tool fallback."""
import json
import re

from desktop.history_read import Unavailable, require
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
        schema("get_monitoring_history", "Up to eight minutes per page. Send next as cursor with "
               "unchanged arguments. Offsets in seconds. Statistics apply only to scanned.", page),
        schema("get_incidents", "Up to 15 minutes per page. Offsets in seconds. Narrow the window "
               "if truncated. For before/during/after send alias, start, end and margin only.",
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


def handle(store, method, params):
    if method == "ping":
        return {}
    if method == "tools/list":
        require(not params.keys()-{"_meta"})
        return {"tools": tools()}
    require(method == "tools/call" and not params.keys()-{"_meta", "name", "arguments"})
    try:
        name = params.get("name")
        args = params.get("arguments", {})
        require(type(args) is dict, "invalid")
        value = store.read(name, args)
        return {"isError": False, "content": [{"type": "text", "text": json_text(value)}]}
    except Unavailable as error:
        code = str(error)
        if code not in ("archive_busy", "narrow_window", "read_timeout", "stale_cursor",
                        "rate_limited", "missing_granularity", "unknown_tool", "invalid"):
            code = "authorization_unavailable"
        return {"isError": True, "content": [{"type": "text", "text": code}]}


def serve_history(store, source, sink):
    """Sequential requests, bounded input and a single writer. No server log on stdout."""
    state = "new"
    while line := source.readline(FRAME+1):
        if len(line) > FRAME or not line.endswith(b"\n"):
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
                    state = "ready"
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
                state = "starting"
            else:
                require(state == "ready")
                result = handle(store, method, params)
            reply = {"result": result}
        except Exception:
            reply = {"error": {"code": -32600, "message": "Invalid request"}}
        frame = json_text(dict(reply, id=ident, jsonrpc="2.0")).encode("ascii")
        if len(frame) > 32768:
            return 7
        sink.write(frame+b"\n")
        sink.flush()
    return 0
