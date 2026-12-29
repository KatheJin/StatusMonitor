"""One Responses turn. The only outbound tool result is this explicit projection."""
import json
import re
from secrets import token_hex

from reporting.agent.types import ToolCall, wire
from .cost import Closed, MODEL, MAX_OUTPUT

INSTRUCTIONS = (
    "Investigate only this synthetic saved ICMP selection. Propose one function per turn. "
    "Offsets in seconds from selection start; [start,end) excludes end. Gateway every second; "
    "step is both references' interval in seconds. Each lane counts scheduled samples. "
    "joint counts rounds when both references failed in the same slot. Unknown gateway samples "
    "were missing or unavailable, not failed probes. failed includes timeout and unreachable. "
    "focus is a verified half-open range. periods contain inclusive first and last scheduled seconds. "
    "gateway_seconds lists non-reply offsets. matched is the gateway breakdown on joint rounds. "
    "null means unknown. "
    "Cite all short refs once and preserve each distinct limit plus icmp_only and "
    "outage_duration_unknown. Evidence limitations require insufficient and narrow_range. "
    "Never infer cause, exact outage length or application/audio loss. For causal questions "
    "use cause_unknown. Otherwise report observations. Suggest comparing independent audio "
    "evidence when the data permit. No free text."
)
DESCRIPTIONS = {
    "summary": "Inspect selected lane counts, joint rounds, cadence and resolution.",
    "events": "Locate joint and gateway failures in the selection. Detail cap 32.",
    "coverage": "Break down gateway samples on joint rounds, distinguishing missing from failed.",
    "window": "Verify a located focus in the same archive. Use exactly its half-open offsets.",
    "finish": "Submit cited observations, bounded interpretation, limitations and advice.",
}
LIMITS = ("icmp_only", "outage_duration_unknown", "empty", "incomplete", "roles", "narrow",
          "truncated", "missing_block", "boundary", "mixed", "minute", "none")
END = {
    "refs": dict(type="array", items=dict(type="string"), minItems=1, maxItems=5),
    "limits": dict(type="array", items=dict(type="string", enum=list(LIMITS)), minItems=2, maxItems=7),
    "interpretation": dict(type="string", enum=["observations", "insufficient", "cause_unknown"]),
    "advice": dict(type="string", enum=["compare_audio", "narrow_range"]),
}


def schema(name):
    props = {}
    if name == "window":
        props = {k: dict(type="integer", minimum=0, maximum=3600) for k in ("start", "end")}
    elif name == "finish":
        props = END
    return dict(type="function", name=name, description=DESCRIPTIONS[name], strict=True,
                parameters=dict(type="object", properties=props, required=list(props), additionalProperties=False))


def projection(item):
    return dict(ref=item.signal.ref, start=item.signal.start, end=item.signal.end, step=item.step,
                resolution=item.resolution, lanes=item.lanes, joint=item.joint, unknown=item.unknown,
                failed=item.gateway_losses, focus=item.focus, matched=item.matched, limits=item.limits,
                periods=item.periods, gateway_seconds=item.gateway_seconds)


def pairs(pairs):
    if len(dict(pairs)) != len(pairs):
        raise Closed("duplicate_field")
    return dict(pairs)


def parse(raw):
    if type(raw) is not str or len(raw) > 3072:
        raise Closed("arguments")
    try:
        obj = json.loads(raw, object_pairs_hook=pairs, parse_constant=lambda _: None)
    except (ValueError, RecursionError):
        raise Closed("arguments") from None
    if type(obj) is not dict:
        raise Closed("arguments")
    return obj


def identifier(value):
    if type(value) is not str or not re.fullmatch("[A-Za-z0-9_-]{1,160}", value):
        raise Closed("identifier")
    return value


class Conversation:
    """Discard the entire object after one run. Never serialize this state to a log."""
    def __init__(self):
        self.prefix = token_hex(6)
        self.inputs = []
        self.ids = set()
        self.pending = None
        self.turns = 0
        self.expecting = False

    def request(self, view):
        if self.expecting or self.turns != len(view.observations):
            raise Closed("association")
        if not self.inputs:
            self.inputs.append(dict(role="user", content=wire(dict(
                question=view.question, start=0, end=view.scope.end)).decode()))
        else:
            observation = view.observations[-1]
            if self.pending is None:
                raise Closed("association")
            local, external, name = self.pending
            if (local, name) != (observation.call_id, observation.name):
                raise Closed("association")
            self.inputs.append(dict(type="function_call_output", call_id=external,
                                    output=wire(projection(observation)).decode()))
            self.pending = None
        self.expecting = True
        return dict(model=MODEL, instructions=INSTRUCTIONS, input=list(self.inputs),
                    tools=[schema(spec.name) for spec in view.tools], tool_choice="required",
                    parallel_tool_calls=False, store=False, service_tier="default",
                    include=["reasoning.encrypted_content"], max_output_tokens=MAX_OUTPUT)

    def take_id(self, value):
        if identifier(value) in self.ids:
            raise Closed("duplicate_id")
        self.ids.add(value)
        return value

    def accept(self, response):
        if not self.expecting:
            raise Closed("association")
        self.expecting = False
        if response.get("status") == "incomplete":
            raise Closed("truncated_output")
        if response.get("status") != "completed" or response.get("error") is not None:
            raise Closed("response_failed")
        items = response.get("output")
        if type(items) is not list or not items:
            raise Closed("empty_output")
        if not all(type(item) is dict for item in items):
            raise Closed("protocol")
        calls = [i for i in items if i.get("type") == "function_call"]
        for i in items:
            if i.get("type") == "message":
                if any(p.get("type") == "refusal" for p in i.get("content", []) if type(p) is dict):
                    raise Closed("refusal")
                raise Closed("unexpected_text")
        if len(calls) != 1:
            raise Closed("multiple_calls" if calls else "no_call")
        for item in items:
            if item.get("status") not in (None, "completed"):
                raise Closed("truncated_output")
            if item.get("type") == "reasoning":
                opaque = item.get("encrypted_content")
                if (type(opaque) is not str or not 0 < len(opaque) <= 65536 or
                        item.get("summary") != [] or item.get("content")):
                    raise Closed("reasoning_protocol")
                self.inputs.append(dict(type="reasoning", id=self.take_id(item.get("id")),
                                        summary=[], encrypted_content=opaque))
            elif item.get("type") == "function_call":
                if item.get("id") is not None:
                    self.take_id(item["id"])
                if item.get("namespace") or item.get("caller") not in (None, {"type": "direct"}):
                    raise Closed("protocol")
                external = self.take_id(item.get("call_id"))
                name = identifier(item.get("name"))
                args = parse(item.get("arguments"))
                self.inputs.append(dict(type="function_call", name=name, arguments=item["arguments"],
                                        call_id=external))
            else:
                raise Closed("unexpected_item")
        self.turns += 1
        local = self.prefix + "_" + str(self.turns)
        self.pending = None if name == "finish" else (local, external, name)
        return ToolCall(local, name, tuple(args.items()))
