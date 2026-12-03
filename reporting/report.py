"""Deterministic reporting contract. Numbers and evidence claims are produced locally."""
import json

from reporting.correlation import PATH_UNKNOWN, correlate


def claim(text,*refs):
    return dict(text=text,evidence=list(refs))


def percent(value):
    return "无可用分母" if value is None else f"{value*100:.2f}%"


def build(evidence, runtime, signals=(), route="unknown", adapter=None, capture_status="not_requested"):
    e={**evidence,"runtime":runtime}
    correlation=correlate(e,signals,route,adapter,capture_status)
    e.pop("anchors",None)
    c,s,l,p,i=(e[k] for k in ("checks","sampling","latency","shadow","incidents"))
    facts=[
        claim(f"自动检查 {c['automatic']} 次，UP {c['up']} 次，DOWN {c['down']} 次。观测可用率为 {percent(c['availability'])}。","checks"),
        claim(f"按持续启用、每 60 秒一次估算，{s['expected_slots']} 个采样时段中有 {s['occupied_slots']} 个有记录，覆盖率 {percent(s['coverage'])}。","sampling"),
        claim(f"授权范围内共 {p['eligible']} 个锚点，已评分 {p['scored']} 个，评分覆盖率 {percent(p['coverage'])}。","shadow"),
        claim(f"与报告区间重叠的已记录 Incident 为 {i['overlapping']} 个。","incidents"),
        claim(f"HTTP 状态分布 {json.dumps(c['http_status'])}，错误类别分布 {json.dumps(c['errors'])}。","checks"),
    ]
    if l["valid_successes"]:
        facts.append(claim(f"{l['valid_successes']} 个有效成功响应的 p50 / p95 / p99 为 "
                           f"{l['p50_ms']:.2f} / {l['p95_ms']:.2f} / {l['p99_ms']:.2f} ms。","latency"))
    for incident in i["first_20"]:
        end=incident["closed_in_or_before_period_end"]
        state=f"在 {end} 关闭" if end else "在区间结束前没有关闭记录"
        facts.append(claim(f"Incident {incident['id']} 在 {incident['opened']} 开启，{state}。","incidents"))
    obs=[]
    missing=[claim("没有应用请求日志，无法确认服务内部的故障原因。","scope")]
    if not correlation["summary"]["host"] or not correlation["summary"]["network"]:
        missing.append(claim("此区间的宿主机或网络证据缺失。","scope"))
    external=correlation["summary"]["network"].get("external-control/control_reachable",{})
    if route!="external" or not external.get("quality_counts",{}).get("ok"):
        missing.append(claim(PATH_UNKNOWN+" 本地 API 的成功记录只覆盖其本地路径。","scope"))
    checks={}
    def recommend(key,text,*refs):
        checks[key]=claim(text,*refs)
    if c["down"]:
        obs.append(claim(f"检查端观测到 {c['down']} 次不可用。HTTP 返回码及连接错误类别保存在证据中。","checks"))
        recommend("http","按 UTC 对齐失败检查、返回状态与目标服务日志。","checks")
    if l["slow_successes"]:
        obs.append(claim(f"{l['slow_successes']} 次成功响应耗时达到 {l['slow_ms']:.0f} ms。","latency"))
        recommend("latency","复核成功响应的延迟分布及同时间段的应用耗时。","latency")
    if s["gaps_over_120s"]:
        longest=s["longest_gap"]
        obs.append(claim(f"超过 120 秒的采样空档共 {s['gaps_over_120s']} 段。最长一段从 {longest['start']} 至 "
                         f"{longest['end']}，共 {longest['seconds']:.1f} 秒。","sampling"))
        recommend("gaps","对照 Worker 周期、数据库连接和系统睡眠/唤醒时间。","sampling")
    if s["coverage"]<1:
        missing.append(claim("部分采样时段没有检查，无法推断这些时段的服务状态。","sampling"))
    if not l["valid_successes"] or l["missing_or_invalid"]:
        missing.append(claim(f"有效成功延迟样本 {l['valid_successes']} 个，缺失或无效的成功延迟 {l['missing_or_invalid']} 个。","latency"))
    if not p["authorization"]:
        missing.append(claim("此目标和 revision 没有可核实的 fixed-v1 授权。","shadow"))
    kinds=p["status_counts"]
    if kinds:
        facts.append(claim("Shadow 锚点状态分布 "+json.dumps(kinds,sort_keys=True)+"。","shadow"))
    if p["anomaly_episodes"]:
        obs.append(claim(f"{kinds['anomaly']} 个异常评分构成 {p['anomaly_episodes']} 段连续异常评分。","shadow"))
    for status,message in (("model_unavailable","模型不可用"),("temporary_failure","推理临时失败"),
                           ("insufficient_data","窗口样本不足"),("invalid_input","输入无效"),("unprocessed","尚无预测记录")):
        if kinds.get(status):
            missing.append(claim(f"{kinds[status]} 个锚点{message}，没有有效评分。","shadow"))
    if p["eligible"]>p["scored"]:
        recommend("shadow","检查模型就绪、积压和最近一次成功轮询。","shadow","runtime")
    detector=runtime["detector"]["state"]
    if detector=="unknown":
        missing.append(claim("缺少 Detector 进程观测，Incident 计数无法证明检测器正在运行。","runtime","incidents"))
    else:
        facts.append(claim(f"操作方在 {runtime['detector']['observed_at']} 观察到 Detector "
                           +("已停止。" if detector=="stopped" else "正在运行。"),"runtime"))
    prom=runtime["prometheus"]
    if prom["samples"].get("statusmonitor-ai/statusmonitor_ai_model_ready",{}).get("value")==0:
        obs.append(claim("运行快照显示 Shadow 评分器尚未就绪。","runtime"))
    if prom["samples"]:
        facts.append(claim("运行快照 "+", ".join(f"{k}={v['value']}" for k,v in sorted(prom["samples"].items()))+"。","runtime"))
    if len(prom["samples"])<5:
        missing.append(claim("Prometheus 运行快照不完整，可用性、就绪或积压的缺失序列保留为未知。","runtime"))
    recommend("correlate","保留独立 UTC 事件记录，并与相同时间范围的采样对齐。","scope")
    causes=[claim("证据不足，无法确定根因。","checks","sampling","runtime")]
    if s["gaps_over_120s"]:
        causes.append(claim("空档可能来自检查暂停或结果未持久化，现有记录无法区分。","sampling"))
    candidate_refs={}
    for event in correlation["timeline"]:
        for candidate in event["candidates"]:
            code=candidate["code"]
            if code in candidate_refs or code=="insufficient":
                continue
            candidate_refs[code]=candidate["supporting"]
            causes.append(claim(candidate["title"]+"。时间线列出支持、反向和缺失证据。","correlation_summary"))
            recommend("candidate_"+code,candidate["next_check"],"correlation_summary")
    e["correlation_summary"]={"first_supporting_ids_by_candidate":candidate_refs,
                              "reference_dictionary":"correlation.evidence"}
    report=dict(version="monitor-report-v1",scope=e["scope"],
        summary=claim(f"Monitor {e['scope']['monitor']}、revision {e['scope']['revision']} 共记录 "
                      f"{c['automatic']} 次自动检查，{c['down']} 次 DOWN，{kinds.get('anomaly',0)} 个异常评分。","checks","shadow"),
        confirmed_facts=facts,observed_anomalies=obs,
        possible_causes=causes,
        supporting_evidence=e,missing_evidence=missing,recommended_diagnostic_checks=checks,
        limitations=[claim("可用率的分母为实际检查次数。采样覆盖假设整个区间持续启用。","checks","sampling"),
                     claim("按检查时间选择锚点，预测和 Incident 取数据库快照中已知的信息。运行证据仅对应其观察时刻。","scope","runtime"),
                     claim("fixed-v1 为工程基线，异常评分没有模型质量批准。","shadow")])
    report["correlation"]=correlation
    return report


