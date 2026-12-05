"""Assemble and hash the complete offline transfer preview and separate evaluator materials."""
from collections import Counter
from datetime import date
from decimal import Decimal
from hashlib import sha1
import json
import os
from pathlib import Path
import random
from tempfile import TemporaryDirectory

from demo.ablation.collect import PROTOCOL, study_plan
from demo.ablation.requests import ARMS, INPUT_CAP, MODEL, OUTPUT, VERSION, context, digest, local_controls, request, wire
from demo.faultlab.evaluate import checked_file
from demo.faultlab.run import HERE, freeze
from reporting.retrieval import Index

URL="https://api.openai.com/v1/responses"
RATE_IN=Decimal("0.75")
RATE_OUT=Decimal("4.50")
MILLION=Decimal(1000000)
# Conservative reservation for APIs without a billed-input cap. Local token estimates are not invoices.
CONTEXT=400000
WORST_USD=(RATE_IN*CONTEXT+RATE_OUT*OUTPUT)/MILLION
ASSET="https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
ASSET_SHA="446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"
RELEASE=Path(__file__).with_name("release.json")


def grading_versions():
    here=Path(__file__).parent
    return {p.name:digest(p.read_bytes().replace(b"\r\n",b"\n")) for p in
            (PROTOCOL,here/"requests.py",here/"readers.py",here/"journal.py",here/"prepare.py",here/"rubric.md",HERE/"review.py",HERE/"evaluate.py",HERE/"assessment.py")}


def blob(path,limit=16_000_000):
    if path.is_symlink() or not path.is_file() or path.stat().st_size>limit:
        raise ValueError("Missing or unsafe study artifact")
    return path.read_bytes()


def counts(body,encode):
    obj=json.loads(body)
    tokens=sum(len(encode(text)) for text in (obj["instructions"],obj["input"],wire(obj["text"]).decode()))
    # Explicit framing allowance; server formatting and cached-input billing can differ.
    estimate=tokens+128
    if estimate>INPUT_CAP:
        raise ValueError("Offline input cap exceeded")
    return estimate


def tokenizer():
    import tiktoken
    cache=Path(os.environ["TIKTOKEN_CACHE_DIR"])
    asset=cache/sha1(ASSET.encode()).hexdigest()
    if digest(blob(asset))!=ASSET_SHA:
        raise ValueError("Prepare the pinned public tokenizer cache first")
    return tiktoken.get_encoding("o200k_base").encode_ordinary


def acquisition(root):
    root=Path(root).resolve(strict=True)
    if any((p/".git").exists() for p in (root,*root.parents)):
        raise ValueError("Keep acquisition and previews outside Git")
    reg=blob(root/"registration.json")
    p=json.loads(reg)
    acq=json.loads(blob(root/"acquisition.json"))
    if (p!=json.loads(PROTOCOL.read_bytes()) or acq["version"]!=p["version"] or
            acq["registration"]!=digest(reg) or [r["round"] for r in acq["rounds"]]!=[1,2]):
        raise ValueError("Unrecognized study registration")
    projects=set()
    all_ids=set()
    groups=[]
    truth=[]
    histories=[]
    for r,order in zip(acq["rounds"],p["orders"],strict=True):
        folder=root/f"round-{r['round']}"
        manifest=blob(folder/"manifest.json")
        sha=digest(manifest)
        if sha!=r["manifest"]:
            raise ValueError("Acquisition seal mismatch")
        hashes=json.loads(manifest)["sha256"]
        if len(hashes)!=15:
            raise ValueError("Incomplete run")
        for name in hashes:
            checked_file(folder,name,hashes)
        def load(name):
            return json.loads(checked_file(folder,name,hashes))
        protocol=load("frozen-protocol.json")
        actual=protocol["protocol"]
        if (protocol["project"] in projects or protocol["profile"]!="full" or
                protocol["kind"]!="real_time_isolated" or actual!=study_plan(json.loads((HERE/"protocol.json").read_bytes()),order,p["timing"])):
            raise ValueError("Unmatched or repeated run")
        projects.add(protocol["project"])
        for f in ("criteria.json","evaluate.py","assessment.py"):
            if digest((HERE/f).read_bytes().replace(b"\r\n",b"\n"))!=protocol["source_hashes"][f]:
                raise ValueError("Measurement or grading code differs")
        book=HERE.parents[1]/"knowledge/manifest.json"
        if digest(book.read_bytes().replace(b"\r\n",b"\n"))!=protocol["source_hashes"]["knowledge/manifest.json"]:
            raise ValueError("Runbook publication differs")
        ledger=[json.loads(line) for line in checked_file(folder,"ground-truth.ndjson",hashes).splitlines()]
        injections=[row for row in ledger if row["action"]=="inject"]
        scores=load("results.json")
        case_files = {s["case"]+".json" for s in injections}
        required = {"frozen-protocol.json","results.json","ground-truth.ndjson","observations.json"} | case_files
        if (set(hashes)!=required or len(scores)!=11 or [s["scenario"] for s in injections]!=list(order) or
                [s["scenario"] for s in scores]!=list(order) or
                [s["case"] for s in injections]!=[s["case"] for s in scores]):
            raise ValueError("Incomplete episode set")
        for op,score in zip(injections,scores,strict=True):
            case=op["case"]
            b=load(case+".json")
            if case in all_ids:
                raise ValueError("An original event occurs in more than one round")
            all_ids.add(case)
            group=digest(wire([sha,case]))[:20]
            groups.append((group,b,date.fromisoformat(op["at"][:10])))
            truth.append(dict(group=group,round=r["round"],source_case=case,scenario=op["scenario"],
                              intervention_utc=op["at"],release_utc=score["release"],recovered_at=score["recovered_at"],
                              intended=op["config"]["expect"],observed=sorted(score["findings"]),measurements=score["measurements"],
                              bundle_sha256=hashes[case+".json"]))
        histories.append(sha)
    return histories,groups,truth


