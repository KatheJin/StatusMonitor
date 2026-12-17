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
    title=t("Network quality evidence","网络质量证据","ネットワーク品質の記録")
    note=t("Investigation leads only. ICMP silence does not establish Zoom or game loss, an ISP fault or website downtime.",
           "仅供排查。ICMP 未应答不能证明 Zoom 或游戏丢包、运营商责任或网站停机。",
           "調査の手掛かりです。ICMP 無応答だけで Zoom やゲームの損失、通信会社の責任、サイト停止は断定できません。")
    detail=t("Times in UTC. RTT and jitter in ms. Ratios range from 0 to 1. Gaps and unknown bounds are not recoveries.",
             "时间为 UTC，延迟和波动单位为毫秒，比率范围 0 至 1。空白和缺测不表示恢复。",
             "時刻は UTC、RTT と変動は ms、比率は 0～1 です。欠測や空欄を回復と見なしません。")
    detail += " " + t("Unscheduled or unavailable samples are excluded from ICMP no-reply ratios. A missing slot is a gap in evidence.",
                      "未采样和不可测不计入 ICMP 未应答率。缺测仅表示证据缺口。",
                      "欠測・測定不能は ICMP 無応答率から除外します。欠測は記録の空白です。")
    title += " · LOOPBACK" if view["config"].get("rehearsal") else ""
    html = ['<!doctype html><meta charset="utf-8"><title>'+title+'</title>',
            '<style>body{font:15px system-ui;margin:3%;color:#17304a}table{border-collapse:collapse;margin:18px 0;font-size:12px;max-width:100%}body{max-width:1100px;margin:auto;padding:20px;line-height:1.5}td,th{overflow-wrap:anywhere}'
            'td,th{padding:5px;border:1px solid #ccd5df}th{background:#eef5fb}svg{max-width:860px;display:block}</style>',
            f'<h1>{title}</h1><p>{note}</p><p>{detail}</p>',
            '<p>CPU % · available memory B · disk ms · RX/TX B/s · links up · latest 100 events/gaps per role</p>']
    html[4:4] = ["<p>"+escape(line)+"</p>" for line in lines]
    html.append("<p>"+t("Teal shows replies, amber shows spikes, red ticks show unanswered echoes. Gray marks gaps.",
        "青色为应答，橙色为尖峰，红色刻度为未应答，灰色为缺测。",
        "青緑は応答、橙は急上昇、赤い目盛は無応答、灰色は欠測です。")+"</p>")
    if any(p["source"] == "minute" for p in view["series"]):
        html.append("<p>"+t("Peak RTTs in a bin can occur in different rounds. Bar width does not measure incident duration.",
                            "汇总格内的最高应答延迟可能来自不同轮次，色块宽度不代表异常时长。",
                            "区間内の最大応答遅延は別の回でも生じます。色の幅は異常の長さを示しません。")+"</p>")
    width = 790/(view["end"]-view["start"])
    for role in ECHOES:
        if role not in view["roles"]:
            continue
        peak=view["roles"][role]["maximum"]
        html.append(f'<b>{role} · max {peak if peak is not None else "—"} ms</b><svg viewBox="0 0 800 88">')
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
                    html.append("<tr><th>"+escape(title)+"</th><td>"+escape(str(value) if value is not None else "—")+"</td></tr>")
                html.append("</table>")
            continue
        html.append('<div style="overflow-x:auto"><table><tr>'+"".join("<th>"+escape(str(x))+"</th>" for x in columns)+"</tr>")
        for row in rows:
            html.append("<tr>"+"".join("<td>"+escape(str(x) if x is not None else "—")+"</td>" for x in row)+"</tr>")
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
