"""Bounded synchronous MCP adapter. No database, sampling or native-command surface."""
import json
import os
import re
import sys
from time import sleep

VERSIONS = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")
START = "start_monitoring"
STATUS = "get_monitoring_status"
STOP = "stop_monitoring"
REQUEST = r"^[A-Za-z0-9_-]{1,64}$"
TASK = r"^[0-9a-f]{32}$"
PRESETS = ("loopback", "network60", "network900")
FRAME = 8192


def tools(label, version):
    def schema(name, desc, key, pattern):
        props = {key: dict(type="string", pattern=pattern)}
        if name == START:
            props["preset"] = dict(type="string", enum=list(PRESETS))
        return dict(name=name, description=desc, annotations=dict(readOnlyHint=name == STATUS,
                    destructiveHint=name == STOP, openWorldHint=name == START),
                    inputSchema=dict(type="object", properties=props, required=[key], additionalProperties=False))
    return [
        schema(START, "Start the single desktop-approved plan. Match connection " + label +
               " with the user first. Retry only identical arguments. MCP " + version, "request_id", REQUEST),
        schema(STATUS, "Check this connection's task without reading evidence.", "task_id", TASK),
        schema(STOP, "Request stop of this connection's task. Poll until terminal.", "task_id", TASK),
    ]


def valid(name, args):
    if type(args) is not dict:
        return False
    if name == START:
        return (not set(args)-{"request_id", "preset"} and isinstance(args.get("request_id"), str)
                and re.fullmatch(REQUEST, args["request_id"]) and args.get("preset", "loopback") in PRESETS)
    return (name in (STATUS, STOP) and set(args) == {"task_id"} and isinstance(args["task_id"], str)
            and re.fullmatch(TASK, args["task_id"]))


def safe(value):
    if type(value) is dict and set(value) == {"error"} and value["error"] in (
            "approval_required", "invalid", "not_owned", "conflict", "wrong_plan", "consumed"):
        return value
    if (type(value) is dict and set(value) == {"task_id", "state", "elapsed_seconds", "duration_seconds",
                                               "remaining_seconds", "progress", "reason"}
            and valid(STATUS, {"task_id": value["task_id"]})
            and value["state"] in ("running", "stopping", "draining", "complete", "stopped", "failed")
            and value["reason"] in ("", "complete", "stopped", "storage", "reconfirm", "clock", "interrupted")
            and all(type(value[k]) is int and 0 <= value[k] <= 900
                    for k in ("elapsed_seconds", "duration_seconds", "remaining_seconds", "progress"))):
        return value
    raise ConnectionError


class Protocol:
    def __init__(self, label, call):
        if not isinstance(label, str) or not re.fullmatch("[0-9a-f]{12}", label):
            raise ValueError
        self.label, self.call, self.state = label, call, "new"

    def handle(self, message):
        if type(message) is not dict or message.get("jsonrpc") != "2.0":
            raise ValueError
        method, params = message.get("method"), message.get("params", {})
        if type(params) is not dict or not isinstance(method, str):
            raise ValueError
        if "id" not in message:
            if method == "notifications/initialized" and self.state == "starting":
                self.state = "ready"
            return None
        ident = message["id"]
        if not (type(ident) is int and abs(ident) <= 2**53 or
                isinstance(ident, str) and re.fullmatch("[A-Za-z0-9_.:-]{1,80}", ident)):
            raise ValueError
        if method == "initialize" and self.state == "new" and isinstance(params.get("protocolVersion"), str):
            v = params["protocolVersion"]
            self.version = v if v in VERSIONS else VERSIONS[0]
            result = dict(protocolVersion=self.version,
                          serverInfo=dict(name="Status Monitor Control", version="1.0"),
                          capabilities={"tools": {"listChanged": False}},
                          instructions="Verify connection " + self.label + " on the desktop. No history rights.")
            self.state = "starting"
        elif method == "ping":
            result = {}
        elif self.state == "ready" and method == "tools/list" and not set(params)-{"_meta"}:
            result = {"tools": tools(self.label, self.version)}
        elif self.state == "ready" and method == "tools/call":
            name, args = params.get("name"), params.get("arguments", {})
            value = {"error": "invalid"}
            if not set(params)-{"_meta", "name", "arguments"} and valid(name, args):
                value = safe(self.call(name, args))
            result = dict(isError="error" in value, content=[dict(type="text", text=json.dumps(value))])
        else:
            return dict(jsonrpc="2.0", id=ident, error=dict(code=-32601, message="Unavailable"))
        return dict(jsonrpc="2.0", id=ident, result=result)


def run():
    import msvcrt
    from desktop import control_pipe as pipe
    from desktop.activity import active

    source = msvcrt.get_osfhandle(sys.stdin.fileno())
    with pipe.client() as (handle, verify), active():
        hello = pipe.receive(handle, verify)
        seq = 0

        def call(name, args):
            nonlocal seq
            seq += 1
            verify()
            pipe.send(handle, dict(nonce=hello["nonce"], seq=seq, name=name, args=args))
            reply = pipe.receive(handle, verify)
            if reply.get("seq") != seq:
                raise ConnectionError
            return reply["result"]

        protocol = Protocol(hello["pair"], call)
        buffer = b""
        while True:
            try:
                verify()
                pipe.available(handle)
                size = pipe.available(source)
            except ConnectionError:
                # Desktop revoked, exited, or the STDIO client closed its end.
                return 0
            if not size:
                sleep(.05)
                continue
            chunk = os.read(sys.stdin.fileno(), min(size, FRAME+1))
            if not chunk:
                return 0
            buffer += chunk
            while b"\n" in buffer:
                line, buffer = buffer.split(b"\n", 1)
                if len(line) >= FRAME:
                    return 7
                reply = protocol.handle(json.loads(line.decode("utf8"), object_pairs_hook=pipe.unique))
                if reply is not None:
                    sys.stdout.buffer.write(json.dumps(reply).encode("ascii")+b"\n")
                    sys.stdout.buffer.flush()
            if len(buffer) >= FRAME:
                return 7
