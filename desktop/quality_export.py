"""Static evidence, no active content, local new files only. Never export the operator's label or route."""
import csv
from contextlib import closing
from datetime import datetime, timezone
from html import escape
from io import StringIO

from desktop.quality import ECHOES, targets
from desktop.quality_diagnosis import narrative
from desktop.monitor import connect
from desktop.quality_store import history, include, unpack

COLUMNS = ("expected","valid","missing","unavailable","coverage","median","p95","maximum","jitter","spikes",
           "normalMean","spikeMean","streak","noReply","unsuitable","https","resolved")
DIRECTIONS = {
    "local": ("Gateway and both references affected","网关及两个参考均异常","ゲートウェイと両参照先に変動"),
    "shared": ("Check the shared path beyond the gateway","检查网关之后的共同路径","ゲートウェイ以降の共通経路を確認"),
    "target": ("Check the selected target or its path","检查指定目标或路径","指定先とその経路を確認"),
    "clear": ("No anomaly on sampled paths","受测路径未见明显异常","観測経路に明らかな異常なし"),
    "mixed": ("Mixed observations, compare destinations","目标间表现不一，请对照各路径","宛先ごとに結果が異なるため比較が必要"),
    "uncertain": ("Insufficient comparable evidence","可比证据不足","比較可能なデータが不足"),
}


def stamp(t):
    return datetime.fromtimestamp(t,timezone.utc).isoformat(timespec="milliseconds") if t is not None else ""


def tables(view):
    spec=view["config"]
    names=targets(spec)
    if spec.get("rehearsal"):
        names.update({k:"loopback" for k in ECHOES})
    yield ("UTC start","UTC end","local days","hours from","until","sessions","fluctuation intervals","sampled span s (not downtime)","excluded edges"), [
        (stamp(view["start"]),stamp(view["end"]),view["day"],view["begin"],view["finish"],len(view["sessions"]),
         view["incidents"],view["duration"],view["excluded"])]
    yield ("session","start UTC","end UTC","state"), [(i+1,stamp(s["fromTime"]),stamp(s["toTime"]),s["state"])
                                                      for i,s in enumerate(view["sessions"])]
    yield ("outside monitored sessions UTC","until UTC"),[(stamp(a),stamp(b)) for a,b in view["inactive"]]
    yield ("role","target","step s",*COLUMNS),[
        (k,names[k],1 if k=="gateway" else 60 if k=="web" else spec["hostStep"] if k=="host" else spec["cadence"],
         *(v[f] for f in COLUMNS)) for k,v in view["roles"].items()]
    yield ("role","outcome","samples"),[(k,status,n) for k,r in view["roles"].items() for status,n in r["counts"].items()]
    yield ("role","kind","last clear UTC","first UTC","last UTC","next clear UTC","span s"),[
        (k,f,stamp(e["previous"]),stamp(e["first"]),stamp(e["last"]),stamp(e["recovery"]),round(e["last"]-e["first"],3))
        for k,r in view["roles"].items() for f in ("events","gaps") for e in r[f]]
    yield ("host","metric","n","mean","min","max"),[(g,k,r["n"],r["avg"],r["low"],r["high"])
        for g,v in view["host"].items() for k,r in v.items()]
    columns = ("reply","timeout","unreachable","valid","missing","unavailable","expected","spikes")
    yield ("bucket UTC","until UTC","resolution","role","max reply ms",*columns), [
        (stamp(p["at"]),stamp(p["until"]),p["source"],k,p["peak"].get(k),*(v[c] for c in columns))
        for p in view["series"] for k,v in p["lanes"].items()]
    loss = view["findings"]["loss"]
    yield ("unanswered","first UTC","last UTC","rounds","scheduled span s","nominal coverage s","gateway replies","outcomes"), [
        (role,stamp(run["first"]),stamp(run["last"]),run["count"],run["span"],run["coverage"],
         run["gateway"].get("reply",0),", ".join(f"{k} {v}" for k,v in run["outcomes"].items()))
        for role, runs in loss["runs"].items() for run in runs]