def render(report):
    scope=report["scope"]
    lines=[f"{scope['start']} 至 {scope['end']}（UTC，右端不含）",
           f"数据库快照 {scope['snapshot_at']}",report["summary"]["text"]]
    for key,label in (("confirmed_facts","已确认事实"),("observed_anomalies","观察到的异常"),
                      ("possible_causes","可能原因"),("missing_evidence","缺失证据"),
                      ("recommended_diagnostic_checks","排查建议"),("limitations","局限")):
        items=report[key]
        if isinstance(items,dict):
            items=items.values()
        lines.append(label)
        lines.extend(f"  {item['text']} [{', '.join(item['evidence'])}]" for item in items)
        if not items:
            lines.append("  当前证据中没有此类记录。")
    if "provider" in report:
        lines.append("报告辅助模式 "+report["provider"]["status"])
    corr=report["correlation"]
    archive=corr.get("host_archive",{})
    if "samples" in archive:
        lines.append(f"宿主机历史包含 {archive['samples']} 个采样时刻，内部长空档 {archive['internal_gaps']} 个。")
        if archive["samples"]:
            lines.append(f"区间内首末采样（UTC） {archive['first_utc']} 至 {archive['last_utc']}。")
    if archive.get("status") in {"archive_absent","archive_empty_in_scope","archive_scope_too_large"}:
        lines.append("该区间未取得可用于关联的宿主机历史；原因仍待核实。")
    limited=archive.get("status")=="archive_event_neighborhoods"
    if limited:
        lines.append("区间较大，仅显示异常邻近观测；资源峰值只覆盖这些观测。")
    if corr["capture_status"]=="invalid_or_unavailable":
        lines.append("指定的采样文件无法读取或校验，以下保留其余证据。")
    for key,label in (("host","宿主机资源"),("network","网络活动")):
        lines.append(label)
        for name,item in corr["summary"][key].items():
            value=item.get("maximum")
            label="邻近观测最大值" if limited else "区间最大值"
            lines.append(f"  {name}　{label} {value if value is not None else '未知'} {item['unit']}，"
                         f"质量分布 {item['quality_counts']} [{item.get('maximum_evidence',item['last_evidence'])}]")
        if not corr["summary"][key]:
            lines.append("  入选的异常邻近区间没有观测。" if limited else "  此区间没有观测。")
    lines.append("异常时间线（UTC）")
    for event in corr["timeline"]:
        lines.append(f"  {event['at']} {event['kind']} [{event['anchor']}]")
        if event["related"]:
            lines.append("    相关检查、预测或 Incident："+", ".join(event["related"]))
        if event["excluded"]:
            lines.append("    已排除："+", ".join(f"{x['evidence']} ({x['reason']})" for x in event["excluded"]))
        for c in event["candidates"]:
            def describe(key):
                v=corr["evidence"][key]
                return f"{v['metric']}={v['value']} {v['unit']} [{key}]"
            lines.append(f"    {c['title']}。支持 {', '.join(map(describe,c['supporting']))}；反向证据 "
                         f"{', '.join(map(describe,c['contradictory'])) or '未观察到'}。{' '.join(c['missing'])} {c['next_check']}")
    if corr["timeline_omitted"]:
        lines.append(f"  时间线另有 {corr['timeline_omitted']} 个条目超出明细上限。")
    if "explanation" in report:
        lines.extend(report["explanation"]["sentences"])
    run=report.get("diagnostic_run")
    if run:
        lines.append(f"诊断模式 {run['mode']}，模型 {run['model']}，提示版本 {run['prompt_version']}，"
                     f"证据版本 {run['evidence_version']}，校验 {run['validation']}，"
                     f"回退 {run['fallback']}，真实模型参与成稿 {run['real_llm_report']}。")
        if run.get("reason"):
            lines.append("回退原因 "+run["reason"])
        receipt=report.get("diagnostic_provider")
        if receipt:
            usage=receipt["usage"]
            def known(key):
                return "未知" if usage[key] is None else str(usage[key])
            lines.append(f"外部请求 {run['external_requests']} 次，输入 / 输出 token "
                         f"{known('input_tokens')} / {known('output_tokens')}，估算费用 "
                         f"{known('known_cost_usd')} USD，各次尝试耗时 {receipt.get('attempt_latency_ms',[])} ms。")
    diagnosis=report.get("grounded_diagnosis")
    if diagnosis:
        lines.append("经本地校验的诊断摘要")
        lines.append(diagnosis["summary"])
        lines.extend(f"  [{v['alias']}] {v['text']} [{v['reference']}]" for v in diagnosis["confirmed"])
        for h in diagnosis["candidates"]:
            lines.append("  "+h["explanation"])
        lines.extend(diagnosis["alternatives"]+diagnosis["missing"]+diagnosis["recommended_checks"]+[diagnosis["limitation"]])
    return "\n".join(lines)
