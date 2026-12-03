"""Local reader views of the same report. No provider, database or scoring calls."""
import json
from pathlib import Path

from reporting.narrative import KINDS
from reporting.correlation import PATH_UNKNOWN


def format_options(parser):
    parser.add_argument("--format", choices=("text", "markdown", "json"), help="Default: Chinese text")
    parser.add_argument("--output", type=Path, help="Export UTF-8 Markdown to a new private .md file")


def selected_format(args, parser):
    if args.output:
        if args.format not in (None, "markdown") or args.output.suffix.lower() != ".md":
            parser.error("File export requires Markdown and a new .md file.")
        path = args.output.resolve()
        if path.is_relative_to(Path(__file__).resolve().parents[1]) or path.exists() or not path.parent.is_dir():
            parser.error("Choose a new .md file in an existing private directory outside the checkout.")
        return "markdown"
    return args.format or "text"


def origin(run):
    if run.get("fallback"):
        reason = run.get("reason", "unknown")
        if reason=="invalid_response" and run.get("prompt_version")=="grounded-zh-v2" and run.get("structured_validity") is True:
            return ("确定性回退报告。模型回答通过 JSON 结构检查，随后未通过本地校验（invalid_response）。"
                    "旧台账未保存被拒绝的回答和失败字段，具体原因未知。")
        return f"确定性回退报告。请求的诊断未通过或不可用（{reason}），正文采用本地证据。"
    if run.get("validation") == "passed" and run.get("real_llm_report") and run.get("external_requests", 0) > 0:
        return f"真实 LLM 诊断 · {run['model']} · 已通过本地事实校验。"
    if run.get("mode") in {"mock", "legacy_mock", "openai"}:
        return "模拟诊断 · 本地生成，未使用真实 LLM 成稿。"
    return "确定性报告 · 本地生成。"


def paragraphs(lines):
    out = []
    for line in lines:
        if out and out[-1] and line and line.startswith("- ") != out[-1].startswith("- "):
            out.append("")
        out.append(line)
    return "\n".join(out)


def cited(item):
    return item["text"] + " [" + ", ".join(item["evidence"]) + "]"


def describe(row):
    metric, value, unit = row["metric"], row["value"], row["unit"]
    if metric == "control_reachable":
        return "同路径对照可达" if value else "同路径对照不可达"
    if metric == "http_error":
        return f"收到 HTTP {value}"
    if metric == "transport_error":
        return {"timeout":"等待响应超时", "connection":"连接失败"}.get(value,"未取得有效响应")
    if metric == "gap":
        return f"采样空档持续 {value:g} 秒"
    if metric in {"suspend", "resume"}:
        return "记录到休眠事件" if metric == "suspend" else "记录到恢复事件"
    labels = {"cpu":"CPU 利用率","write_latency":"磁盘写延迟","read_latency":"磁盘读延迟",
              "slow_success":"成功请求耗时","rx":"网卡接收速率","tx":"网卡发送速率",
              "rx_capacity":"协商接收速率","tx_capacity":"协商发送速率"}
    if metric in {"incident","shadow_anomaly"}:
        return KINDS[metric]
    return f"{labels.get(metric,metric)} {value} {unit}"


