"""Optional async provider boundary. Only a local mock is wired into the CLI."""
import asyncio
from dataclasses import dataclass
import json
import math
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
        if not self.model or len(self.model)>100 or not 0<self.timeout<=10 or self.retries not in (0,1):
            raise ValueError("Invalid provider configuration.")


@dataclass(frozen=True)
class Reply:
    content: bytes
    input_tokens: int
    output_tokens: int
    cost_usd: float | None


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
                 metadata="provider"):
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
    if len(payload)>MAX_INPUT_BYTES:
        meta["reason"]="input_limit"
        return result
    for attempt in range(config.retries+1):
        meta["attempts"]+=1
        try:
            reply=await asyncio.wait_for(provider.complete(payload,config),timeout=config.timeout)
        except (TimeoutError,ConnectionError):
            usage["complete"]=False
            meta["reason"]="transient_provider_failure"
            if attempt<config.retries:
                continue
            return result
        except Exception:
            usage["complete"]=False
            meta["reason"]="provider_unavailable"
            return result
        try:
            if not isinstance(reply,Reply) or any(type(n) is not int or n<0 for n in (reply.input_tokens,reply.output_tokens)):
                raise ValueError()
            if reply.cost_usd is not None and (type(reply.cost_usd) not in (float,int) or
                                               not math.isfinite(reply.cost_usd) or reply.cost_usd<0):
                raise ValueError()
            usage["input_tokens"]+=reply.input_tokens
            usage["output_tokens"]+=reply.output_tokens
            if reply.cost_usd is None:
                usage["complete"]=False
            else:
                usage["known_cost_usd"]+=reply.cost_usd
            if type(reply.content) is not bytes or len(reply.content)>MAX_OUTPUT_BYTES:
                raise ValueError()
            answer=json.loads(reply.content)
            apply_answer(result,answer)
        except (TypeError,ValueError,RecursionError,OverflowError):
            usage["complete"]=False
            meta["reason"]="invalid_response"
            return result
        meta.pop("reason",None)
        meta["status"]=status
        return result
