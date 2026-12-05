"""Fixed-origin research transport. Preserve visible segments, never private reasoning or headers."""

import asyncio
import json
import os
import re
from decimal import Decimal

import httpx

from demo.ablation.prepare import URL
from demo.ablation.requests import MODEL
from demo.ablation_v2.protocol import TIMEOUT
from reporting.openai_provider import http_failure
from reporting.provider import strict_object

# Well above 3,072 normal tokens and the previous 8 KiB text ceiling. Stream-bound the
# whole identity-encoded envelope; a missing/oversized envelope must retain its reservation.
ENVELOPE_BYTES = 8 * 1024 * 1024


class UnknownReceipt(Exception):
    pass


def extract(data, http_status, request_id=None):
    if not isinstance(data, dict):
        raise UnknownReceipt("invalid_envelope")
    usage = data.get("usage")
    usage = usage if isinstance(usage, dict) else {}

    def number(key, detail=None):
        src = usage.get(detail) if detail else usage
        val = src.get(key) if isinstance(src, dict) else None
        return val if type(val) is int and 0 <= val <= 10**9 else None

    incoming, outgoing = number("input_tokens"), number("output_tokens")
    cached = number("cached_tokens", "input_tokens_details")
    reasoning = number("reasoning_tokens", "output_tokens_details")

    def code(value):
        return value if isinstance(value, str) and re.fullmatch(r"[A-Za-z0-9_.:-]{1,200}", value) else None

    model = code(data.get("model"))
    status = code(data.get("status"))
    err = data.get("error")
    outputs = data.get("output")
    segments = []
    message_states = []
    shape_ok = isinstance(outputs, list)
    for item in outputs if isinstance(outputs, list) else []:
        if isinstance(item, dict) and item.get("type") == "reasoning":
            continue
        if not isinstance(item, dict) or item.get("type") != "message" or item.get("role") != "assistant":
            shape_ok = False
            continue
        parts = item.get("content")
        message_states.append(code(item.get("status")))
        shape_ok = shape_ok and item.get("status") == "completed" and isinstance(parts, list)
        for part in parts if isinstance(parts, list) else []:
            if not isinstance(part, dict):
                shape_ok = False
                continue
            kind = part.get("type")
            field = {"output_text": "text", "refusal": "refusal"}.get(kind) if isinstance(kind, str) else None
            if field and isinstance(part.get(field), str):
                segments.append({"type": kind, "text": part[field]})
            else:
                shape_ok = False
    visible = "".join(s["text"] for s in segments if s["type"] == "output_text")
    incomplete = data.get("incomplete_details")
    cost = None
    if (
        model == MODEL
        and data.get("service_tier") == "default"
        and None not in (incoming, outgoing, cached)
        and cached <= incoming
    ):
        cost = str(
            (Decimal(".75") * (incoming - cached) + Decimal(".075") * cached + Decimal("4.5") * outgoing)
            / 1_000_000
        )
    usage_consistent = (reasoning is None or outgoing is None or reasoning <= outgoing) and (
        cached is None or incoming is None or cached <= incoming
    )
    complete = (
        200 <= http_status < 300
        and status == "completed"
        and model == MODEL
        and err is None
        and shape_ok
        and len(segments) == 1
        and segments[0]["type"] == "output_text"
        and bool(visible)
    )
    return dict(
        http_status=http_status,
        request_id=code(request_id),
        response_id=code(data.get("id")),
        server_status=status,
        incomplete_reason=code(incomplete.get("reason")) if isinstance(incomplete, dict) else None,
        error_code=code(err.get("code")) if isinstance(err, dict) else None,
        model=model,
        service_tier=code(data.get("service_tier")),
        input_tokens=incoming,
        output_tokens=outgoing,
        reasoning_tokens=reasoning,
        cached_input_tokens=cached,
        cost_usd=cost,
        usage_consistent=usage_consistent,
        segments=segments,
        message_states=message_states,
        visible_text=visible,
        partial=status == "incomplete" or "incomplete" in message_states,
        complete=complete,
    )


async def fetch(client, body, key):
    try:
        async with asyncio.timeout(TIMEOUT):
            async with client.stream(
                "POST",
                URL,
                content=body,
                headers={
                    "Authorization": "Bearer " + key,
                    "Content-Type": "application/json",
                    "Accept-Encoding": "identity",
                },
            ) as response:
                if response.headers.get("content-encoding", "identity").lower() != "identity":
                    raise UnknownReceipt("unsupported_encoding")
                buf = bytearray()
                async for part in response.aiter_bytes(chunk_size=65536):
                    if len(buf) + len(part) > ENVELOPE_BYTES:
                        raise UnknownReceipt("envelope_limit")
                    buf.extend(part)
                try:
                    envelope = json.loads(buf, object_pairs_hook=strict_object)
                except (ValueError, RecursionError):
                    raise UnknownReceipt("unreadable_envelope") from None
                receipt = extract(envelope, response.status_code, response.headers.get("x-request-id"))
                if not response.is_success:
                    receipt["rejection"] = http_failure(response, envelope).reason
                return receipt
    except (httpx.HTTPError, TimeoutError):
        raise UnknownReceipt("transport_or_timeout") from None


def operator_key():
    if os.name != "nt" or "CI" in os.environ or "GITHUB_ACTIONS" in os.environ:
        raise ValueError("Only an independently authorized Windows operator may dispatch")
    key = os.environ.get("OPENAI_API_KEY", "")
    if not re.fullmatch(r"[!-~]{1,512}", key):
        raise ValueError("Operator credential unavailable")
    return key