def render(report, markdown=False, *, state=None):
    run = report.get("diagnostic_run", {})
    corr = report["correlation"]
    evidence = report["supporting_evidence"]
    checks, sample, latency, shadow = (evidence[k] for k in ("checks","sampling","latency","shadow"))
    scope = report["scope"]
    title = ("合成案例 · " + run["case"]) if run.get("origin") == "synthetic" else f"Monitor {scope['monitor']} · 配置版本 {scope['revision']}"
    lines = [("# " if markdown else "") + title, "", origin(run),
             f"{scope['start']} 至 {scope['end']}（UTC，右端不含）。"]
    if state == "evaluation_error":
        lines.append("独立评估器未能完成此案评分。")
    if run.get("prompt_version"):
        lines.append(f"提示版本 {run['prompt_version']}。")
    def section(name):
        lines.extend(["", ("## " if markdown else "") + name, ""])

    section("总体运行状况")
    diagnosis = report.get("grounded_diagnosis") if run.get("validation") == "passed" and not run.get("fallback") else None
    if diagnosis:
        lines.append(diagnosis["summary"])
        lines.append("")
    if diagnosis and checks["automatic"]:
        lines.append(f"据此，已完成检查的观测可用率为 {checks['availability']:.2%}。[checks]")
    elif checks["automatic"]:
        lines.append(f"实际观测到的 {checks['automatic']} 次检查中，{checks['up']} 次 UP、{checks['down']} 次 DOWN，"
                     f"观测可用率 {checks['availability']:.2%}。[checks]")
    else:
        lines.append("这个区间没有自动检查，服务可用率未知。[checks]")
    lines.append(f"预计 {sample['expected_slots']} 个采样时段，实际覆盖 {sample['occupied_slots']} 个。"
                 f"Shadow 有 {shadow['eligible']} 个授权锚点，其中 {shadow['scored']} 个已有有效评分。[sampling, shadow]")
    if latency["valid_successes"]:
        lines.append(f"{latency['valid_successes']} 个有效成功响应的 p95 为 {latency['p95_ms']:.2f} ms。[latency]")
    if not checks["down"] and latency["slow_successes"]:
        lines.append(f"检查均成功，但其中 {latency['slow_successes']} 次达到 {latency['slow_ms']:g} ms 的慢响应阈值，"
                     "本区间表现为响应变慢。[checks, latency]")
    if checks["down"] and sample["gaps_over_120s"]:
        lines.append("有记录的失败和没有采样的时段分别计量，只有前者进入观测可用率的分母。[checks, sampling]")

    section("主要异常与时间线")
    lines.extend(cited(x) for x in report["observed_anomalies"])
    if not corr["timeline"] and not report["observed_anomalies"]:
        lines.append("已记录的观测中，没有可列入异常时间线的事件。")
    refs = corr["evidence"]
    for event in corr["timeline"]:
        row = refs[event["anchor"]]
        text = f"{event['at']}　{describe(row)} [{event['anchor']}]"
        if event["related"]:
            text += "；关联记录 " + ", ".join(event["related"])
        lines.append("- " + text)
        if event["excluded"]:
            lines.append("  时间或质量不满足关联条件的观测：" + "、".join(x["evidence"] for x in event["excluded"]) + "。")
    if corr["timeline_omitted"]:
        lines.append(f"另有 {corr['timeline_omitted']} 个事件超出明细上限。")
    for fact in report["confirmed_facts"]:
        if any(k in fact["evidence"] for k in ("incidents", "runtime")):
            lines.append(cited(fact))

    section("可能原因与证据")
    if diagnosis:
        aliases = {v["alias"]:v["reference"] for v in diagnosis["confirmed"]}
        for row in diagnosis["candidates"]:
            lines.append(row["explanation"])
        lines.extend(diagnosis["alternatives"])
        lines.append("证据索引：" + "，".join(f"{a} → {ref}" for a,ref in aliases.items()) + "。")
    else:
        for event in corr["timeline"]:
            for candidate in event["candidates"]:
                def observations(role):
                    return "、".join(f"{describe(refs[ref])} [{ref}]" for ref in candidate[role])
                lines.append(f"{candidate['title']}。支持这一判断的观测为{observations('supporting')}。"
                             + ("反向证据为"+observations("contradictory")+"。" if candidate["contradictory"]
                                else "现有记录未提供独立反向证据。") + "".join(candidate["missing"]))
    if not corr["timeline"]:
        lines.append("证据不足，当前没有可归因的异常事件。")
    if "explanation" in report and not run.get("fallback"):
        lines.extend(report["explanation"]["sentences"])

    resources = corr["summary"]
    archive = corr.get("host_archive", {})
    if any(resources[group] for group in ("host", "network")):
        section("同时段的资源观测")
        coverage = "入选事件附近" if archive.get("status") == "archive_event_neighborhoods" else "报告区间内"
        lines.append(coverage+"的资源峰值只描述采样时刻；与具体事件对齐的指标见上方证据。")
        for group in ("host", "network"):
            for series, measure in resources[group].items():
                ref = measure.get("maximum_evidence",measure["last_evidence"])
                if "maximum" in measure:
                    lines.append(f"- {series} 的最大观测值为 {measure['maximum']} {measure['unit']} [{ref}]")
                else:
                    lines.append(f"- {series} 没有有效测量 [{ref}]")

    section("诊断建议")
    if diagnosis:
        lines.extend("- "+x for x in diagnosis["recommended_checks"])
    else:
        lines.extend("- "+cited(x) for x in report["recommended_diagnostic_checks"].values())

    section("证据缺口与结论限制")
    if diagnosis:
        lines.append("".join(diagnosis["missing"]))
    for item in report["missing_evidence"]:
        if diagnosis and item["text"] in {"没有应用请求日志，无法确认服务内部的故障原因。",
                                         "此区间的宿主机或网络证据缺失。"}:
            continue
        # Older saved reports used the external-path warning even for an isolated control.
        if corr["route"] in {"isolated","local"} and item["text"].startswith(PATH_UNKNOWN):
            lines.append("该目标的本地或隔离路径观测无法说明公网状态。[scope]")
        else:
            lines.append(cited(item))
    if "samples" in archive:
        lines.append(f"该区间有 {archive['samples']} 个宿主机采样时刻，内部长空档 {archive['internal_gaps']} 个。")
    if corr.get("capture_status") in {"invalid_or_unavailable","archive_scope_too_large","archive_empty_in_scope","archive_absent"}:
        lines.append("该区间未取得可用的宿主机归档观测。")
    if archive.get("status") == "archive_event_neighborhoods":
        lines.append("较长区间仅选取异常邻近的资源观测。")
    lines.append("证据不足以确认根因。时间重合仅支持候选解释；采样空档内的服务状态未知。")
    lines.extend(cited(x) for x in report["limitations"])
    receipt = report.get("diagnostic_provider")
    if receipt:
        usage = receipt["usage"]
        def measured(key):
            return "未知" if usage.get(key) is None else str(usage[key])
        section("生成记录")
        lines.append(f"外部请求 {run.get('external_requests',0)} 次，输入 / 输出 Token 为 "
                     f"{measured('input_tokens')} / {measured('output_tokens')}，已估费用 {measured('known_cost_usd')} USD。")
        failure = receipt.get("validation_failure")
        if failure:
            lines.append(f"本地校验停在 {failure['path']}（{failure['code']}）。")
    return paragraphs(lines)


