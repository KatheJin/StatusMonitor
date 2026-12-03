"""De-identified evidence bundle and locally verified Chinese diagnostic composition."""
from dataclasses import dataclass
import json
import math
import re

from reporting.correlation import LABEL, NEXT
from reporting.narrative import catalog, KINDS
from reporting.provider import Reply
from reporting.signals import CATALOG

VERSION = "diagnostic-evidence-v2"
PROMPT = "grounded-zh-v2"
INPUT_LIMIT = 12288
OUTPUT_LIMIT = 8192
UNCERTAIN = "root_cause_unconfirmed"
MISSING = {
    "target_logs":"缺少目标应用和代理日志。",
    "same_path_control":"缺少相同路径的独立对照，外部路径与目标故障难以区分。",
    "external_unobserved":"缺少可用于本次目标的外部路径观测。",
    "local_path":"缺少本地路径和目标端独立观测。",
    "resource_ownership":"缺少进程归属与排队证据。",
    "worker_writes":"缺少独立的 Worker 与数据库写入证据。",
    "request_path":"仍需核实路径和队列观测。",
    "unobserved_slots":"空档期间的服务状态未知。",
    "unscored":"部分或全部检查没有有效的 Shadow 评分。",
    "host_samples":"缺少区间内有效的宿主机资源证据。",
    "network_samples":"缺少区间内有效的网络观测。",
}
DIAGNOSTICS = {**NEXT,"review":"核对同一区间的检查覆盖和目标日志。"}
ALTERNATIVES={
    "target_or_intermediary":"目标服务和中间代理都可能产生所观测的错误状态，仍需区分。",
    "target_or_path":"观察端的连接失败仍可能涉及目标或其访问路径。",
    "sampling_or_persistence":"检查暂停和结果未持久化都可能造成采样空档。",
    "client_or_target_latency":"成功请求耗时同时包含观察端、传输与目标处理时间，各部分贡献未知。",
}
METRICS = {"slow_success":("ms","成功检查耗时"),"http_error":("status","检查收到 HTTP 状态码"),
           "gap":("s","观测到采样空档"),"shadow_anomaly":("decision","Shadow 异常评分"),
           "incident":("incident","区间内存在 Incident"),"cpu":("%","宿主机 CPU 利用率"),
           "read_latency":("ms/op","物理磁盘读延迟"),"write_latency":("ms/op","物理磁盘写延迟"),
           "rx":("B/s","物理网卡接收速率"),"tx":("B/s","物理网卡发送速率"),
           "rx_capacity":("bit/s","网卡接收协商速率"),"tx_capacity":("bit/s","网卡发送协商速率"),
           "control_reachable":("bool","同路径对照可达状态"),"suspend":("event","记录到休眠事件"),
           "resume":("event","记录到恢复事件")}
INTRO = ("检查记录显示，","就观测结果而言，","在本次观测中，","")
JOIN = ("。另外，","。记录还显示，","；另有记录显示，","，并且","；","。")
TOKEN = r"\[E[1-9][0-9]*\]"


def encoded(value):
    return json.dumps(value,separators=(",",":"),ensure_ascii=False,allow_nan=False).encode()


AGGREGATES={"http_checks":("checks",{"up","down","actual"}),
            "sample_coverage":("slots",{"occupied","expected"}),
            "shadow_coverage":("anchors",{"scored","eligible"}),
            "success_p95":("ms",{"value","valid_successes"})}


