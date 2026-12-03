"""A bounded, de-identified sentence plan. Render only propositions verified locally."""
import json

from reporting.provider import Reply, assist

VERSION = "evidence-explanation-v1"
KINDS = {"slow_success":"成功响应延迟升高", "http_error":"收到错误状态码",
         "transport_error":"检查端未取得有效响应", "gap":"存在采样空档",
         "incident":"区间内存在 Incident", "shadow_anomaly":"Shadow 给出异常评分"}


def catalog(report, *, complete=False):
    corr = report["correlation"]
    entries, aliases = [], {}
    def alias(ref):
        if ref not in aliases:
            aliases[ref] = f"E{len(aliases)+1}"
        return aliases[ref]

    # Select a small, deterministic selection of distinct observations and hypotheses.
    seen = set()
    for event in corr["timeline"]:
        for c in event["candidates"]:
            key = (event["kind"], c["code"])
            if complete and (len(entries)>=8 or corr["timeline_omitted"]):
                raise ValueError("Use a shorter diagnostic period.")
            if not complete and (key in seen or len(entries) >= 4):
                continue
            seen.add(key)
            refs = c["supporting"] + c["contradictory"]
            # Keep paired counterevidence intact. Omit excessive cases from model input.
            if len(refs) > 8:
                if complete:
                    raise ValueError("Evidence exceeds the transfer budget.")
                continue
            entry = dict(fact=event["kind"], candidate=c["code"],
                         support=[alias(r) for r in c["supporting"]],
                         against=[alias(r) for r in c["contradictory"]], certainty="unconfirmed")
            entries.append((entry, c))
    return entries, aliases


def request(report):
    entries, aliases = catalog(report)
    if not entries:
        raise ValueError("Empty catalog.")
    evidence = report["correlation"]["evidence"]
    # Approved metric names only. Exact dates, paths, database keys, interface IDs and raw text stay local.
    def fact(r):
        row=evidence[r]
        metric=row["metric"]
        # Only bounded signal categories enter the provider boundary, never raw telemetry.
        if metric in {"cpu","read_latency","write_latency"}:
            state="elevated" if row["value"] >= (85 if metric=="cpu" else 20) else "below_rule"
        elif metric=="control_reachable":
            state="reachable" if row["value"] else "unreachable"
        elif metric=="http_error":
            state=f"{int(row['value'])//100}xx"
        else:
            state="observed"
        return dict(metric=metric,state=state)
    bundle = {a: fact(r) for r,a in aliases.items()}
    plans = [e for e,_ in entries]
    paragraph={"type":"object","additionalProperties":False,"required":["claim","focus"],
               "properties":{"claim":{"enum":plans},"focus":{"enum":["observation","investigation"]}}}
    schema = {"type":"object","additionalProperties":False,"required":["paragraphs"],
              "properties":{"paragraphs":{"type":"array","uniqueItems":True,
                            "minItems":len(plans),"maxItems":len(plans),"items":paragraph}}}
    return json.dumps(dict(version=VERSION,evidence=bundle,
                           instruction="Sequence verified propositions into a cautious diagnostic summary.",
                           schema=schema),separators=(",",":")).encode()


class NarrativeMock:
    async def complete(self, request, config):
        plans = json.loads(request)["schema"]["properties"]["paragraphs"]["items"]["properties"]["claim"]["enum"]
        paragraphs=[dict(claim=p,focus="investigation" if p["against"] else "observation") for p in reversed(plans)]
        return Reply(json.dumps({"paragraphs":paragraphs},separators=(",",":")).encode(),0,0,0.0)


def apply(result, answer):
    entries, aliases = catalog(result)
    if type(answer) is not dict or set(answer) != {"paragraphs"} or type(answer["paragraphs"]) is not list:
        raise ValueError()
    paragraphs = answer["paragraphs"]
    if any(type(p) is not dict or set(p)!={"claim","focus"} or
           p["focus"] not in ("investigation","observation") for p in paragraphs):
        raise ValueError()
    choices = [p["claim"] for p in paragraphs]
    if len(choices) != len(entries) or any(choices.count(item) != 1 for item,_ in entries):
        raise ValueError()
    sentences = []
    for paragraph,item in zip(paragraphs,choices):
        candidate = next(c for plan,c in entries if plan == item)
        citations = "、".join(candidate["supporting"])
        against = "、".join(candidate["contradictory"]) or "尚无"
        finding=f"{KINDS[item['fact']]} [{citations}]。{candidate['title']}。反向证据：{against}。"
        check=candidate["next_check"]
        lead = finding+check if paragraph["focus"]=="observation" else check+finding
        sentences.append(f"{lead} {' '.join(candidate['missing'])} {candidate['limitation']}")
    result["explanation"] = dict(version=VERSION,sentences=sentences)


async def explain(report, provider, config):
    return await assist(report,provider,config,make_request=request,apply_answer=apply,version=VERSION,
                        status="validated_sentence_plan",metadata="explanation_provider")
