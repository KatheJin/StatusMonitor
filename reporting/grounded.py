"""De-identified evidence bundle and locally verified Chinese diagnostic composition."""
from dataclasses import dataclass
import json
import math
import re

from reporting.correlation import LABEL, NEXT
from reporting.narrative import catalog, KINDS
from reporting.provider import OutputRejection, Reply
from reporting.signals import CATALOG

VERSION = "diagnostic-evidence-v2"
PROMPT = "grounded-zh-v3"
OUTPUT_CONTRACT = "diagnostic-output-v3"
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
LOCAL_METRICS = {
    "process_cpu":"选定进程 CPU", "process_read":"选定进程总读取速率", "process_write":"选定进程总写入速率",
    "rx_discards":"接口接收丢弃速率", "tx_discards":"接口发送丢弃速率","unclean_boot":"记录到异常重启",
    "target_probe_result":"独立目标探针结果代码","control_probe_result":"独立对照探针结果代码",
    "target_probe_http_status":"独立目标探针 HTTP 状态码"}
METRICS.update({k:(CATALOG[k][2],label) for k,label in LOCAL_METRICS.items()})

EVENT_ALTERNATIVES = {"http_error":"target_or_intermediary", "transport_error":"target_or_path",
                      "gap":"sampling_or_persistence", "slow_success":"client_or_target_latency"}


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
        if unit=="outcome" and (type(fact["value"]) is not int or not 0<=fact["value"]<=CATALOG[metric][3]):
            raise ValueError("Invalid probe outcome.")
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
    probes = [row for row in corr["evidence"].values()
              if row["source"] == "network_probe" and row["quality"] == "ok"]
    external_target = any(row["metric"] == "target_probe_result" and row["scope"].split("-")[1] == "external"
                          for row in probes)
    legacy_control = network.get("external-control/control_reachable", {}).get("quality_counts", {}).get("ok")
    if not (external_target or corr["route"] == "external" and legacy_control):
        missing.add("external_unobserved")
    measurements={"host":{"cpu","available_memory","disk_read","disk_write","read_latency","write_latency",
                          "container_cpu","container_memory","disk_queue","process_cpu","process_read","process_write"},
                  "network":{"rx","tx","link_up","control_reachable","rx_discards","tx_discards","rx_errors","tx_errors"}}
    for section,reason in (("host","host_samples"),("network","network_samples")):
        if section == "network" and probes:
            continue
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
        alternative=EVENT_ALTERNATIVES.get(kind)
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
        if code in {"network_contention","external_path","target_path"}:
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


# The wire answer is an ordered composition plan. Only locally rendered clauses reach the report.
LAYOUTS = ("evidence_first", "assessment_first")
SCHEMA = object_schema(dict(
    summary=string_array(), confirmed=string_array(),
    candidates={"type": "array", "items": object_schema(dict(
        id={"type": "string"}, candidate={"type": "string"},
        supporting=string_array(), contradictory=string_array(), certainty={"type": "string"},
        layout={"type": "string", "enum": list(LAYOUTS)}))},
    missing=string_array(), alternatives=string_array(), recommended_checks=string_array(),
    limitation={"type": "string"}))

INSTRUCTION = (
    "Plan a Chinese diagnostic report using only the input JSON. The local renderer supplies all words, "
    "measurements and punctuation. summary: order 1 to 6 distinct fact aliases for the lead, including "
    "period_check_reference. confirmed: order every fact alias once. Use bare IDs such as E1 or H2. "
    "For each input relation return its id, candidate, supporting, contradictory and certainty exactly; "
    "choose evidence_first or assessment_first for layout. Return [] for candidates when there are no "
    "relations. Order relations and investigations by relevance. Copy all missing, alternatives and checks "
    "codes into missing, alternatives and recommended_checks respectively; copy limitation unchanged. "
    "An empty source array stays empty. Never promote a possible cause to a fact."
)


def check_shape(value, schema=SCHEMA, path="output"):
    kind = schema["type"]
    if kind == "string":
        if type(value) is not str:
            raise OutputRejection("schema_type", path)
        if "enum" in schema and value not in schema["enum"]:
            raise OutputRejection("schema_enum", path)
    elif kind == "array":
        if type(value) is not list:
            raise OutputRejection("schema_type", path)
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            raise OutputRejection("schema_array_limit", path)
        for index, item in enumerate(value):
            check_shape(item, schema["items"], f"{path}[{index}]")
    else:
        if type(value) is not dict:
            raise OutputRejection("schema_type", path)
        props = schema["properties"]
        for field, child in props.items():
            if field not in value:
                raise OutputRejection("schema_missing_field", f"{path}.{field}")
            check_shape(value[field], child, f"{path}.{field}")
        if len(value) != len(props):
            # Never copy untrusted field names (or any received values) into the journal.
            raise OutputRejection("schema_extra_field", path, expected_count=len(props), actual_count=len(value))


