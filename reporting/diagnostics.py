"""Build once, preview the exact wire body, and apply a validated diagnostic atomically."""
import hmac
import json
import time

import httpx
from reporting import rag
from reporting.grounded import INPUT_LIMIT, OUTPUT_LIMIT, VERSION, check_shape, encoded, packet
from reporting.investigation import DiagnosticMock, OUTPUT_CONTRACT, PROMPT, schema, validate
from reporting.openai_provider import URL, OpenAIProvider, approval, body_for, valid_model
from reporting.provider import Config, OutputRejection, assist


async def diagnostic(report,mode,model,source,max_requests=1,digest=None,*,transport=None,with_rag=False):
    prompt, contract = (rag.PROMPT, rag.OUTPUT_CONTRACT) if with_rag else (PROMPT, OUTPUT_CONTRACT)
    meta=dict(mode=mode,model=model if mode=="mock" or valid_model(model) else None,prompt_version=prompt,evidence_version=VERSION,
              validation="not_run",structured_validity=None,fallback=True,real_llm_report=False,external_requests=0,
              origin=source[0],output_contract_version=contract)
    if source[0]=="synthetic":
        meta["case"]=source[-1]
    result={**report,"diagnostic_run":meta,"provider":{"status":"deterministic_fallback","attempts":0}}
    result.pop("grounded_diagnosis", None)
    result.pop("diagnostic_provider", None)
    try:
        p=packet(report)
        payload=encoded(p.data)
        if len(payload)>INPUT_LIMIT:
            raise ValueError()
        if with_rag:
            if mode in {"preview","openai"}:
                rag.verify_synthetic(p.data,source)
            context=rag.retrieve(p.data)
            meta["retrieval_status"]=context.status
            if not context.choices:
                meta["reason"]="knowledge_"+context.status
                if mode=="preview":
                    return dict(mode="transfer_preview",body=None,reason=meta["reason"],external_requests=0,
                                max_requests=0,approval_sha256=approval(encoded(meta["reason"]),source,0),
                                prompt_version=prompt,evidence_version=VERSION,output_contract_version=contract)
                return result
        if mode in {"preview","openai"}:
            body=body_for(payload,model,with_rag=with_rag,expected_choices=context.choices if with_rag else None)
            expected=approval(body,source,max_requests)
            if mode=="preview":
                return dict(mode="transfer_preview",url=URL,body=json.loads(body),body_bytes=len(body),
                            approval_sha256=expected,max_requests=max_requests,external_requests=0,
                            prompt_version=prompt,evidence_version=VERSION,output_contract_version=contract)
            if not hmac.compare_digest(expected,digest or ""):
                meta["reason"]="transfer_not_approved"
                return result
            provider=OpenAIProvider(source=source,approved_digest=digest,max_requests=max_requests,transport=transport,
                                    with_rag=with_rag)
        elif mode=="mock":
            provider=rag.DiagnosticMock() if with_rag else DiagnosticMock()
        else:
            raise ValueError()
    except (ValueError,TypeError,OverflowError,KeyError):
        if mode=="preview":
            raise ValueError("Cannot build a safe transfer preview.") from None
        meta["reason"]="invalid_input_or_budget"
        return result

    def apply(target,answer):
        try:
            check_shape(answer, rag.schema(context) if with_rag else schema(p.data))
            meta["raw_schema_valid"] = True
        except OutputRejection:
            meta["raw_schema_valid"] = False
        try:
            if with_rag:
                if rag.retrieve(p.data).choices != context.choices:
                    raise OutputRejection("knowledge_changed","output.differentials")
                diagnosis, repairs = rag.validate(p,answer,context)
            else:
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
                     apply_answer=apply,version=prompt,status="validated",metadata="diagnostic_provider",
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
