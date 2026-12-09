"""Responses API over the project's pinned HTTPX. One fixed origin, no SDK retries or tools."""
import asyncio
from hashlib import sha256
import hmac
import json
import math
import os
import re

import httpx

from reporting.grounded import INPUT_LIMIT, OUTPUT_LIMIT, LOCAL_METRICS, encoded, verify_transfer
from reporting import investigation, rag
from reporting.provider import ProviderFailure, Reply, strict_object

URL = "https://api.openai.com/v1/responses"
BODY_LIMIT = 24576
ENVELOPE_LIMIT = 65536
OUTPUT_TOKENS = 1536
# Standard text token prices, USD per million, verified 2026-12-03.
RATES = {"gpt-5.4-mini-2026-03-17": (.75, .075, 4.50), "gpt-5.4-2026-03-05": (2.50, .25, 15.0)}


def valid_model(model):
    return isinstance(model,str) and re.fullmatch(r"(?:gpt-|o[1-9](?:-|$))[a-z0-9.-]{0,74}",model) is not None


def body_for(bundle,model,*,with_rag=False,expected_choices=None):
    if not valid_model(model) or len(bundle)>INPUT_LIMIT:
        raise ValueError("Invalid model or input size.")
    try:
        data=json.loads(bundle,object_pairs_hook=strict_object)
        verify_transfer(data)
        if any(f["metric"] in LOCAL_METRICS for f in data["facts"].values()):
            raise ValueError("Extended observations are local only.")
    except (KeyError,TypeError,OverflowError,RecursionError) as exc:
        raise ValueError("Unsupported outbound evidence.") from exc
    wire=investigation.wire_input(data)
    if with_rag:
        context=rag.retrieve(data)
        if expected_choices is not None and context.choices != expected_choices:
            raise ValueError("Knowledge changed during request preparation.")
        contract=rag.schema(context)
        wire["choices"]=context.choices
        instruction,name=rag.INSTRUCTION,"knowledge_differential_v1"
    else:
        contract=investigation.schema(data)
        instruction,name=investigation.INSTRUCTION,"grounded_diagnostic_v4_1"
    body=encoded(dict(model=model,store=False,service_tier="default",max_output_tokens=OUTPUT_TOKENS,
                      instructions=instruction,input=encoded(wire).decode("utf-8"),
                      text=dict(format=dict(type="json_schema",name=name,strict=True,schema=contract))))
    if len(body)>BODY_LIMIT:
        raise ValueError("Request exceeds byte limit.")
    return body


def approval(body,source,max_requests):
    return sha256(encoded([source,max_requests])+b"\n"+body).hexdigest()


def retry_delay(response):
    # A long or date-based Retry-After is left to a later authorized invocation.
    try:
        delay=float(response.headers.get("retry-after","0.5"))
        return max(.1,delay) if math.isfinite(delay) and 0<=delay<=2 else None
    except ValueError:
        return None


def http_failure(response,data):
    status=response.status_code
    error=data.get("error",{}) if isinstance(data,dict) else {}
    code=error.get("code") if isinstance(error,dict) else None
    if status in (401,403):
        return ProviderFailure("authentication" if status==401 else "permission_denied")
    if (code in ("insufficient_quota","billing_hard_limit_reached") or
            isinstance(error,dict) and error.get("type")=="insufficient_quota"):
        return ProviderFailure("quota_exhausted")
    if status==404 or code=="model_not_found":
        return ProviderFailure("model_unavailable")
    if status==429 or status in (500,502,503,504):
        return ProviderFailure("rate_limit" if status==429 else "upstream_error",retry_delay(response))
    return ProviderFailure("request_rejected")


def receipt(data):
    model=data.get("model")
    model=model if valid_model(model) else None
    usage=data.get("usage")
    usage=usage if isinstance(usage,dict) else {}
    def tokens(n):
        return n if type(n) is int and 0<=n<=10**9 else None
    incoming,outgoing=map(tokens,(usage.get("input_tokens"),usage.get("output_tokens")))
    details=usage.get("input_tokens_details")
    cached=tokens(details.get("cached_tokens")) if isinstance(details,dict) else None
    cost=None
    if (model in RATES and data.get("service_tier")=="default" and None not in (incoming,outgoing,cached)
            and cached<=incoming):
        a,b,c=RATES[model]
        cost=((incoming-cached)*a+cached*b+outgoing*c)/1_000_000
    return incoming,outgoing,cost,model