def verify_transfer(data):
    """Last outbound allowlist, including nested strings, for callers of the Provider protocol."""
    if not isinstance(data,dict) or set(data)!={"version","facts","period_check_reference","relations",
                                                "missing","checks","alternatives","limitation"} or data["version"]!=VERSION:
        raise ValueError("Unsupported bundle.")
    facts=data["facts"]
    if not isinstance(facts,dict) or not 1<=len(facts)<=68:
        raise ValueError("Invalid fact count.")
    for alias,fact in facts.items():
        if not re.fullmatch(r"E[1-9][0-9]?",alias) or not isinstance(fact,dict):
            raise ValueError("Invalid alias.")
        metric=fact.get("metric")
        if metric=="transport_error":
            if set(fact)!={"metric","category"} or fact["category"] not in {"timeout","connection","other","unknown"}:
                raise ValueError("Invalid category.")
            continue
        if metric in AGGREGATES:
            unit,fields=AGGREGATES[metric]
        elif metric in METRICS:
            unit,fields=METRICS[metric][0],{"value"}
        else:
            raise ValueError("Unknown wire metric.")
        if set(fact)!={"metric","unit",*fields} or fact["unit"]!=unit:
            raise ValueError("Invalid measurement shape.")
        for k in fields:
            number(fact[k],integer=k!="value")
    if facts[data["period_check_reference"]]["metric"]!="http_checks" or data["limitation"]!=UNCERTAIN:
        raise ValueError("Invalid summary scope.")
    for name,codes in (("missing",MISSING),("checks",DIAGNOSTICS),("alternatives",ALTERNATIVES)):
        values=data[name]
        if type(values) is not list or any(v not in codes for v in values) or len(values)!=len(set(values)):
            raise ValueError("Invalid diagnostic codes.")
    if type(data["relations"]) is not list or len(data["relations"])>8:
        raise ValueError("Invalid relations.")
    for i,r in enumerate(data["relations"],1):
        if (set(r)!={"id","candidate","supporting","contradictory","event","certainty","alignment"} or r["id"]!=f"H{i}"
            or r["candidate"] not in LABEL or r["event"] not in KINDS
            or r["alignment"] not in {"event_only","within_gap","prior_sample"}
            or r["certainty"] not in {"possible","undetermined","observed_interruption"}):
            raise ValueError("Invalid relation.")
        for k in ("supporting","contradictory"):
            if type(r[k]) is not list or len(r[k])>8 or any(a not in facts for a in r[k]):
                raise ValueError("Invalid relation reference.")


def number(value, *, integer=False):
    if type(value) not in ((int,) if integer else (float,int)) or not math.isfinite(value) or not 0<=value<=1e15:
        raise ValueError("Invalid approved number.")
    return value


@dataclass
class Packet:
    data: dict
    local_text: dict
    local_refs: dict


