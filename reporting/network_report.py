"""Evidence-specific controlled natural language for a single, model-authored paragraph.

The model writes text, not template IDs. Every factual predicate, number, polarity
and qualifier must parse against the selected relation. No arbitrary suffixes.
"""
import re

from reporting.grounded import object_schema
from reporting.provider import OutputRejection

VERSION = "network-grounded-report-v3"
LANGUAGES = ("zh-CN", "ja-JP", "en-US")
OUTPUT = 1280
INSTRUCTIONS = (
    "Return a single report or null to abstain. Select the most useful investigation with its optional "
    "follow-up inside the matching report. Keep the exact citations. Write the observation and any "
    "counterexample in text, a practical comparison in advice, and the uncertainty in limit. "
    "Use the requested language. Choose the clearest phrasing and sentence order for this evidence. "
    "Respect the patterns for each sentence. Never assert causation or invent values. Do not execute checks."
)

# Reviewed nouns and objects of comparison, not prewritten reports. Each row
# describes an investigation scope and the records the reader can compare.
CHECK = {
    "http_issue": (
        ("返回响应的服务或中间节点", "同一服务在相近时间的 HTTP 状态码"),
        ("応答したサービスや中継機器", "同じサービスの前後の HTTP ステータス"),
        ("the service or an intermediary", "HTTP status codes for the same service around that time")),
    "dns_issue": (
        ("域名或解析器", "同一解析器对不同域名的查询结果"),
        ("ドメイン名や DNS サーバー", "同じ DNS サーバーで別の名前を調べた結果"),
        ("the name or resolver", "lookups for different names on the same resolver")),
    "tcp_issue": (
        ("连接路径或目标端口", "相同路径下目标和对照端点的连接记录"),
        ("通信経路や接続先のポート", "同じ経路での対象と比較先の接続記録"),
        ("the connection path or listening service", "connection records for both destinations on the same path")),
    "tls_issue": (
        ("安全连接的协商过程", "相同主机名在不同时间的 TLS 握手记录"),
        ("暗号化通信の開始処理", "同じホスト名の異なる時刻の TLS 接続記録"),
        ("the secure handshake", "TLS records for the same host at different times")),
    "timeout_issue": (
        ("请求超时前的等待阶段", "已有记录中各个连接阶段的耗时"),
        ("タイムアウトの直前の処理", "記録に残っている各接続段階の所要時間"),
        ("the stage before the timeout", "the durations of individual stages in saved requests")),
    "proxy_issue": (
        ("代理连接", "同一目标经代理和直连时的已有记录"),
        ("プロキシ接続", "同じ宛先へのプロキシ経由と直接接続の記録"),
        ("the proxy connection", "existing direct and proxied results for the same destination")),
    "path_unverified": (
        ("实际使用的网络路径", "预期网卡与系统路由记录中的网卡"),
        ("実際に使われた経路", "想定したアダプターと経路の記録にあるアダプター"),
        ("the selected path", "the intended adapter with the one in the route record")),
    "latency_rise": (
        ("耗时增长的阶段", "相同路径和目标的历史分阶段耗时"),
        ("時間がかかった処理", "同じ経路と宛先での過去の処理時間"),
        ("the slower part of the request", "timings by stage for the same path and destination")),
    "interface_signal": (
        ("本机所用的网络适配器", "同一网卡在问题前后的状态和计数器"),
        ("使用中のアダプター", "症状の前後での同じアダプターの状態とカウンター"),
        ("the active network adapter", "adapter state and counters before and after the symptom")),
    "echo_incomplete": (
        ("网关或回显响应策略", "同时段的网关回显和网站响应记录"),
        ("ゲートウェイや応答の制限", "同じ時間帯のゲートウェイとサイトの応答記録"),
        ("the gateway or its echo policy", "gateway replies with web responses from the same period")),
    "available_memory": (
        ("本机内存压力", "可用内存和同一时段的分页活动"),
        ("端末のメモリ負荷", "空きメモリと同じ時間帯のページングの推移"),
        ("local memory pressure", "available memory with paging activity over the same period")),
    "cpu": (
        ("本机处理器负载", "同一时段各个进程与整机的 CPU 占用率"),
        ("端末の CPU 負荷", "同じ時間帯のプロセス別と全体の CPU 使用率"),
        ("local CPU load", "CPU usage by process with total usage at the same time")),
    "disk": (
        ("本机磁盘等待时间", "同一磁盘在相同时段的延迟和读写次数"),
        ("端末のディスク待ち時間", "同じ時間帯のディスクの遅延と読み書きの回数"),
        ("local disk activity", "latency with operation counts on the same disk at the same time")),
    "normal": (
        ("出现症状时的连接情况", "症状发生时与本次检测的同路径记录"),
        ("症状が出た時の通信状態", "症状が出た時と今回の同じ経路の記録"),
        ("the connection when symptoms occur", "this result with a saved test on the same path during the symptom")),
}
CHECK["gateway_unreachable"] = CHECK["echo_incomplete"]