def alias(value, path):
    # Trim presentation whitespace and a single matched display wrapper. Never alter the identifier.
    text = value.strip()
    if text.startswith("[") and text.endswith("]") or text.startswith("［") and text.endswith("］"):
        text = text[1:-1].strip()
    if not re.fullmatch(r"[EH][1-9][0-9]?", text):
        raise OutputRejection("alias_format", path)
    return text


def exact(values, expected, path, reason):
    if len(values) != len(expected) or set(values) != set(expected):
        error = OutputRejection(reason, path, expected_count=len(expected), actual_count=len(values))
        # Only expected codes/aliases come from the locally constructed packet.
        error.detail["missing_expected"] = sorted(set(expected)-set(values))[:8]
        error.detail["unexpected_count"] = sum(v not in expected for v in values)
        raise error


def fact_refs(values, facts, path):
    refs = [alias(v, path) for v in values]
    if any(a not in facts for a in refs):
        raise OutputRejection("unknown_evidence", path)
    if len(refs) != len(set(refs)):
        raise OutputRejection("duplicate_evidence", path)
    return refs


def explanation(p, relation, support, against, layout):
    def citations(aliases):
        return "、".join(f"{p.local_text[a]} [{a}]" for a in aliases)
    assessment = "当前判断为" + LABEL[relation["candidate"]]
    evidence = "观测依据为" + citations(support)
    parts = [evidence, assessment] if layout == "evidence_first" else [assessment, evidence]
    if against:
        parts.append("仍需考虑的反向证据是" + citations(against))
    return "。".join(parts) + "。"


def validate(p, answer):
    check_shape(answer)
    b = p.data
    facts = b["facts"]
    lead = fact_refs(answer["summary"], facts, "summary")
    if not 1 <= len(lead) <= 6 or b["period_check_reference"] not in lead:
        raise OutputRejection("summary_scope", "summary")
    confirmed = fact_refs(answer["confirmed"], facts, "confirmed")
    exact(confirmed, facts, "confirmed", "fact_coverage")
    for field, source, reason in (("missing", "missing", "missing_evidence_mismatch"),
                                  ("alternatives", "alternatives", "alternatives_mismatch"),
                                  ("recommended_checks", "checks", "checks_mismatch")):
        exact(answer[field], b[source], field, reason)
    if answer["limitation"] != UNCERTAIN:
        raise OutputRejection("uncertainty_mismatch", "limitation")
    known = {r["id"]: r for r in b["relations"]}
    rows = answer["candidates"]
    if len(rows) != len(known):
        raise OutputRejection("relation_coverage", "candidates", expected_count=len(known), actual_count=len(rows))
    checked = []
    for index, row in enumerate(rows):
        path = f"candidates[{index}]"
        relation = known.pop(alias(row["id"], path + ".id"), None)
        if relation is None:
            raise OutputRejection("unknown_or_duplicate_relation", path + ".id")
        try:
            if row["candidate"] != relation["candidate"]:
                raise OutputRejection("candidate_mismatch", path + ".candidate")
            if row["certainty"] != relation["certainty"]:
                raise OutputRejection("uncertainty_mismatch", path + ".certainty")
            roles = {}
            for role in ("supporting", "contradictory"):
                refs = fact_refs(row[role], facts, path + "." + role)
                exact(refs, relation[role], path + "." + role, role + "_mismatch")
                roles[role] = refs
        except OutputRejection as exc:
            exc.detail["relation_id"] = relation["id"]
            raise
        checked.append(dict(id=relation["id"], candidate=relation["candidate"], certainty=relation["certainty"],
                            title=LABEL[relation["candidate"]], **roles,
                            explanation=explanation(p, relation, roles["supporting"], roles["contradictory"], row["layout"])))
    return dict(summary="。".join(f"{p.local_text[a]} [{a}]" for a in lead)+"。",
                confirmed=[dict(alias=a,text=p.local_text[a],observation=facts[a],reference=p.local_refs[a])
                           for a in confirmed],
                candidates=checked, missing=[MISSING[k] for k in answer["missing"]],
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
            row={k:v for k,v in relation.items() if k not in {"event","alignment"}}
            rows.append(dict(**row, layout="evidence_first"))
        answer=dict(summary=aliases, confirmed=list(data["facts"]), candidates=rows, missing=data["missing"],
                    alternatives=data["alternatives"], recommended_checks=data["checks"], limitation=data["limitation"])
        return Reply(encoded(answer),0,0,0.0)