def packet(report):
    e = report["supporting_evidence"]
    corr = report["correlation"]
    entries, aliases = catalog(report,complete=True)
    facts, text, refs = {}, {}, {}
    def add(alias, metric, measurements, sentence, ref):
        facts[alias] = dict(metric=metric,**measurements)
        text[alias],refs[alias] = sentence,ref

    for ref,alias in aliases.items():
        row=corr["evidence"][ref]
        metric=row["metric"]
        if row["quality"]!="ok":
            raise ValueError("Unavailable evidence.")
        if metric=="transport_error":
            category=row["value"]
            if category not in {"timeout","connection","other","unknown"} or row["unit"]!="category":
                raise ValueError("Unknown error category.")
            description={"timeout":"等待响应超时","connection":"连接失败","other":"发生其他请求错误",
                         "unknown":"未取得响应，错误类别未知"}[category]
            add(alias,metric,dict(category=category),"检查端"+description,ref)
            continue
        if metric not in METRICS or row["unit"]!=METRICS[metric][0]:
            raise ValueError("Unknown metric or unit.")
        value=number(row["value"])
        unit,label=METRICS[metric]
        bound=CATALOG[metric][3] if metric in CATALOG else None
        if (bound is not None and value>bound or unit in {"bool","event","decision","incident"} and value not in (0,1)
                or metric=="http_error" and (type(value) is not int or not 100<=value<=599)):
            raise ValueError("Invalid evidence value.")
        sentence=f"{label}为 {value} {unit}"
        if metric=="control_reachable":
            sentence="同路径的独立对照可达" if value else "同路径的独立对照不可达"
        elif metric=="http_error":
            sentence=f"检查收到 HTTP {value}"
        elif metric in {"suspend","resume"}:
            sentence=label
        add(alias,metric,dict(value=value,unit=unit),sentence,ref)

    def aggregate(name,fields,sentence,ref):
        alias=f"E{len(facts)+1}"
        add(alias,name,fields,sentence,ref)
        return alias

    c,s,p=e["checks"],e["sampling"],e["shadow"]
    up,down,total,occupied,expected,scored,eligible=[number(n,integer=True) for n in (
        c["up"],c["down"],c["automatic"],s["occupied_slots"],s["expected_slots"],p["scored"],p["eligible"])]
    if up+down!=total or scored>eligible or occupied>expected:
        raise ValueError("Inconsistent report counters.")
    count_ref=aggregate("http_checks",dict(up=up,down=down,actual=total,unit="checks"),
                        f"实际自动检查 {total} 次，其中 UP {up} 次、DOWN {down} 次","checks")
    aggregate("sample_coverage",dict(occupied=occupied,expected=expected,unit="slots"),
              f"预计 {expected} 个时段中有 {occupied} 个记录到检查","sampling")
    aggregate("shadow_coverage",dict(scored=scored,eligible=eligible,unit="anchors"),
              f"授权锚点 {eligible} 个，其中 {scored} 个已评分","shadow")
    if e["latency"]["p95_ms"] is not None:
        value=number(e["latency"]["p95_ms"])
        n=number(e["latency"]["valid_successes"],integer=True)
        aggregate("success_p95",dict(value=value,unit="ms",valid_successes=n),
                  f"{n} 个有效成功响应的 p95 为 {value} ms","latency")
    missing={"target_logs"}
    network=corr["summary"]["network"]
    if corr["route"]!="external" or not network.get("external-control/control_reachable",{}).get("quality_counts",{}).get("ok"):
        missing.add("external_unobserved")
    measurements={"host":{"cpu","available_memory","disk_read","disk_write","read_latency","write_latency",
                          "container_cpu","container_memory"},
                  "network":{"rx","tx","link_up","control_reachable"}}
    for section,reason in (("host","host_samples"),("network","network_samples")):
        if not any(k.rsplit("/",1)[-1] in measurements[section] and v["quality_counts"].get("ok")
                   for k,v in corr["summary"][section].items()):
            missing.add(reason)
    if occupied<expected:
        missing.add("unobserved_slots")
    if not eligible or scored<eligible:
        missing.add("unscored")
    relations=[]
    alternatives=set()
    for entry,local in entries:
        kind,code=entry["fact"],entry["candidate"]
        if kind not in KINDS or code not in LABEL:
            raise ValueError("Unknown diagnostic category.")
        alternative={"http_error":"target_or_intermediary","transport_error":"target_or_path",
                     "gap":"sampling_or_persistence","slow_success":"client_or_target_latency"}.get(kind)
        if alternative:
            alternatives.add(alternative)
        if local["alignment"] not in {"event_only","within_gap","prior_sample"}:
            raise ValueError("Unknown time alignment.")
        relations.append(dict(id=f"H{len(relations)+1}",event=kind,candidate=code,alignment=local["alignment"],
                              supporting=entry["support"],contradictory=entry["against"],
                              certainty={"sampling_interruption":"observed_interruption",
                                         "insufficient":"undetermined"}.get(code,"possible")))
        if code=="host_contention":
            missing.add("resource_ownership")
        if code in {"network_contention","external_path"}:
            missing.add("request_path")
        if code=="sampling_interruption":
            missing.add("worker_writes")
        if kind=="transport_error" and code=="insufficient":
            missing.add("local_path" if corr["route"]=="local" else "same_path_control")
    checks=sorted({r["candidate"] for r in relations} or {"review"})
    data=dict(version=VERSION,facts=facts,period_check_reference=count_ref,relations=relations,
              missing=sorted(missing),checks=checks,alternatives=sorted(alternatives),limitation=UNCERTAIN)
    if len(encoded(data))>INPUT_LIMIT:
        raise ValueError("Shorten the report interval.")
    return Packet(data,text,refs)


