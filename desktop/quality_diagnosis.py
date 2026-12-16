"""Local descriptions of observations. Never infer application loss or assign blame."""
from collections import Counter
from datetime import datetime, timezone

from desktop.quality import ECHOES, VALID

LANGUAGES = ("en-US", "zh-CN", "ja-JP")


def describe_minute(index):
    """Preserve simultaneous readings before downsampling. Never align unrelated maxima."""
    paths = {}
    raised = {}
    for k in ECHOES:
        if k not in index:
            continue
        runs, significant, peak = [], 0, None
        raised[k] = {}
        for slot, r in sorted(index[k].items()):
            if r["status"] != "reply" or not r.get("spike"):
                continue
            value, base = r["rtt"], r.get("baseline")
            strong = base is not None and value-base >= max(50, base)
            significant += int(strong)
            raised[k][slot] = (value, strong)
            if peak is None or value > peak[1]:
                peak = [r["at"], value, base]
            runs.append([slot,r["at"]])
        if runs:
            paths[k] = [significant,peak,runs]
    sync = []
    for slot in raised["gateway"].keys() & raised["ref1"].keys() & raised["ref2"].keys():
        readings = [raised[k][slot] for k in ECHOES[:3]]
        sync.append([index["gateway"][slot]["at"], [v for v,_ in readings], all(b for _,b in readings)])
    return dict(paths=paths, together=len(sync), strong=sum(r[2] for r in sync),
                peak=max(sync,key=lambda r:(min(r[1]),-r[0]),default=None))


class Findings:
    def __init__(self, spec):
        self.spec = spec
        self.tail = {}
        self.longest = None
        self.peak = self.sync = None
        self.together = self.strong = self.significant = self.classified = 0
        self.hourly = {k:[Counter(), Counter()] for k in ("ref1","ref2")}
        self.legacy = 0

    def add(self, block, key, at):
        if at is not None:
            hour = int(datetime.fromtimestamp(at).hour == 19)
            for k, groups in self.hourly.items():
                for value,n in block["roles"][k].get("rtt",()):
                    groups[hour][value] += n
        info = block.get("diagnostic")
        if info is None:
            self.legacy += 1
            return
        self.together += info["together"]
        self.strong += info["strong"]
        peak = info["peak"]
        if peak and (not self.sync or min(peak[1]) > min(self.sync[1])):
            self.sync = peak
        for role,(strong,high,points) in info["paths"].items():
            self.significant += strong
            self.classified += len(points)
            if not self.peak or self.peak[1] < high[1]:
                self.peak = [*high, role]
            step = 1 if role=="gateway" else self.spec["cadence"]
            for slot,stamp in points:
                last = self.tail.get(role)
                if last and last[0]==key and last[1]+step==slot:
                    last[1] = slot
                    last[3] += 1
                else:
                    last = self.tail[role] = [key,slot,stamp,1]
                span = (last[3]-1)*step
                if last[3]>=3 and span>=10 and (not self.longest or span>self.longest[0]):
                    self.longest = [span,role,last[2],stamp,last[3]]

    def finish(self, quantile):
        hours = {}
        for k,(off,peak) in self.hourly.items():
            if min(sum(off.values()),sum(peak.values()))>=30:
                hours[k] = [quantile(peak,.5),quantile(off,.5)]
        return dict(significant=self.significant, mild=self.classified-self.significant,
                    sustained=self.longest, peak=self.peak, simultaneous=self.together,
                    simultaneousStrong=self.strong, syncPeak=self.sync, peakHours=hours, legacy=self.legacy)