def parse_response(data):
    if not isinstance(data,dict):
        raise ProviderFailure("response_envelope")
    billed=receipt(data)
    def failed(code):
        return Reply(b"",*billed,error=code)
    if data.get("status")=="incomplete":
        return failed("incomplete")
    if data.get("status")!="completed" or data.get("error") is not None:
        return failed("response_failed")
    output=data.get("output")
    if not isinstance(output,list) or not billed[-1]:
        return failed("response_envelope")
    texts=[]
    for item in output:
        if not isinstance(item,dict):
            return failed("response_envelope")
        if item.get("type")=="reasoning":
            continue
        if (item.get("type")!="message" or item.get("role")!="assistant" or item.get("status")!="completed"
                or not isinstance(item.get("content"),list)):
            return failed("response_envelope")
        for part in item["content"]:
            if not isinstance(part,dict):
                return failed("response_envelope")
            if part.get("type")=="refusal":
                return failed("refusal")
            if part.get("type")!="output_text" or type(part.get("text")) is not str:
                return failed("response_envelope")
            texts.append(part["text"])
    if len(texts)!=1:
        return failed("response_envelope")
    try:
        content=texts[0].encode("utf-8")
    except UnicodeError:
        return failed("response_encoding")
    return Reply(content,*billed) if len(content)<=OUTPUT_LIMIT else failed("output_limit")


class _ResponsesHTTP:
    """Fixed-origin transport shared by two separately authorized callers."""

    def __init__(self, transport=None):
        self.transport = transport
        self.requests = 0

    async def _send(self, body, model, timeout, *, credential=None):
        simulated=isinstance(self.transport,httpx.MockTransport)
        if not simulated and ("CI" in os.environ or "GITHUB_ACTIONS" in os.environ):
            raise ProviderFailure("disabled_in_ci")
        key="fixture-only" if simulated else (credential() if credential is not None else os.environ.get("OPENAI_API_KEY"))
        if not key or not re.fullmatch(r"[!-~]{1,512}",key):
            raise ProviderFailure("key_unavailable")
        headers={"Authorization":"Bearer "+key,"Content-Type":"application/json","Accept-Encoding":"identity"}
        try:
            async with asyncio.timeout(timeout), httpx.AsyncClient(
                    transport=self.transport,timeout=httpx.Timeout(min(15,timeout),connect=3,pool=2,write=3),
                    trust_env=False,follow_redirects=False) as client:
                self.requests+=1
                async with client.stream("POST",URL,content=body,headers=headers) as response:
                    if response.headers.get("content-encoding","identity").lower()!="identity":
                        raise ProviderFailure("unsupported_encoding")
                    buf=bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=4096):
                        if len(buf)+len(chunk)>ENVELOPE_LIMIT:
                            raise ProviderFailure("response_limit")
                        buf.extend(chunk)
                    try:
                        data=json.loads(buf,object_pairs_hook=strict_object)
                    except (ValueError,RecursionError):
                        if response.is_success:
                            raise ProviderFailure("envelope_invalid_json") from None
                        data={}
                    if not response.is_success:
                        raise http_failure(response,data)
                    reply=parse_response(data)
                    if (reply.model and reply.model!=model and not re.fullmatch(
                            re.escape(model)+r"-\d{4}-\d{2}-\d{2}",reply.model)):
                        return Reply(b"",reply.input_tokens,reply.output_tokens,reply.cost_usd,
                                     reply.model,error="unexpected_model")
                    return reply
        except (httpx.ConnectTimeout,httpx.ConnectError):
            raise ProviderFailure("connect_failure",.25) from None
        except (httpx.TimeoutException,TimeoutError):
            raise ProviderFailure("timeout") from None
        except httpx.HTTPError:
            raise ProviderFailure("transport_error") from None


class OpenAIProvider(_ResponsesHTTP):
    def __init__(self, *, source, approved_digest, max_requests=1, transport=None, with_rag=False):
        if max_requests not in (1,2) or not re.fullmatch("[a-f0-9]{64}",approved_digest or ""):
            raise ValueError("Preview and approve the exact request first.")
        self.source=source
        self.approved_digest=approved_digest
        self.max_requests=max_requests
        super().__init__(transport)
        self.with_rag=with_rag

    async def complete(self,request,config):
        if self.with_rag:
            try:
                rag.verify_synthetic(json.loads(request),self.source)
            except (TypeError,KeyError,ValueError,IndexError):
                raise ProviderFailure("synthetic_only") from None
        body=body_for(request,config.model,with_rag=self.with_rag)
        if not hmac.compare_digest(approval(body,self.source,self.max_requests),self.approved_digest):
            raise ProviderFailure("transfer_not_approved")
        if self.requests>=self.max_requests:
            raise ProviderFailure("request_budget")
        return await self._send(body, config.model, config.timeout)