# Machine-facing CSV keeps its stable field names. The browser report uses plain labels.
REPORT_LABELS = {
    "gateway": ("Router", "路由器", "ルーター"),
    "ref1": ("Reference 1", "网络检测点 1", "外部の測定先 1"),
    "ref2": ("Reference 2", "网络检测点 2", "外部の測定先 2"),
    "both": ("Both references", "两个检测点", "両方の測定先"),
    "host": ("This computer", "本机", "この端末"),
    "role": ("Where", "位置", "場所"), "target": ("Destination", "检测目标", "測定先"),
    "step s": ("Interval (s)", "检测间隔（秒）", "間隔（秒）"),
    "expected": ("Scheduled", "计划次数", "予定回数"), "valid": ("Valid", "有效", "有効"),
    "missing": ("Missing", "未记录", "欠測"), "unavailable": ("Unavailable", "不可测", "測定不能"),
    "coverage": ("Coverage", "覆盖率", "カバー率"), "median": ("Median", "中位数", "中央値"),
    "p95": ("95th percentile", "95% 的回复不超过", "95 パーセンタイル"),
    "maximum": ("Slowest reply", "最长回复时间", "最大応答時間"),
    "jitter": ("Variation", "延迟波动", "応答時間の変動"),
    "spikes": ("Spikes", "突然变慢", "急上昇"),
    "normalMean": ("Usual average", "正常平均值", "通常時の平均"),
    "spikeMean": ("Spike average", "变慢时平均值", "急上昇時の平均"),
    "streak": ("Longest missed run", "最长连续未回复次数", "最長連続無応答回数"),
    "noReply": ("No-reply ratio", "未回复比例", "無応答率"),
    "unsuitable": ("Unreliable reference", "不适合作为参考", "参照に不適切"),
    "reply": ("Reply", "有回复", "応答あり"), "timeout": ("Timeout", "超时", "タイムアウト"),
    "unreachable": ("Unreachable", "无法到达", "到達不能"),
    "outcome": ("Result", "结果", "結果"), "samples": ("Samples", "样本数", "測定数"),
    "kind": ("Type", "类型", "種類"), "events": ("Events", "异常", "異常"),
    "gaps": ("Gaps", "记录空白", "欠測"), "state": ("State", "状态", "状態"),
    "session": ("Session", "监测记录", "測定記録"), "sessions": ("Sessions", "监测次数", "測定回数"),
    "complete": ("Complete", "已完成", "完了"), "stopped": ("Stopped", "已停止", "停止"),
    "interrupted": ("Interrupted", "已中断", "中断"), "resolution": ("Source", "来源", "情報源"),
    "raw": ("Individual readings", "逐次记录", "個別記録"), "minute": ("Minute totals", "分钟汇总", "分単位の集計"),
    "first UTC": ("First UTC", "首次 UTC", "最初 UTC"), "last UTC": ("Last UTC", "末次 UTC", "最後 UTC"),
    "rounds": ("Rounds", "次数", "回数"), "gateway replies": ("Router replies", "路由器回复次数", "ルーターの応答回数"),
    "scheduled span s": ("Scheduled span (s)", "首末间隔（秒）", "最初と最後の間隔（秒）"),
    "nominal coverage s": ("Nominal coverage (s)", "估算覆盖（秒）", "推定観測範囲（秒）"),
    "unanswered": ("No reply", "未回复", "無応答"), "outcomes": ("Outcomes", "结果明细", "結果の内訳"),
}