def batch_overview(summary, markdown):
    counts = summary["quality"]["counts"]
    title = "冻结合成案例评估"
    mode = "外部模型评估" if summary["mode"]=="openai" else "本地模拟评估"
    lines = [("# " if markdown else "")+title, "",
             f"{mode} · {summary['model']} · {summary['prompt_version'] or '提示版本未知'}",
             f"选定 {summary['selected']} 案，收到 {summary['completed']} 份结果。"
             f"{counts.get('published',0)} 案通过本地验证并发布，{counts.get('fallback',0)} 案回退。"
             f"另有 {summary['unconfirmed']} 个已占用名额的结果未确认。", ""]
    for name,num,den in (("结构有效","valid","cases"),("证据引用准确","resolved","references"),
                         ("事实一致","consistent","published"),("保留不确定性","uncertain","published"),
                         ("无依据候选判断","unsupported","claims"),("回退","fallback","cases")):
        n,d = counts.get(num,0), counts.get(den,0)
        lines.append(f"- {name}　{n}/{d}" + (f"（{n/d:.1%}）" if d else "（无可用分母）"))
    def known(v):
        return "未知" if v is None else str(v)
    usage, latency = summary["usage"], summary["api_latency_ms"]
    lines.extend(["", f"已确认外部请求 {summary['confirmed_external_requests']} 次。"
                  f"延迟 p50 / p95 为 {known(latency['p50'])} / {known(latency['p95'])} ms。"
                  f"输入 / 输出 Token 为 {known(usage['input_tokens'])} / {known(usage['output_tokens'])}。"
                  f"已知估算费用小计 {summary['known_cost_subtotal_usd']:.8g} USD，"
                  f"本批总估算 {known(usage['known_cost_usd'])} USD。", "",
                  ("## " if markdown else "")+"案例结果", ""])
    states = {"validated":"校验通过", "fallback":"确定性回退", "unconfirmed":"结果未确认",
              "pending":"尚未处理", "evaluation_error":"评估器失败"}
    for case in summary["cases"]:
        reason = f"（{case['reason']}）" if case.get("reason") else ""
        lines.append(f"- {case['case']}　{states[case['state']]}{reason}")
    return "\n".join(lines)


def display(value, fmt, output=None, *, kind="report"):
    if fmt == "json":
        text = json.dumps(value, ensure_ascii=False, allow_nan=False, indent=2)
    elif kind == "batch":
        text = batch_overview(value,fmt=="markdown")
    else:
        report = value["report"] if kind=="case" else value
        if report is None:
            text = "案例 " + value["case"] + " 的调用结果尚未确认，当前没有可展示的诊断报告。"
        else:
            text = render(report, markdown=fmt=="markdown", state=value["state"] if kind=="case" else None)
    if output:
        with output.open("x", encoding="utf-8", newline="\n") as handle:
            handle.write(text+"\n")
    else:
        print(text)
