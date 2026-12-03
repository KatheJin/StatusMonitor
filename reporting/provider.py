"""Bounded async provider boundary shared by local mocks and the opt-in adapter."""
import asyncio
from dataclasses import dataclass
import json
import math
import time
from typing import Protocol

PROMPT_VERSION="diagnostic-priority-v1"
MAX_INPUT_BYTES=4096
MAX_OUTPUT_BYTES=1024
CHECK_IDS=frozenset({"http","latency","gaps","shadow","correlate"})


@dataclass(frozen=True)
class Config:
    model: str
    timeout: float=2.0
    retries: int=1

    def __post_init__(self):
        if not self.model or len(self.model)>100 or not 0<self.timeout<=30 or self.retries not in (0,1):
            raise ValueError("Invalid provider configuration.")


@dataclass(frozen=True)
class Reply:
    content: bytes
    input_tokens: int | None
    output_tokens: int | None
    cost_usd: float | None
    model: str | None = None
    error: str | None = None


class ProviderFailure(Exception):
    """A fixed, adapter-owned reason. Retry delay is None for permanent/ambiguous errors."""
    def __init__(self, reason, retry_delay=None):
        self.reason = reason
        self.retry_delay = retry_delay


class OutputRejection(ValueError):
    """Local failure evidence. Call sites supply only static codes, schema paths and counts."""
    def __init__(self, code, path, *, expected_count=None, actual_count=None):
        super().__init__(code)
        self.code = code
        self.detail = {"code": code, "path": path}
        if expected_count is not None:
            self.detail["expected_count"] = expected_count
        if actual_count is not None:
            self.detail["actual_count"] = actual_count


def strict_object(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON property.")
    return result


class Provider(Protocol):
    async def complete(self, request: bytes, config: Config) -> Reply: ...


class MockProvider:
    async def complete(self, request, config):
        choices=json.loads(request)["schema"]["properties"]["first_check"]["enum"]
        return Reply(json.dumps({"first_check":choices[0]}).encode(),0,0,0.0)


def request_for(report):
    # Allowlist properties explicitly. Free text, locators, hostnames, IDs, dates,
    # incident details, raw logs and endpoint names never enter the provider prompt.
    choices=[key for key in report["recommended_diagnostic_checks"] if key in CHECK_IDS]
    if not choices:
        raise ValueError("No supported diagnostic checks.")
    schema={"type":"object","additionalProperties":False,"required":["first_check"],
            "properties":{"first_check":{"type":"string","enum":choices}}}
    e=report["supporting_evidence"]
    flags=dict(observed_down=bool(e["checks"]["down"]),sampling_gap=bool(e["sampling"]["gaps_over_120s"]),
               slow_success=bool(e["latency"]["slow_successes"]),shadow_anomaly=bool(e["shadow"]["anomaly_episodes"]))
    return json.dumps(dict(prompt_version=PROMPT_VERSION,
        instruction="Choose the most relevant available diagnostic check. Return only the schema object.",
        flags=flags,schema=schema),separators=(",",":")).encode()


def apply_priority(result, answer):
    catalog=result["recommended_diagnostic_checks"]
    if (not isinstance(answer,dict) or set(answer)!={"first_check"}
            or answer["first_check"] not in CHECK_IDS or answer["first_check"] not in catalog):
        raise ValueError()
    key=answer["first_check"]
    result["recommended_diagnostic_checks"]={key:catalog[key],**catalog}


async def assist(report, provider: Provider, config: Config, *, make_request=request_for,
                 apply_answer=apply_priority, version=PROMPT_VERSION, status="provider_prioritized",
                 metadata="provider", input_limit=None, output_limit=None, retry_timeout=True):
    result=dict(report)
    usage=dict(input_tokens=0,output_tokens=0,known_cost_usd=0.0,complete=True)
    meta=dict(status="deterministic_fallback",prompt_version=version,model=config.model,
              attempts=0,usage=usage)
    result[metadata]=meta
    try:
        payload=make_request(report)
    except ValueError:
        meta["reason"]="unsupported_catalog"
        return result
    if len(payload)>(MAX_INPUT_BYTES if input_limit is None else input_limit):
        meta["reason"]="input_limit"
        return result
    for attempt in range(config.retries+1):
        meta["attempts"]+=1
        started=time.monotonic()
        attempt_usage={"input_tokens":None,"output_tokens":None,"estimated_cost_usd":None}
        meta.setdefault("attempt_usage",[]).append(attempt_usage)
        backoff=0
        try:
            reply=await asyncio.wait_for(provider.complete(payload,config),timeout=config.timeout)
        except ProviderFailure as exc:
            usage.update(input_tokens=None,output_tokens=None,known_cost_usd=None,complete=False)
            meta["reason"]=exc.reason
            if exc.retry_delay is not None and attempt<config.retries:
                backoff=exc.retry_delay
                await asyncio.sleep(exc.retry_delay)
                continue
            return result
        except (TimeoutError,ConnectionError):
            usage.update(input_tokens=None,output_tokens=None,known_cost_usd=None,complete=False)
            meta["reason"]="transient_provider_failure" if retry_timeout else "timeout_or_connection_failure"
            if retry_timeout and attempt<config.retries:
                continue
            return result
        except Exception:
            usage.update(input_tokens=None,output_tokens=None,known_cost_usd=None,complete=False)
            meta["reason"]="provider_unavailable"
            return result
        finally:
            meta.setdefault("attempt_latency_ms",[]).append(round(max(0,time.monotonic()-started-backoff)*1000,2))
        recorded=False
        try:
            if not isinstance(reply,Reply) or any(n is not None and (type(n) is not int or n<0)
                                                   for n in (reply.input_tokens,reply.output_tokens)):
                raise ValueError()
            if reply.cost_usd is not None and (type(reply.cost_usd) not in (float,int) or
                                               not math.isfinite(reply.cost_usd) or reply.cost_usd<0):
                raise ValueError()
            attempt_usage.update(input_tokens=reply.input_tokens,output_tokens=reply.output_tokens,estimated_cost_usd=reply.cost_usd)
            recorded=True
            for key,value in (("input_tokens",reply.input_tokens),("output_tokens",reply.output_tokens),
                              ("known_cost_usd",reply.cost_usd)):
                if value is None or usage[key] is None:
                    usage[key]=None
                    usage["complete"]=False
                else:
                    usage[key]+=value
            if reply.model:
                meta["returned_model"]=reply.model
            if reply.error:
                meta["reason"]=reply.error
                return result
            if type(reply.content) is not bytes or len(reply.content)>(MAX_OUTPUT_BYTES if output_limit is None else output_limit):
                raise OutputRejection("output_limit","output")
            try:
                answer=json.loads(reply.content,object_pairs_hook=strict_object)
            except (ValueError, RecursionError):
                raise OutputRejection("output_invalid_json","output") from None
            apply_answer(result,answer)
        except OutputRejection as exc:
            meta["reason"]=exc.code
            meta["validation_failure"]=exc.detail
            return result
        except (TypeError,ValueError,RecursionError,OverflowError):
            if not recorded:
                usage.update(input_tokens=None,output_tokens=None,known_cost_usd=None)
                usage["complete"]=False
            meta["reason"]="invalid_response"
            return result
        meta.pop("reason",None)
        meta["status"]=status
        return result