def string_array():
    return {"type":"array","items":{"type":"string"}}


def object_schema(properties):
    return dict(type="object",properties=properties,required=list(properties),additionalProperties=False)


# Typed clauses keep the model's explanation and counterargument auditable. Facts are resolved locally.
STEMS={"support":("观测依据为","记录显示","支持这一判断的观测是"),
       "against":("仍需考虑的反向证据是","另一项不支持单一解释的观测是"),
       "candidate":("据此可讨论的判断是","需要核对的判断是","当前判断为")}


def paragraph(p,row,prose):
    if not isinstance(prose,str) or len(prose)>640 or not prose.endswith("。"):
        raise ValueError("Invalid explanation.")
    groups={"candidate":[row["id"]],"support":row["supporting"]}
    if row["contradictory"]:
        groups["against"]=row["contradictory"]
    rendered=[]
    for clause in prose[:-1].split("。"):
        for role,stems in STEMS.items():
            stem=next((s for s in stems if clause.startswith(s)),None)
            if stem:
                break
        else:
            raise ValueError("Unverified prose.")
        tokens=clause[len(stem):].split("、")
        aliases=[s[1:-1] for s in tokens]
        if (role not in groups or any(s!="["+a+"]" for s,a in zip(tokens,aliases))
                or not matching(aliases,groups.pop(role))):
            raise ValueError("Invalid argument polarity or citation.")
        if role=="candidate":
            rendered.append(stem+LABEL[row["candidate"]])
        else:
            rendered.append(stem+"、".join(p.local_text[a]+" ["+a+"]" for a in aliases))
    if groups:
        raise ValueError("Missing explanation clause.")
    return "。".join(rendered)+"。"


SCHEMA=object_schema(dict(summary={"type":"string"},confirmed=string_array(),
    candidates={"type":"array","items":object_schema(dict(id={"type":"string"},candidate={"type":"string"},
                supporting=string_array(),contradictory=string_array(),certainty={"type":"string"},explanation={"type":"string"}))},
    missing=string_array(),alternatives=string_array(),recommended_checks=string_array(),limitation={"type":"string"}))

INSTRUCTION=(
    "Compose a concise Chinese diagnostic report using the evidence JSON. Do not compute numbers. "
    "Write summary as 1-6 distinct [E#] clauses, including period_check_reference. Use only those placeholders, "
    "an optional prefix from "+json.dumps(INTRO,ensure_ascii=False)+", connectors from "+json.dumps(JOIN,ensure_ascii=False)+
    ", and a final 。. Each placeholder expands locally to a verified Chinese clause. Select a meaningful "
    "focus and sequence. Arrays contain bare aliases like E1; brackets are only for Chinese prose. "
    "List every fact alias once in confirmed. For every relation, return exactly id, "
    "candidate, supporting, contradictory, certainty and explanation; preserve each relation and both evidence roles. "
    "Write explanation in Chinese by composing one clause per nonempty role, in your preferred order. "
    "Each clause uses a prefix from its role's list "+json.dumps(STEMS,ensure_ascii=False)+
    ", then ALL corresponding [E#] references (or the [H#] for candidate) joined with 、, then 。. "
    "For example: 记录显示[E1]。当前判断为[H1]。仍需考虑的反向证据是[E2]。 "
    "Order the investigations by relevance. Copy all missing, alternatives and checks codes and the limitation. "
    "A gap is unknown; correlation cannot establish causality. Return only the schema object."
)


def matching(values,expected):
    return (type(values) is list and all(type(v) is str for v in values)
            and len(values)==len(expected) and set(values)==set(expected))


