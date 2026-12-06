"""Operator-facing text for local-network-diagnostics-v1."""

from reporting.locales import LANGUAGES, translator


# Stable codes in JSON; localize their interpretation only at the terminal.
MESSAGES = {
    "title": ("本地网络诊断", "ローカルネットワーク診断", "Local network diagnostics"),
    "host": ("Windows 物理网卡", "Windows の物理アダプター", "Windows physical interfaces"),
    "path": ("路径观测", "経路の観測", "Path observations"),
    "next": ("下一步", "次の確認", "Next check"),
    "unknown": ("未知", "不明", "unknown"),
    "old": ("已过期", "期限切れ", "stale"),
    "empty": ("时段内没有物理网卡读数。", "期間内に物理アダプターの測定値がありません。", "No physical interface readings in the window."),
    "no_pairs": ("没有可比较的近期路径结果。", "直近の経路結果に比較可能な組み合わせがありません。", "No comparable recent path results."),
    "not_supplied": ("未指定归档", "記録の指定なし", "archive not supplied"),
    "archive_absent": ("未找到宿主机归档", "ホストの記録が見つかりません", "host archive absent"),
    "archive_empty_in_scope": ("所选时段无记录", "選択期間の記録なし", "no records in this window"),
    "unavailable": ("无法读取宿主机归档", "ホストの記録を読み取れません", "host archive unreadable"),
    "unavailable_or_scope_mismatch": ("归档不可读或范围不匹配", "記録を読み取れないか対象範囲が一致しません", "unreadable archive or scope mismatch"),
    "oversize": ("超过读取上限，请缩短时段。", "読取上限を超えました。期間を短くしてください。", "Read limit exceeded. Shorten the window."),
    "link_down": ("采样时链路处于断开状态。", "観測時にリンクがダウンしていました。", "The link was down at sampling time."),
    "packet_counter_increased": ("采样间隔内出现丢弃或错误，请检查该方向的计数器。", "観測区間に廃棄またはエラーがありました。該当方向のカウンターを確認してください。", "Discards or errors increased during this sample interval. Check that directional counter."),
    "busy_interface": ("该方向流量达到标称链路速率的 80% 或以上。是否影响服务仍需同时段的延迟证据。", "この方向の転送量は公称リンク速度の80%以上でした。サービスへの影響の判断には同時刻の遅延記録が必要です。", "Traffic in this direction reached at least 80% of nominal link speed. Check concurrent latency for a service impact."),
    "need_path_evidence": ("缺少近期目标路径结果。可检查已有授权归档的范围和最近采样时间。", "直近の対象経路の結果がありません。既存の許可済み記録の対象範囲と最終観測時刻を確認してください。", "No recent target path result. Check the scope and last observation in an existing authorized archive."),
    "http_ok": ("最近一次 HEAD 请求成功。若用户仍有症状，请对齐发生时间和实际请求路径。", "直近の HEAD は成功しました。症状が続く場合は、発生時刻と実際の要求経路を照合してください。", "The latest HEAD succeeded. For a reported symptom, match its time and actual request path."),
    "http_redirect": ("该端点返回重定向。请核对预期行为，后续目的地的状态未知。", "リダイレクトが返りました。期待される挙動か確認してください。転送先の状態は不明です。", "The endpoint redirected. Check whether this was expected. The destination's state is unknown."),
    "http_status_error": ("已收到 HTTP 错误状态。请用同时间的目标和代理记录区分响应来源。", "HTTP エラー応答を受信しました。同時刻の対象とプロキシの記録から応答元を確認してください。", "An HTTP error response arrived. Compare target and proxy records at that time to identify the responder."),
    "dns_failure": ("比较同一观测位置的目标与对照解析记录，再判断解析失败范围。", "同じ観測地点の対象と対照先の名前解決記録を比較し、影響範囲を確認してください。", "Compare resolver records for target and control from the same vantage to establish the affected scope."),
    "tcp_failure": ("比较同时段对照连接与目标监听状态，区分目标端口和路径问题。", "同時刻の対照先への接続と対象側の待受状態を照合してください。", "Compare the control connection with the target listener state to distinguish endpoint and path issues."),
    "tls_failure": ("核对同一端点的证书信任、主机时间及 TLS 握手记录。", "対象の証明書の信頼関係、ホスト時刻、TLS ハンドシェイク記録を確認してください。", "Check certificate trust, host time and handshake records for this endpoint."),
    "request_timeout": ("请对齐客户端截止时间与目标端请求记录。仅凭超时无法确定发生在哪个阶段。", "クライアントの期限と対象側の要求記録を照合してください。タイムアウトだけでは発生段階は特定できません。", "Match the client deadline with target request records. A timeout alone does not identify the stage."),
    "protocol_error": ("检查目标协议及同时段端点记录，确认是否在建立连接后出错。", "対象のプロトコルと同時刻の記録を確認し、接続後のエラーかを調べてください。", "Check endpoint protocol and contemporaneous records for an error after connection."),
}


def render(report, lang):
    index = LANGUAGES.index(lang)
    shared = translator(lang)

    def label(key):
        return MESSAGES[key][index]

    def source(key):
        status = report[key]["status"]
        if status in {"archive_scope_too_large", "archive_event_neighborhoods"}:
            return label("oversize")
        return label(status)

    scope = report["scope"]
    lines = [label("title"), f"UTC [{scope['start']}, {scope['end']})", "", label("host")]
    host = report["host"]
    if host["status"] != "archive_loaded":
        lines.append(source("host"))
    elif not host["interfaces"]:
        lines.append(label("empty"))
    for nic, data in host.get("interfaces", {}).items():
        lines.append(nic)
        for metric, r in data["measurements"].items():
            value = f"{r['value']:g} {r['unit']}" if r["value"] is not None else label("unknown")
            note = r["reason"] or r["quality"]
            if not r["fresh"]:
                note += ", " + label("old")
            lines.append(f"  {metric}: {value} ({note}) @ {r['at']} [{r['evidence_id']}]")
        for direction, ratio in data["utilization"].items():
            lines.append(f"  {direction} / nominal: {ratio['percent']:.1f}%")
    for item in report["link_observations"]:
        lines.append(f"{item['scope']} {item.get('metric', '')} {label(item['code'])} [{', '.join(item['evidence'])}]")
    lines.extend(["", label("path")])
    view = report["path"]
    if view["status"] != "loaded":
        lines.append(source("path"))
    else:
        lines.append(f"Monitor {scope['monitor']} / rev {scope['revision']} · {view['vantage']}")
        for role, summary in sorted(view["endpoints"].items()):
            counts = ", ".join(f"{code} × {n}" for code, n in sorted(summary["counts"].items()))
            lines.append(f"  {role} ({summary['zone']}): {counts or label('archive_empty_in_scope')}")
            latest = summary["latest"]
            if latest:
                state = latest["outcome"] or latest["reason"]
                if not summary["fresh"]:
                    state += ", " + label("old")
                lines.append(f"    {state} @ {latest['ended']} [{latest['evidence_id']}]")
                values = {k: label("unknown") if v is None else f"{v:g}" for k, v in latest["timings"].items()}
                lines.append("    " + shared("path.timing", status=latest["status"] or label("unknown"), **values))
        for pair in report["comparisons"]:
            lines.append(shared("path." + pair["code"]) + " [" + ", ".join(pair["evidence"]) + "]")
        if not report["comparisons"]:
            lines.append(label("no_pairs"))
    lines.extend(["", label("next"), label(report["next_check"]["code"]), shared("host.vantage")])
    return "\n".join(lines)
