"""Injected Responses protocol faults. Never used in the pilot."""
import json
import time

from .cost import MODEL

MODES = frozenset((
    "ok", "events_first", "block", "timeout", "rate", "redirect", "disconnect", "no_usage",
    "partial_usage", "multi", "unknown", "malformed", "duplicate_field", "foreign", "repeat_id",
    "refusal", "empty", "incomplete", "text", "other", "no_reasoning_state", "cause", "omit",
    "replay", "extra", "wrong_model", "out_of_scope", "bad_status", "oversize", "no_call",
))


def call(body, mode, turn):
    history = body["input"]
    previous = [item for item in history if item.get("type") == "function_call_output"]
    items = [json.loads(p["output"]) for p in previous]
    names = {tool["name"] for tool in body["tools"]}
    args = {}
    if not items:
        name = "summary"
    elif "events" in names and mode == "events_first":
        name = "events"
    elif "coverage" in names:
        name = "coverage"
    elif "events" in names:
        name = "events"
    elif "window" in names:
        name = "window"
        a, b = next(item["focus"] for item in items if item["focus"])
        args = dict(start=a, end=b+1 if mode == "out_of_scope" else b)
    else:
        name = "finish"
        limits = sorted({k for item in items for k in item["limits"]})
        args = dict(refs=[item["ref"] for item in items], interpretation="insufficient" if limits else "observations",
                    advice="narrow_range" if limits else "compare_audio",
                    limits=limits+["icmp_only", "outage_duration_unknown"])
        if mode == "foreign":
            args["refs"][0] = "r000000000000"
        if mode == "cause":
            args["interpretation"] = "blame_isp"
        if mode == "omit":
            args["limits"] = ["icmp_only"]
    if mode == "unknown":
        name = "unlisted_tool"
    if mode == "replay" and items:
        name = "summary"
    if mode == "extra":
        args["path"] = "not-a-path"
    raw = {"malformed": "{", "duplicate_field": '{"start":1,"start":2}'}.get(mode, json.dumps(args))
    return dict(type="function_call", name=name, arguments=raw, status="completed",
                call_id="external_" + "x"*48 + str(1 if mode == "repeat_id" else turn))


def reply(request, body, mode, turn, httpx):
    if mode == "block":
        time.sleep(30)
    if mode == "timeout":
        raise httpx.ReadTimeout("synthetic")
    if mode == "disconnect":
        raise httpx.ReadError("synthetic")
    if mode == "rate":
        return httpx.Response(429, json={"error": {"message": "synthetic"}})
    if mode == "redirect":
        return httpx.Response(307, headers={"Location": "/v1/unexpected"})
    history = body["input"]
    # Prove exact pairing and stateless replay after SDK serialization.
    if len(history) != 1 + 3*(turn-1):
        raise ValueError("history")
    for i in range(1, turn):
        reason, function, result = history[3*i-2:3*i+1]
        if (reason["encrypted_content"] != "simulated_opaque_" + str(i)
                or function["call_id"] != "external_" + "x"*48 + str(i)
                or result["type"] != "function_call_output" or result["call_id"] != function["call_id"]):
            raise ValueError("association")
    item = call(body, mode, turn)
    opaque = dict(type="reasoning", id="rs_" + str(turn), summary=[],
                  encrypted_content="simulated_opaque_" + str(turn))
    if mode == "no_reasoning_state":
        del opaque["encrypted_content"]
    if mode == "oversize":
        opaque["encrypted_content"] = "x"*65537
    message = dict(type="message", id="m1", role="assistant", status="completed", content=[
        dict(type="refusal", refusal="synthetic") if mode == "refusal" else
        dict(type="output_text", annotations=[], text="untrusted")
    ])
    items = {"multi": [item, item], "empty": [], "no_call": [opaque],
             "refusal": [message], "text": [message], "other": [dict(type="unexpected"), item]}
    usage = dict(input_tokens=420*turn, output_tokens=100, total_tokens=420*turn+100,
                 input_tokens_details=dict(cached_tokens=0), output_tokens_details=dict(reasoning_tokens=20))
    if mode == "partial_usage":
        del usage["total_tokens"]
    result = dict(id="resp_fixture", object="response", created_at=1,
                  status={"incomplete": "incomplete", "bad_status": "failed"}.get(mode, "completed"),
                  output=items.get(mode, [opaque, item]), model="other" if mode == "wrong_model" else MODEL,
                  service_tier="default", usage=None if mode == "no_usage" else usage)
    return httpx.Response(200, json=result)