def prepare(root):
    root=Path(root).resolve(strict=True)
    captured=acquisition(root)
    encode=tokenizer()
    final=root/"preview-v1"
    with TemporaryDirectory(dir=root,prefix=".draft-") as temp:
        draft=Path(temp)/"package"
        result,seal=build(root,draft,captured,encode)
        if final.exists():
            # Repeatable export only when all original bytes are still present and identical.
            for f in draft.rglob("*"):
                if f.is_file() and blob(final/f.relative_to(draft))!=blob(f):
                    raise ValueError("Preserve mismatching preview for inspection")
        else:
            draft.rename(final)
    return result,seal


def build(root,dest,captured,encode):
    hashes,groups,truth=captured
    dest.mkdir(mode=0o700,exist_ok=False)
    (dest/"requests").mkdir()
    (dest/"grader").mkdir()
    inputs={}
    slots=[]
    indexes={}
    rng=random.Random(15001)
    groups=sorted(groups,key=lambda g:g[0])
    rng.shuffle(groups)
    arm_order=list(ARMS)
    rng.shuffle(arm_order)
    for i,(group,bundle,day) in enumerate(groups):
        if day not in indexes:
            indexes[day]=Index.load(today=day)
        ctx=context(bundle,indexes[day])
        inputs[group]=dict(evidence=ctx["evidence"],controls=local_controls(bundle,ctx),cards=ctx["cards"])
        # Rotate arm position within successive event groups. All 4 calls see identical on-site observations.
        for arm in arm_order[i%4:]+arm_order[:i%4]:
            body=request(ctx,arm)
            n=counts(body,encode)
            slot=digest(wire([group,arm,VERSION]))[:24]
            (dest/"requests"/(slot+".json")).write_bytes(body)
            slots.append(dict(slot=slot,group=group,arm=arm,sha256=digest(body),bytes=len(body),
                              evidence_sha256=digest(wire(ctx["evidence"])),estimated_input_tokens=n,
                              cards_sha256=digest(wire(ctx["cards"])) if arm in ("rag","constrained_rag") else None))
    files={"local-inputs.json":freeze(dest/"local-inputs.json",inputs),
           "grader/answers.json":freeze(dest/"grader"/"answers.json",truth)}
    manifest=dict(version=VERSION,model=MODEL,url=URL,registrations=hashes,
                  registration_sha256=digest(blob(root/"registration.json")),
                  output_token_cap=OUTPUT,offline_input_cap=INPUT_CAP,context_cap=CONTEXT,
                  price_usd_per_million={"input":"0.75","cached_input":"0.075","output":"4.50"},
                  files=files,grading_versions=grading_versions(),slots=slots)
    freeze(dest/"manifest.json",manifest)
    return budget(manifest),digest(blob(dest/"manifest.json"))


def budget(manifest):
    slots=manifest["slots"]
    n=len(slots)
    incoming=sum(s["estimated_input_tokens"] for s in slots)
    def cost(output):
        return str((RATE_IN*incoming+RATE_OUT*output*n)/MILLION)
    by_arm={}
    for arm in ARMS:
        arm_slots=[s for s in slots if s["arm"]==arm]
        if arm_slots:
            by_arm[arm]=dict(requests=len(arm_slots), estimated_input_tokens=sum(s["estimated_input_tokens"] for s in arm_slots),
                             max_estimated_input_tokens=max(s["estimated_input_tokens"] for s in arm_slots),
                             body_bytes=sum(s["bytes"] for s in arm_slots))
    return dict(by_arm=by_arm,planned=n,per_arm=dict(Counter(s["arm"] for s in slots)),
                input_estimate=incoming,peak_input_estimate=max(s["estimated_input_tokens"] for s in slots),
                wire_bytes=sum(s["bytes"] for s in slots),max_wire_bytes=max(s["bytes"] for s in slots),
                estimate_at_512_output_usd=cost(512),estimate_at_output_cap_usd=cost(OUTPUT),
                context_reservation_per_slot_usd=str(WORST_USD),
                absolute_uncached_bound_usd=str(WORST_USD*n),external_requests_this_phase=0)


def sealed(root):
    root=Path(root).resolve(strict=True)
    dest=root/"preview-v1"
    data=blob(dest/"manifest.json")
    released=json.loads(RELEASE.read_bytes())
    if digest(data)!=released["manifest_sha256"]:
        raise ValueError("This preview is not the released isolated dataset")
    manifest=json.loads(data)
    if manifest["grading_versions"]!=grading_versions():
        raise ValueError("Frozen grading contract changed")
    for name,sha in manifest["files"].items():
        if digest(blob(dest/name))!=sha:
            raise ValueError("Frozen local material changed")
    for s in manifest["slots"]:
        if digest(blob(dest/"requests"/(s["slot"]+".json")))!=s["sha256"]:
            raise ValueError("Frozen request changed")
    return dest,manifest,digest(data)