def render(view, language, csv_only):
    idx = ("en-US","zh-CN","ja-JP").index(language)
    def t(*items):
        return items[idx]
    directions = [(t(*DIRECTIONS[k]),v) for k,v in view["votes"].items()]
    sections = [((t("Investigation","排查方向","調査対象"),t("Rounds","轮次","回数")),directions), *tables(view)]
    lines = narrative(view, language, utc=True)
    if csv_only:
        buf=StringIO(newline="")
        writer=csv.writer(buf)
        writer.writerows([[line] for line in lines])
        for columns, rows in sections:
            writer.writerow(columns)
            writer.writerows(rows)
            writer.writerow([])
        return buf.getvalue().encode("utf-8-sig")
    def label(value):
        name = str(value) if value is not None else "—"
        return escape(REPORT_LABELS[name][idx] if name in REPORT_LABELS else name)
    title=t("Network quality report","网络质量报告","ネットワーク品質レポート")
    note=t("Missed replies alone cannot prove a problem with calls, games, your provider or a website.",
           "检测未收到回复，不能单凭这一点判定通话、游戏、运营商或网站出了问题。",
           "測定への応答がないだけでは、通話、ゲーム、通信会社、サイトの問題とは断定できません。")
    detail=t("Times in UTC. Delay and variation in ms. Ratios range from 0 to 1. A gap does not show recovery.",
             "时间为 UTC，延迟和波动单位为毫秒，比率范围 0 至 1。空白和缺测不表示恢复。",
             "時刻は UTC、応答時間と変動は ms、比率は 0～1 です。欠測や空欄を回復と見なしません。")
    detail += " " + t("Missing and unavailable readings are excluded from no-reply rates.",
                      "未记录和不可测的时段不计入未回复比例。",
                      "欠測と測定不能は無応答率から除外します。")
    title += t(" · Offline demo"," · 离线演示"," · オフラインデモ") if view["config"].get("rehearsal") else ""
    html = ['<!doctype html><meta charset="utf-8"><title>'+title+'</title>',
            '<style>body{font:15px system-ui;margin:3%;color:#17304a}table{border-collapse:collapse;margin:18px 0;font-size:12px;max-width:100%}body{max-width:1100px;margin:auto;padding:20px;line-height:1.5}td,th{overflow-wrap:anywhere}'
            'td,th{padding:5px;border:1px solid #ccd5df}th{background:#eef5fb}svg{max-width:860px;display:block}</style>',
            f'<h1>{title}</h1><p>{note}</p><p>{detail}</p>',
            '<p>'+t("CPU % · available memory B · disk ms · receive/send B/s · active links · latest 100 events/gaps per role",
                    "处理器 % · 可用内存 B · 磁盘耗时 ms · 收发 B/s · 活动连接 · 各检测点最近 100 项异常或空白",
                    "CPU % · 空きメモリ B · ディスク ms · 受送信 B/s · 使用中の接続 · 測定先別の直近 100 件の異常・欠測")+'</p>']
    html[4:4] = ["<p>"+escape(line)+"</p>" for line in lines]
    html.append("<p>"+t("Teal shows replies, amber shows spikes, red ticks show unanswered echoes. Gray marks gaps.",
        "青色为应答，橙色为尖峰，红色刻度为未应答，灰色为缺测。",
        "青緑は応答、橙は急上昇、赤い目盛は無応答、灰色は欠測です。")+"</p>")
    if any(p["source"] == "minute" for p in view["series"]):
        html.append("<p>"+t("Peak delays in a group can occur in different rounds. Bar width does not measure incident duration.",
                            "汇总格内的最高应答延迟可能来自不同轮次，色块宽度不代表异常时长。",
                            "区間内の最大応答遅延は別の回でも生じます。色の幅は異常の長さを示しません。")+"</p>")
    width = 790/(view["end"]-view["start"])
    for role in ECHOES:
        if role not in view["roles"]:
            continue
        peak=view["roles"][role]["maximum"]
        html.append(f'<b>{label(role)} · {label("maximum")} {peak if peak is not None else "—"} ms</b>'
                    '<svg viewBox="0 0 800 88">')
        for point in view["series"]:
            v = point["peak"].get(role)
            lane = point["lanes"][role]
            x = (point["at"]-view["start"])*width
            w = max(.6,(point["until"]-point["at"])*width*.95)
            if v is not None:
                h=62*v/max(1,peak)
                color = "#b87500" if lane["spikes"] else "#137d88"
                html.append(f'<rect x="{x:.2f}" y="{66-h:.1f}" width="{w:.2f}" height="{h+2:.1f}" fill="{color}"/>')
            if lane["missing"] or lane["unavailable"]:
                html.append(f'<rect x="{x:.2f}" y="70" width="{w:.2f}" height="5" fill="#8491a2"/>')
            if lane["valid"] > lane["reply"]:
                html.append(f'<rect x="{x:.2f}" y="77" width="{w:.2f}" height="9" fill="#c34622"/>')
        html.append("</svg><small>"+stamp(view["start"])+" — "+stamp(view["end"])+" · ≤ "+str(view["step"])+" s</small>")
    for columns, rows in sections:
        if len(columns)>8 and columns[0]=="role":
            for row in rows:
                html.append("<table><tr><th colspan='2'>"+escape(str(row[1]))+"</th></tr>")
                for title,value in zip(columns,row):
                    html.append("<tr><th>"+label(title)+"</th><td>"+label(value)+"</td></tr>")
                html.append("</table>")
            continue
        html.append('<div style="overflow-x:auto"><table><tr>'+"".join("<th>"+label(x)+"</th>" for x in columns)+"</tr>")
        for row in rows:
            html.append("<tr>"+"".join("<td>"+label(x)+"</td>" for x in row)+"</tr>")
        html.append("</table></div>")
    return "".join(html).encode()