def narrative(view,lang):
    """One translation choice per sentence, shared by the desktop and static report."""
    i = LANGUAGES.index(lang)
    def t(en,zh,ja):
        return (en,zh,ja)[i]

    def stamp(value):
        return datetime.fromtimestamp(value,timezone.utc).strftime("%Y-%m-%d %H:%M:%S UTC")

    def name(k):
        return (("gateway","reference 1","reference 2","custom target"),
                ("网关","参考 1","参考 2","指定目标"),
                ("ゲートウェイ","参照先 1","参照先 2","指定先"))[i][ECHOES.index(k)]

    if view["config"].get("rehearsal"):
        return [t("This rehearsal stayed on the PC. It cannot assess your connection.",
                  "本次演练只访问了本机，无法评价实际网络。","端末内の試験です。実際の回線は評価できません。")]
    paths = {k:v for k,v in view["roles"].items() if k in ECHOES}
    info = view["findings"]
    counts = Counter()
    for r in paths.values():
        counts.update(r["counts"])
    valid = sum(counts[k] for k in VALID)
    replied = counts["reply"]
    offline = counts["offline"]
    gaps = sum(r["missing"] for r in paths.values())
    unavailable = sum(r["unavailable"] for r in paths.values())
    streak = max(r["streak"] for r in paths.values())
    quiet = any(r["unsuitable"] for r in paths.values())
    weak = quiet or any(r["valid"]<10 or (r["coverage"] or 0)<.9 for r in paths.values())
    strong, mild = info["significant"], info["mild"]
    longest = info["sustained"]
    if offline:
        title = t("The PC temporarily had no usable route.","曾检测到本机无可用路由。","端末で利用可能な経路がない時間がありました。")
    elif weak:
        title = t("Too little comparable evidence to judge stability.","可比证据不足，暂时无法评价稳定性。","比較できる測定が不足しています。")
    elif streak>=2:
        title = t("Several consecutive echoes went unanswered.","曾出现连续未应答。","連続して応答がない区間があります。")
    elif longest:
        title = t("Delay stayed above the learned range for part of the test.","部分时段的延迟持续高于平时。","通常より遅い状態が続いた区間があります。")
    elif valid!=replied:
        title = t("Some echo attempts went unanswered.","部分探测未收到应答。","一部の測定で応答がありませんでした。")
    elif strong or mild or view["incidents"]:
        title = t("All valid echo attempts returned, with fluctuations in delay.","有效探测均收到应答，延迟有波动。","有効な測定はすべて応答しましたが、遅延に変動があります。")
    else:
        title = t("No clear instability on the sampled paths.","受测路径未见明显不稳定。","測定した経路に目立った変動はありません。")
    lines = [title+t(f" Replies {replied}/{valid}. Longest unanswered run {streak}.",
                     f" 共应答 {replied}/{valid} 次，最长连续未应答 {streak} 次。",
                     f" 応答 {replied}/{valid} 回、最大連続無応答 {streak} 回。")]
    if gaps or unavailable:
        lines.append(t(f"{gaps} missing slots and {unavailable} unavailable readings reduce coverage. Neither counts as an unanswered echo.",
                       f"漏采 {gaps} 次，另有 {unavailable} 次不可测。两者均降低覆盖率，不计入未应答。",
                       f"欠測 {gaps} 回、測定不能 {unavailable} 回。どちらも無応答には含めません。"))
    if quiet:
        lines.append(t("A consistently silent target is unsuitable for echo comparisons. Check its policy first.",
                       "有目标长期不应答，不适合作为参考。请先核对该目标是否允许回显。",
                       "継続して応答しない宛先は比較に不向きです。応答ポリシーを確認してください。"))
    if view["incidents"]:
        total,brief = view["incidents"],view["shortIntervals"]
        lines.append(t(f"{brief} of {total} flagged intervals cover only 1–3 sampled seconds. These intervals can include brief fluctuations.",
                       f"标记的 {total} 个区间中，有 {brief} 个只覆盖 1–3 秒的采样。短时波动也会被标记，不能把区间数当成故障次数。",
                       f"変動 {total} 区間のうち {brief} 区間は観測上 1〜3 秒です。短い揺れも含むため障害件数とは限りません。"))
    if info["legacy"]:
        lines.append(t("Some older minutes lack severity detail.","部分旧汇总缺少严重程度信息。","過去の一部の記録に程度の情報がありません。"))
    if info["syncPeak"]:
        at,values,_ = info["syncPeak"]
        when,seq = stamp(at),"/".join(map(str,values))
        n,pronounced = info["simultaneous"], info["simultaneousStrong"]
        lines.append(t(f"Gateway and both references rose together in {n} rounds ({pronounced} pronounced). At {when} they reached {seq} ms respectively.",
            f"网关和两个参考在 {n} 轮中同步升高，其中 {pronounced} 轮均显著升高。{when} 三路分别为 {seq} ms。",
            f"ゲートウェイと両参照先が {n} 回同時に上昇し、うち {pronounced} 回は全て大きく上昇しました。{when} に順に {seq} ms でした。"))
    elif info["peak"]:
        at,high,base,k = info["peak"]
        when = stamp(at)
        lines.append(t(f"The largest spike reached {high} ms on {name(k)} at {when}.",
            f"最大尖峰出现在 {when}，{name(k)} 达到 {high} ms。",
            f"最大の上昇は {when} の{name(k)}で {high} ms でした。"))
    if info["peak"]:
        _,high,base,k = info["peak"]
        baseline = f" {name(k)} {base} → {high} ms" if base is not None else ""
        lines.append(t(f"Above baseline, {mild} mild and {strong} pronounced samples. Peak versus baseline{baseline}.",
            f"超过各自基线的样本中，轻微波动 {mild} 次，显著波动 {strong} 次。最高点与当时基线的对照为{baseline}。",
            f"基準超過のうち軽度 {mild} 件、大幅な上昇 {strong} 件。基準と最大値の比較は{baseline}。"))
    if counts["unreachable"]:
        n = counts["unreachable"]
        lines.append(t(f"The network reported an unreachable destination {n} times. Check the route and endpoint.",
                       f"网络返回了 {n} 次不可达，请核对目标与路由。",
                       f"到達不能の通知が {n} 回ありました。宛先と経路を確認してください。"))
    if longest:
        span,k,first,last,n = longest
        lines.append(t(f"Longest elevated run on {name(k)} from {stamp(first)} to {stamp(last)} ({n} readings).",
            f"最长持续升高发生在{name(k)}，从 {stamp(first)} 至 {stamp(last)}，共 {n} 个连续读数。",
            f"最も長い上昇は{name(k)}の {stamp(first)} から {stamp(last)} までの連続 {n} 回です。"))
    if offline or valid!=replied:
        events = [(e["first"],k) for k,r in paths.items() for e in r["events"]]
        if events:
            at,k=max(events)
            lines.append(t(f"Latest flagged interval started at {stamp(at)} on {name(k)}. Check individual outcomes.",
                f"最近一次标记区间从 {stamp(at)} 开始，涉及{name(k)}。请核对该时段的逐项结果。",
                f"直近の変動は {stamp(at)} の{name(k)}です。個別の結果を確認してください。"))
    votes = view["votes"]
    if weak:
        next_step=t("Repeat with the same settings and two responsive, independent references.",
                    "用相同设置和两个能应答的独立参考复测。","同じ設定で応答する独立した参照先 2 件を使って再測定してください。")
    elif votes.get("local"):
        next_step=t("The gateway also changed. Compare this PC on cable and Wi-Fi before investigating the upstream path.",
                    "网关也有异常，优先对照本机负荷、无线和有线连接，再排查上游。",
                    "ゲートウェイも変動しました。端末負荷と有線・無線の違いを先に確認してください。")
    elif votes.get("shared"):
        next_step=t("Both references changed with a normal gateway. Ask the administrator to compare the common upstream path at that time.",
                    "曾出现网关正常而两个参考同时异常。请管理员核查同一时段网关之后的共同路径。",
                    "ゲートウェイが通常でも両参照先に変動がありました。同時刻の共通経路を管理者に確認してください。")
    elif votes.get("target"):
        next_step=t("Only the chosen destination changed in some rounds. Check that endpoint and its route.",
                    "部分轮次只有指定目标异常，优先核对该目标及其路径。","指定先だけに変動がある区間は、宛先とその経路を確認してください。")
    else:
        next_step=t("Record the symptom time and compare another window under matching conditions.",
                    "记下症状时间，选择相同条件下的另一时段作对照。","症状の時刻を記録し、同じ条件の別の時間帯と比較してください。")
    lines.insert(1,next_step)
    if not weak and votes.get("shared") and votes.get("local"):
        n = votes["shared"]
        lines.append(t(f"The gateway remained within range in {n} other rounds with both references affected. Also check the common upstream path.",
                       f"另有 {n} 轮两个参考异常但网关正常，共同上游路径也值得核查。",
                       f"一方、両参照先に変動があってもゲートウェイが通常の回が {n} 回あり、上流の確認も必要です。"))
    cpu=view["host"].get("during",{}).get("cpu")
    ram=view["host"].get("during",{}).get("available_memory")
    if cpu or ram:
        detail = (f"CPU {cpu['high']:.1f}% " if cpu else "")+(f"RAM ≥ {ram['low']/1048576:.0f} MiB" if ram else "")
        lines.append(t("Overlapping PC samples (peak CPU, minimum free memory) "+detail+". Timing alone cannot show cause.",
          "波动附近的本机读数（最高 CPU、最低可用内存）为 "+detail+"。时间重叠不能证明因果。",
          "変動時の端末負荷（最大 CPU、最小空きメモリ）は "+detail+"。同時発生だけで原因は断定できません。"))
        if (cpu and cpu["high"]>=90) or (ram and ram["low"]<512*1048576):
            lines.append(t("Check resource pressure in Task Manager.","建议在任务管理器核对本机资源压力。","タスク マネージャーで負荷を確認してください。"))
    elif view["incidents"]:
        lines.append(t("PC readings are insufficient for this overlap.","缺少足够的同期本机数据。","同時刻の端末データが不足しています。"))
    periods = info["peakHours"]
    if periods:
        detail=", ".join(f"{name(k)} {a}/{b} ms" for k,(a,b) in periods.items())
        lines.append(t("Local 19–20 vs other hours, reply medians — ","本地 19–20 时与其他时段的应答中位数分别为","現地 19〜20 時とそれ以外の中央値は ")+detail)
    else:
        lines.append(t("Collect more data in both 19–20 and other hours before comparing.",
                       "19–20 时与其他时段的对照样本不足，需继续积累。","19〜20 時と他の時間帯の比較には測定が不足しています。"))
    lines.append(t("Flagged samples do not measure downtime, call or game loss, or establish ISP fault.",
                   "波动样本的覆盖时间不能当作断网时长，也不能据此认定会议、游戏丢包或运营商责任。",
                   "変動の観測時間から切断時間、通話・ゲームの損失や事業者の責任は判断できません。"))
    lines.append(t(
        "Screening rules for echoes only. After 10 replies the moving median uses up to 120 non-spike replies. The margin is the largest of 8 ms, half the median and six median absolute deviations. A pronounced spike also exceeds the baseline by at least 50 ms and at least its value. Sustained requires 3 or more successive elevated readings spanning at least 10 s. These heuristics may miss gradual drift.",
        "回显筛查规则采用最近最多 120 个非尖峰应答的中位数，至少需要 10 个样本。超出基线的幅度大于 8 毫秒、基线一半和 6 倍绝对中位差三者最大值才标记。增幅同时达到 50 毫秒和基线值才算显著。持续升高须至少连续 3 次且首尾跨度至少 10 秒。缓慢变化可能漏判。",
        "応答 10 件から直近最大 120 件の通常値の中央値を使い、8 ms、中央値の半分、中央絶対偏差の 6 倍の最大値を超える上昇を記録します。上昇幅が 50 ms 以上かつ基準値以上なら大幅、連続 3 回以上かつ最初から最後まで 10 秒以上なら持続とします。緩やかな変化は見逃すことがあります。"))
    return lines