# The corresponding deterministic rule must have fired. Never interpolate an
# external label, unreviewed error message, address or route identifier.
SIGNAL = {
    "dns_issue": ("域名解析未成功", "名前解決が完了しませんでした", "name resolution did not succeed"),
    "tcp_issue": ("未能建立 TCP 连接", "TCP 接続を確立できませんでした", "the TCP connection failed"),
    "tls_issue": ("TLS 握手未成功", "TLS 接続が成立しませんでした", "the TLS handshake failed"),
    "timeout_issue": ("请求超时", "要求がタイムアウトしました", "a request timed out"),
    "proxy_issue": ("代理连接阶段出现异常", "プロキシ接続に問題がありました", "the proxy stage failed"),
    "path_unverified": ("实际路径未得到确认", "使用経路を確認できませんでした", "the intended path could not be verified"),
    "interface_signal": ("使用中的网卡有异常信号", "使用中のアダプターに異常の兆候がありました",
                         "the active adapter showed a warning sign"),
}
MEASURE = {
    "cpu": ("CPU 占用率", "CPU 使用率", "CPU usage"),
    "available_memory": ("可用内存", "空きメモリ", "available memory"),
    "read_latency": ("磁盘读取延迟", "ディスクの読み取り遅延", "disk read latency"),
    "write_latency": ("磁盘写入延迟", "ディスクの書き込み遅延", "disk write latency"),
    "elapsed_ms": ("请求耗时", "要求の所要時間", "request duration"),
    "echo_replies": ("网关回显回复数", "ゲートウェイからの応答数", "the gateway reply count"),
}


def successful(fact):
    return (fact["metric"] == "transfer" and fact["quality"] == "observed"
            and type(fact["value"]) is int and 200 <= fact["value"] < 400)


