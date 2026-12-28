"""Optional synthetic protocol lab. Not in the desktop manifest. No network transport."""
import json
import os
import re

import httpx
from openai import APIError, APITimeoutError, OpenAI, RateLimitError

from .local import QUESTIONS, claims
from .types import DecisionError, Finish, ToolCall, wire

URL = "https://fixture.invalid/v1/"


def check(ok):
    if not ok:
        raise DecisionError("invalid_action")


def unique(pairs):
    value = dict(pairs)
    check(len(value) == len(pairs))
    return value


def schemas(view):
    def function(name, fields):
        return dict(type="function", name=name, strict=True,
                    parameters=dict(type="object", properties=fields,
                                    additionalProperties=False, required=list(fields)))

    w = view.scope
    limits = dict(start=dict(type="integer", minimum=w.start, maximum=w.end-1),
                  end=dict(type="integer", minimum=w.start+1, maximum=w.end))
    result = []
    for spec in view.tools:
        check(spec.name in ("summary", "events", "window"))
        result.append(function(spec.name, limits if spec.name == "window" else {}))
    if view.observations:
        refs = [o.signal.ref for o in view.observations]
        result.append(function("finish", dict(
            refs=dict(type="array", items=dict(type="string", enum=refs), minItems=1, maxItems=len(refs)),
            advice=dict(type="string", enum=["compare_audio"]))))
    return result


def minimal(item):
    check(item.source == "synthetic")
    return dict(ref=item.signal.ref, limits=item.limits, joint=item.joint, unknown=item.unknown,
                gateway_losses=item.gateway_losses, focus=item.focus)


class MockResponses:
    """Use once, in an isolated test interpreter, with an injected in-memory HTTP transport."""
    def __init__(self, transport):
        check(type(transport) is httpx.MockTransport)
        check(not any(k.startswith("OPENAI_") for k in os.environ))
        self.transport = transport
        self.usage = []
        self.ids = set()
        self.items = []
        self.awaiting = None
        self.finished = False

    def __enter__(self):
        check(not self.finished)
        client = httpx.Client(transport=httpx.MockTransport(self.handle),
                              follow_redirects=False, trust_env=False)
        self.client = OpenAI(api_key="fixture-only", base_url=URL, max_retries=0,
                             http_client=client, timeout=3)
        return self

    def __exit__(self, *exc):
        self.finished = True
        self.items.clear()
        self.ids.clear()
        self.awaiting = None
        self.client.close()

    def handle(self, request):
        check(request.method == "POST" and str(request.url) == URL+"responses")
        check(request.headers["Authorization"] == "Bearer fixture-only")
        check(len(request.content) <= 32768)
        response = self.transport.handle_request(request)
        check(len(response.content) <= 16384)
        return response

    def decide(self, view, wait):
        wait(0)
        check(not self.finished and view.question in QUESTIONS)
        if not self.items:
            check(not view.observations)
            self.items.append(dict(role="user", content=view.question))
        else:
            check(len(view.observations) == len(self.ids))
            last = view.observations[-1]
            check((last.call_id, last.name) == self.awaiting)
            self.items.append(dict(type="function_call_output", call_id=last.call_id,
                                   output=wire(minimal(last)).decode()))
        tools = schemas(view)
        wait(0)
        try:
            response = self.client.responses.create(
                model="offline-fixture", store=False, parallel_tool_calls=False,
                tools=tools, tool_choice="required", input=self.items,
                timeout=min(view.remaining.step_ms, view.remaining.total_ms)/1000)
        except RateLimitError:
            raise DecisionError("rate_limit") from None
        except APITimeoutError:
            raise DecisionError("provider_timeout") from None
        except APIError:
            raise DecisionError("transport") from None
        wait(0)
        tokens = getattr(response.usage, "total_tokens", None)
        self.usage.append(tokens if type(tokens) is int and tokens >= 0 else None)
        check(response.status == "completed" and not response.error and len(response.output) == 1)
        item = response.output[0]
        check(item.type == "function_call" and item.status in (None, "completed"))
        check(not getattr(item, "namespace", None) and not getattr(item, "caller", None))
        ident, name, raw = item.call_id, item.name, item.arguments
        check(type(ident) is str and re.fullmatch("[A-Za-z0-9_-]{1,32}", ident) and ident not in self.ids)
        check(name in {tool["name"] for tool in tools})
        check(type(raw) is str and len(raw.encode()) <= 1024)
        try:
            args = json.loads(raw, object_pairs_hook=unique)
        except (ValueError, RecursionError):
            raise DecisionError("invalid_action") from None
        check(type(args) is dict)
        self.ids.add(ident)
        if name == "finish":
            check(set(args) == {"refs", "advice"} and args["advice"] == "compare_audio")
            check(args["refs"] == [o.signal.ref for o in view.observations])
            self.finished = True
            return Finish(claims(view.observations))
        if name == "window":
            check(set(args) == {"start", "end"} and all(type(n) is int for n in args.values()))
            check(view.scope.start <= args["start"] < args["end"] <= view.scope.end)
            check(view.observations and view.observations[-1].focus == (args["start"], args["end"]))
        else:
            check(not args)
        self.items.append(dict(type="function_call", name=name, call_id=ident, arguments=raw))
        self.awaiting = (ident, name)
        return ToolCall(ident, name, tuple(args.items()))