def conforms(value,schema=SCHEMA):
    kind=schema["type"]
    if kind=="string":
        return type(value) is str
    if kind=="array":
        return type(value) is list and all(conforms(v,schema["items"]) for v in value)
    props=schema["properties"]
    return type(value) is dict and set(value)==set(props) and all(conforms(value[k],s) for k,s in props.items())


def validate(p,answer):
    b=p.data
    if type(answer) is not dict or set(answer)!=set(SCHEMA["required"]):
        raise ValueError("Invalid report sections.")
    if not matching(answer["confirmed"],b["facts"]) or not matching(answer["missing"],b["missing"]) or not matching(
            answer["recommended_checks"],b["checks"]) or not matching(answer["alternatives"],b["alternatives"]) or answer["limitation"]!=UNCERTAIN:
        raise ValueError("Unverified report claim.")
    rows=answer["candidates"]
    if type(rows) is not list or len(rows)!=len(b["relations"]):
        raise ValueError("Missing diagnostic relation.")
    known={r["id"]:r for r in b["relations"]}
    checked=[]
    for row in rows:
        if type(row) is not dict or set(row)!={"id","candidate","supporting","contradictory","certainty","explanation"}:
            raise ValueError("Unknown claim.")
        r=known.pop(row["id"],None)
        if not r or any(row[k]!=r[k] for k in ("candidate","certainty")) or any(
                not matching(row[k],r[k]) for k in ("supporting","contradictory")):
            raise ValueError("Evidence or epistemic role mismatch.")
        checked.append({**row,"explanation":paragraph(p,row,row["explanation"])})
    summary=answer["summary"]
    intro="(?:"+"|".join(map(re.escape,INTRO))+")"
    join="(?:"+"|".join(map(re.escape,JOIN))+")"
    if type(summary) is not str or len(summary)>320 or not re.fullmatch(intro+TOKEN+"(?:"+join+TOKEN+"){0,5}。",summary):
        raise ValueError("Unsupported narrative language.")
    used=[v[1:-1] for v in re.findall(TOKEN,summary)]
    if len(set(used))!=len(used) or not set(used)<=b["facts"].keys() or b["period_check_reference"] not in used:
        raise ValueError("Invalid summary references.")
    return dict(summary=re.sub(TOKEN,lambda m:p.local_text[m[0][1:-1]]+" "+m[0],summary),
                confirmed=[dict(alias=a,text=p.local_text[a],observation=b["facts"][a],reference=p.local_refs[a])
                           for a in answer["confirmed"]],
                candidates=[dict(**row,title=LABEL[row["candidate"]]) for row in checked],
                missing=[MISSING[k] for k in answer["missing"]],
                alternatives=[ALTERNATIVES[k] for k in answer["alternatives"]],
                recommended_checks=[DIAGNOSTICS[k] for k in answer["recommended_checks"]],
                limitation="现有证据无法确认根因；仍需独立观测来区分其他解释。")


class DiagnosticMock:
    async def complete(self,request,config):
        data=json.loads(request)
        key=data["period_check_reference"]
        aliases=[key,*[a for a in data["facts"] if a!=key][:2]]
        rows=[]
        for relation in data["relations"]:
            r={k:v for k,v in relation.items() if k not in {"event","alignment"}}
            def cites(key):
                return "、".join(f"[{a}]" for a in r[key])
            r["explanation"]=f"记录显示{cites('supporting')}。当前判断为[{r['id']}]。"
            if r["contradictory"]:
                r["explanation"]+="仍需考虑的反向证据是"+cites("contradictory")+"。"
            rows.append(r)
        answer=dict(summary="在本次观测中，"+"；另有记录显示，".join(f"[{a}]" for a in aliases)+"。",
                    confirmed=list(data["facts"]),candidates=rows,missing=data["missing"],alternatives=data["alternatives"],
                    recommended_checks=data["checks"],
                    limitation=data["limitation"])
        return Reply(encoded(answer),0,0,0.0)