def observation(rule, facts, index):
    main = facts[0]
    metric, value = main["metric"], main["value"]
    if rule in ("normal", "http_issue"):
        if rule == "http_issue" and not (
            main["quality"] == "observed" and type(value) is int and 400 <= value < 600
        ):
            raise ValueError("Invalid HTTP finding")
        if len(facts) == 2 and facts[0]["value"] == facts[1]["value"]:
            return (f"两个端点(均返回了|都返回了) HTTP {value}",
                    f"両方の接続先から HTTP {value} が返りました",
                    f"both (endpoints|destinations) returned HTTP {value}")[index]
        codes = ("、", "、", " and ")[index].join("HTTP " + str(f["value"]) for f in facts)
        return ("(收到的响应为|记录到的响应是)" + codes,
                "記録された応答は" + codes + "でした",
                "(the recorded response was |the result was )" + codes if len(facts) == 1
                else "(the recorded responses were |the results were )" + codes)[index]
    if rule in SIGNAL:
        return SIGNAL[rule][index]
    if type(value) not in (int, float) or main["quality"] not in ("ok", "observed"):
        raise ValueError("Invalid reading")
    label = MEASURE[metric][index]
    unit = main["unit"] if metric != "echo_replies" else ""
    if metric == "available_memory" and unit == "B" and value % 1048576 == 0:
        value, unit = int(value // 1048576), "MiB"
    reading = re.escape(str(value)) + ((" " + unit) if unit else "")
    return (label + "(为|测得)" + reading, label + "は" + reading + "でした",
            label + " (was|measured) " + reading)[index]


def clauses(bundle, relation, index):
    rule = relation["rule"]
    facts = [bundle["facts"][key] for key in relation["supporting"]]
    observed = observation(rule, facts, index)
    if rule == "latency_rise" and "reference_ms" in relation:
        median = re.escape(str(relation["reference_ms"]["median_ms"]))
        observed += (f"，高于可比历史记录的中位数 {median} ms",
                     f"。同じ条件での過去の中央値は {median} ms です",
                     f", above the historical median of {median} ms")[index]
    focus = rule
    if rule == "host_pressure":
        metric = facts[0]["metric"]
        focus = "disk" if metric in ("read_latency", "write_latency") else metric
    scope, comparison = CHECK[focus][index]
    context = ("本次检测", "今回の検査", "this test")
    if bundle["evidence_origin"] == "synthetic_fixture":
        context = ("本次模拟检测", "今回の模擬検査", "this simulated test")
    elif bundle["observation"] == "archived_public_measurement":
        context = ("这份历史测量", "この過去の測定", "this historical measurement")
    elif "public_unmeasured" in bundle["missing"]:
        context = ("本次本地检测", "今回のローカル検査", "this local test")
    contrary = [bundle["facts"][key] for key in relation["contrary"]]
    balance = ""
    if contrary:
        if not all(map(successful, contrary)):
            raise ValueError("Unsupported counterevidence")
        code = str(contrary[0]["value"])
        balance = (f"。(同时|不过)，另一次请求(收到了|返回了) HTTP {code}，不能据此认定连接全面中断",
                   f"。(一方で|ただし)、別の要求には HTTP {code} の応答があり、全面的な切断とは断定できません",
                   rf"\. (However, another|Another) request returned HTTP {code}, so a complete outage is unproven")[index]
    limit = ("根因仍无法确定", "原因はまだ特定できません", "the cause remains unknown")
    if "public_unmeasured" in bundle["missing"]:
        limit = ("本次没有验证公网连接，根因仍无法确定", "外部への接続は未確認で、原因はまだ特定できません",
                 "internet access was not tested and the cause remains unknown")
    elif bundle["unresolved"]:
        limit = ("还有互相矛盾的记录，根因仍无法确定", "記録に食い違いがあり、原因はまだ特定できません",
                 "some records conflict and the cause remains unknown")
    elif rule == "normal":
        limit = ("一次检测无法排除间歇性问题，也无法确定根因", "この結果だけでは断続的な障害の有無や原因は分かりません",
                 "one test cannot rule out intermittent problems or establish a cause")
    elif "baseline_insufficient" in bundle["missing"]:
        limit = ("可比的历史记录不足，根因仍无法确定", "比較できる履歴が足りず、原因はまだ特定できません",
                 "comparable history is limited and the cause remains unknown")
    # Allow a direct comparison or a purpose clause. Both orders
    # preserve the counterexample and uncertainty, regardless of the wording.
    prefix = ""
    if "window" in bundle:
        w = bundle["window"]
        n, ok, errors, overlap = (w[k] for k in ("samples", "ok", "errors", "overlap"))
        samples = "sample" if n == 1 else "samples"
        requests = "request" if ok == 1 else "requests"
        prefix = (f"选定时段内共有{n}个样本，其中请求成功{ok}次、失败{errors}次。",
                  f"選択期間の{n}件の測定で、要求の成功は{ok}件、失敗は{errors}件でした。",
                  f"In the selected window of {n} {samples}, {ok} {requests} succeeded and {errors} failed. ")[index]
        if "public_unmeasured" not in bundle["missing"]:
            checks = "check" if ok == 1 else "checks"
            prefix = (f"选定时段内共有{n}个样本，网站 HTTPS 检测成功{ok}次、失败{errors}次。",
                      f"選択期間の{n}件の測定で、サイトの HTTPS 確認は成功{ok}件、失敗{errors}件でした。",
                      f"In the selected window of {n} {samples}, {ok} HTTPS {checks} succeeded and {errors} failed. ")[index]
        if not ok and not errors:
            prefix = (f"选定时段内共有{n}个样本。", f"選択期間に{n}件を測定しました。",
                      f"The selected window contains {n} {samples}. ")[index]
        if w["jumps"]:
            prefix += ("相邻回显时间出现明显变化。", "連続する応答時間に大きな変化がありました。",
                       "Consecutive echo times varied noticeably. ")[index]
        if w["attempts"] and not w["replied"]:
            prefix += ("有结果的 ICMP 探测均未收到回复，这不能证明业务丢包。",
                       "結果のある ICMP 測定はすべて無応答でしたが、実通信の損失は未確認です。",
                       "No ICMP echo replies were observed. This does not establish application packet loss. ")[index]
        elif w["attempts"] > w["replied"]:
            prefix += ("部分 ICMP 回显没有回复，这不能证明业务丢包。", "一部の ICMP 測定は無応答でしたが、実通信の損失は未確認です。",
                       "Some ICMP echo replies were missing. This does not establish application packet loss. ")[index]
        if w["gap_count"] or w["missing"]:
            prefix += ("部分时间或指标缺少观测。", "一部の時間帯または指標に欠測があります。",
                       "Some intervals or measurements are missing. ")[index]
        if overlap:
            count = "sample" if overlap == 1 else "samples"
            prefix += (f"其中{overlap}次网络异常与本机压力同时出现。",
                       f"通信異常と端末負荷が重なったのは{overlap}回です。",
                       f"Network issues and local pressure coincided in {overlap} {count}. ")[index]
        limit = ("观测只覆盖已采样的时段，无法据此判断长期稳定性或确定根因",
                 "測定した範囲だけでは長期的な安定性や原因は分かりません",
                 "these samples cannot establish long-term stability or a root cause")
        if "public_unmeasured" in bundle["missing"]:
            prefix += ("没有测试公网。", "外部への接続は未確認です。", "Internet access was not tested. ")[index]
    if index == 0:
        lead = f"{context[0]}(中|显示)，{observed}{balance}。"
        check = (f"((可以先关注|建议先核查|值得进一步了解的是){scope}。|"
                 f"要进一步了解{scope}，)(如果有相关记录，请|排查时，可以|下一步，建议|请)(对照|比较)"
                 f"{comparison}(，留意是否有差别|)。")
        caveat = f"(目前|就现有证据而言)，{limit[0]}。"
    elif index == 1:
        lead = f"{context[1]}(では|の結果では)、{observed}{balance}。"
        check = (f"((まずは|次に){scope}を(確認するとよいでしょう|調べてみてください)。|"
                 f"{scope}を調べるには、)(記録があれば、|切り分けのため、|)"
                 f"{comparison}を(比較してください|見比べてみましょう)。")
        caveat = f"(現時点では|今のところ)、{limit[1]}。"
    else:
        lead = rf"(In|During) {context[2]}, {observed}{balance}\. "
        check = (rf"((It may help to check|One area to examine is|Start by checking) {scope}\. "
                 rf"(If records are available, compare|For a closer look, compare|Compare)|"
                 rf"To (investigate|check) {scope}, (try comparing|compare)) {comparison}"
                 rf"( and look for differences|)\.")
        caveat = rf"(For now|With the evidence available), {limit[2]}\."
    return prefix.replace(".", r"\.") + lead.rstrip(), check, caveat


def paragraph(bundle, relation, index):
    lead, check, caveat = clauses(bundle, relation, index)
    space = " " if index == 2 else ""
    lead += space
    return f"{lead}({check}{space}{caveat}|{caveat}{space}{check})"


def relations(bundle, summary):
    if bundle["findings"]:
        return bundle["findings"]
    facts = bundle["facts"]
    if (summary in {"both_responded", "both_local", "path_responded", "measured_success"}
            and not bundle["unresolved"] and facts and all(map(successful, facts.values()))):
        return {"normal": dict(rule="normal", supporting=list(facts), contrary=[], knowledge=[])}
    return {}


def contract(prepared, language, summary, options):
    index = LANGUAGES.index(language)
    bundle = prepared["bundle"]
    choices = relations(bundle, summary)
    prepared["report"] = dict(language=language, relations=choices)
    variants = []
    for name, relation in choices.items():
        lead, advice, limit = clauses(bundle, relation, index)
        # One branch binds the lead test, optional follow-up, evidence roles and exact ordered citations.
        # An array of enum values alone also admitted duplicates, permutations and foreign first plans.
        picks = [p for p, value in options.items() if value[0] == name]
        if not picks and name != "normal":
            raise ValueError("No matching option")
        variants.append(object_schema({
            "finding": dict(type="string", enum=[name]),
            "option": dict(type="string", enum=picks or ["none"]),
            **{role: dict(type="string", enum=["|".join(relation[role]) or "-"])
               for role in ("supporting", "contrary", "knowledge")},
            "text": dict(type="string", pattern="^" + lead + "$"),
            "advice": dict(type="string", pattern="^" + advice + "$"),
            "limit": dict(type="string", pattern="^" + limit + "$"),
            "order": dict(type="string", enum=["advice_first", "limit_first"]),
        }))
    return {"anyOf": [*variants, {"type": "null"}]}


def compose(report, prepared, options):
    if report is None:
        return dict(plan=[], report=None)
    fields = {"finding", "option", "supporting", "contrary", "knowledge", "text", "advice", "limit", "order"}
    if not isinstance(report, dict) or set(report) != fields or any(type(x) is not str for x in report.values()):
        raise OutputRejection("report_shape", "report")
    name = report["finding"]
    relation = prepared["report"]["relations"].get(name)
    option = report["option"]
    if not relation or (option == "none" and name != "normal") or (
            option != "none" and (option not in options or options[option][0] != name)):
        raise OutputRejection("report_plan", "report")
    result = {"finding": name}
    for role in ("supporting", "contrary", "knowledge"):
        if report[role] != ("|".join(relation[role]) or "-"):
            raise OutputRejection("report_" + role, "report")
        result[role] = list(relation[role])
    index = LANGUAGES.index(prepared["report"]["language"])
    patterns = clauses(prepared["bundle"], relation, index)
    for key, pattern in zip(("text", "advice", "limit"), patterns, strict=True):
        if len(report[key]) > 1500 or not re.fullmatch(pattern, report[key]):
            raise OutputRejection("report_" + key, "report")
    if report["order"] not in ("advice_first", "limit_first"):
        raise OutputRejection("report_shape", "report")
    tail = ["advice", "limit"] if report["order"] == "advice_first" else ["limit", "advice"]
    result["text"] = (" " if index == 2 else "").join(report[k] for k in ["text", *tail])
    return dict(plan=[] if option == "none" else [option], report=result)


def validate(report, prepared, plan):
    """Check role, origin, procedure, knowledge and prose again after decoding."""
    meta = prepared["report"]
    bundle = prepared["bundle"]
    first = plan["accepted"][0] if plan["accepted"] else None
    key = first["finding"] if first else "normal"
    relation = meta["relations"].get(key)
    if (not relation or plan["rejected"] or not isinstance(report, dict)
            or set(report) != {"finding", "supporting", "contrary", "knowledge", "text"}
            or report["finding"] != key
            or any(report[role] != relation[role] for role in ("supporting", "contrary", "knowledge"))):
        raise OutputRejection("report_binding", "report")
    for alias in report["supporting"] + report["contrary"]:
        if alias not in bundle["facts"] or alias not in prepared["local_refs"]:
            raise OutputRejection("report_evidence", "report")
    for citation in report["knowledge"]:
        card = prepared["cards"].get(citation)
        if not card or bundle["knowledge"].get(citation) != dict(digest=card["digest"], **card["comparison"]):
            raise OutputRejection("report_knowledge", "report")
    language = meta["language"]
    text = report["text"]
    if (not isinstance(text, str) or len(text) > 1500
            or not re.fullmatch(paragraph(bundle, relation, LANGUAGES.index(language)), text)):
        raise OutputRejection("report_wording", "report")
    return {**report, "language": language}