def validate(query):
    if not isinstance(query,dict) or set(query)!={"key","start","end","day","begin","finish","single"}:
        raise ValueError("window")


def export(mon, query, language, csv_only):
    validate(query)
    return render(history(mon,**query),language,csv_only)


def samples(mon, query):
    """Bounded raw CSV. Whitelist measurement fields and omit all adapter and session identifiers."""
    validate(query)
    if query["end"]-query["start"]>3600:
        raise ValueError("raw_window")
    view=history(mon,**query)
    buf=StringIO(newline="")
    writer=csv.writer(buf)
    writer.writerow(("session","target","role","scheduled UTC","start UTC","end UTC","result","scheduler lag ms",
                     "RTT ms","baseline ms","threshold ms","spike","DNS","DNS ms","HTTP","HTTPS success",
                     "CPU %","memory B","read ms","write ms","RX B/s","TX B/s","links up"))
    names=targets(view["config"])
    n=0
    with closing(connect(mon.path)) as db:
        for i,session in enumerate(view["sessions"]):
            key=session["id"]
            start,end=session["fromTime"],session["toTime"]
            blocks=db.execute("SELECT at,slot,data FROM q_raw WHERE id=? AND at>? AND at<? ORDER BY slot",
                              (key,start-60,end)).fetchall()
            for at,slot,data in blocks:
                if not include(max(start,at),view["day"],view["begin"],view["finish"]):
                    continue
                for r in sorted(unpack(data),key=lambda row:row["at"]):
                    scheduled=at+(r["slot"]-slot)
                    if not start<=scheduled<end:
                        continue
                    role=r["role"]
                    target="loopback" if view["config"].get("rehearsal") and role in ECHOES else names[role]
                    writer.writerow((i+1,target,role,stamp(scheduled),stamp(r["at"]),stamp(r["ended"]),r["status"],r.get("lag_ms"),
                        *(r.get(k) for k in ("rtt","baseline","threshold","spike","dns","dns_ms","http","ok")),
                        *(r.get("values",{}).get(k) for k in ("cpu","available_memory","read_latency","write_latency","rx","tx")),
                        sum(x["up"] for x in r["interfaces"]) if r.get("interfaces") else None))
                    n+=1
    if not n:
        raise ValueError("no_raw_samples")
    return buf.getvalue().encode("utf-8-sig")
