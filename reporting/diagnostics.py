"""Build once, preview the exact wire body, and apply a validated diagnostic atomically."""
import hmac
import json
import time

import httpx
from reporting.grounded import INPUT_LIMIT, OUTPUT_LIMIT, VERSION, check_shape, encoded, packet
from reporting.investigation import DiagnosticMock, OUTPUT_CONTRACT, PROMPT, schema, validate
from reporting.openai_provider import URL, OpenAIProvider, approval, body_for, valid_model
from reporting.provider import Config, OutputRejection, assist


async def diagnostic(report,mode,model,source,max_requests=1,digest=None,*,transport=None):
    meta=dict(mode=mode,model=model if mode=="mock" or valid_model(model) else None,prompt_version=PROMPT,evidence_version=VERSION,
              validation="not_run",structured_validity=None,fallback=True,real_llm_report=False,external_requests=0,
              origin=source[0],output_contract_version=OUTPUT_CONTRACT)
    if source[0]=="synthetic":
        meta["case"]=source[-1]
    result={**report,"diagnostic_run":meta,"provider":{"status":"deterministic_fallback","attempts":0}}
    try:
        p=packet(report)
        payload=encoded(p.data)
        if len(payload)>INPUT_LIMIT:
            raise ValueError()
        if mode in {"preview","openai"}:
            body=body_for(payload,model)
            expected=approval(body,source,max_requests)
            if mode=="preview":
                return dict(mode="transfer_preview",url=URL,body=json.loads(body),body_bytes=len(body),
                            approval_sha256=expected,max_requests=max_requests,external_requests=0,
                            prompt_version=PROMPT,evidence_version=VERSION,output_contract_version=OUTPUT_CONTRACT)
            if not hmac.compare_digest(expected,digest or ""):
                meta["reason"]="transfer_not_approved"
                return result
            provider=OpenAIProvider(source=source,approved_digest=digest,max_requests=max_requests,transport=transport)
        elif mode=="mock":
            provider=DiagnosticMock()
        else:
            raise ValueError()
    except (ValueError,TypeError,OverflowError,KeyError):
        if mode=="preview":
            raise ValueError("Cannot build a safe transfer preview.") from None
        meta["reason"]="invalid_input_or_budget"
        return result

    def apply(target,answer):
        try:
            check_shape(answer, schema(p.data))
            meta["raw_schema_valid"] = True
        except OutputRejection:
            meta["raw_schema_valid"] = False
        try:
            diagnosis, repairs = validate(p,answer)
            target["grounded_diagnosis"] = diagnosis
            meta.update(raw_contract_pass=not repairs, normalized_contract_pass=True, repairs=repairs)
        except OutputRejection as exc:
            meta["structured_validity"]=meta["raw_schema_valid"]
            meta.update(raw_contract_pass=False, normalized_contract_pass=False)
            raise
        meta["structured_validity"]=meta["raw_schema_valid"]

    started=time.monotonic()
    out=await assist(result,provider,Config(model,30,max_requests-1),make_request=lambda _:payload,
                     apply_answer=apply,version=PROMPT,status="validated",metadata="diagnostic_provider",
                     input_limit=INPUT_LIMIT,output_limit=OUTPUT_LIMIT,retry_timeout=False)
    receipt=out["diagnostic_provider"]
    valid=receipt["status"]=="validated"
    live=mode=="openai" and not isinstance(transport,httpx.MockTransport)
    out["provider"]={"status":receipt["status"],"attempts":receipt["attempts"]}
    meta.update(validation="passed" if valid else "failed_or_unavailable",fallback=not valid,
                real_llm_report=live and valid,external_requests=provider.requests if live else 0,
                elapsed_ms=round((time.monotonic()-started)*1000,2))
    if "reason" in receipt:
        meta["reason"]=receipt["reason"]
        if receipt["reason"]=="output_invalid_json":
            meta["structured_validity"]=False
            meta.update(raw_schema_valid=False, raw_contract_pass=False, normalized_contract_pass=False)
    return out
