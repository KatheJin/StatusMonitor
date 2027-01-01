import { useEffect, useRef, useState } from "react";
import { textFor } from "./evidenceText";
import { ShareSelection } from "./HistorySharing";
import { EvidenceReview } from "./EvidenceReview";
import { ReviewTimeline, type TimelineData } from "./ReviewTimeline";
import { Activity, Play, Square, History, Timer, FlaskConical, ArrowRight, X } from "lucide-react";
import { languages, type Lang } from "./i18n";
import { native, request } from "./desktopData";

const words: Record<string, string[]> = {
  quick:["检测网络 1 分钟","1分間チェック","Check network for 1 minute"],
  about:["检测哪些内容？","何を調べますか？","What gets checked?"],
  how:["每秒检查一次路由器，每两秒检查一次 1.1.1.1 和 8.8.8.8，每五秒记录电脑负载。","ルーターは1秒、1.1.1.1 と 8.8.8.8 は2秒、端末の負荷は5秒ごとに確認します。","Router every second, 1.1.1.1 and 8.8.8.8 every 2 seconds, PC load every 5 seconds."],
  customize:["自定义监测","監視をカスタマイズ","Customize monitoring"],
  demoLane:["演示","デモ","Demo"],
  quickScope:["检测电脑到路由器和互联网的连接。每分钟最多发送 120 次请求，结果保存在这台电脑上。","ルーターとインターネットへの接続を調べます。毎分最大 120 回。結果はこの端末に保存します。","Checks the router and internet with up to 120 requests per minute. Results stay on this PC."],
  launch:["开始持续监测","継続監視を開始","Start continuous monitoring"],
  cancel:["取消","キャンセル","Cancel"],
  welcome:["选择适合你的检测方式","状況に合わせてチェック","Choose a check"],
  empty:["还没有监测记录","監視履歴はまだありません","No monitoring history yet"],
  guide:["现在就卡？先测 1 分钟。偶尔卡顿？开启持续监测，等下次卡顿后再回来看。","今遅いときは 1 分間チェック。ときどき遅くなるときは継続監視を開始し、あとで記録を確認できます。","Slow right now? Try a one-minute check. For occasional problems, keep monitoring and review the history later."],
  practice:["试用演示只在电脑里运行，不检查上网情况。","デモは端末内だけで動作し、実際の通信を測りません。","The demo runs on this PC without testing your internet connection."],
  now:["本次监测 · 最近 5 分钟","今回の監視・直近5分間","Current session · last 5 min"],
  stopped:["已停止","停止済み","Stopped"],
  pending:["筛选条件尚未生效。请先点击「分析」，再导出。","条件は未適用です。分析してから出力してください。","Filters have changed. Apply them before exporting."],
  previous:["上次监测","前回の監視","Last session"],
  firstStep:["路由器","ルーター","Router"],
  secondStep:["互联网","インターネット","Internet"],
  thirdStep:["电脑负载","パソコンの負荷","PC activity"],
  evidence:["查看检测详情","測定の詳細を見る","See check details"],
  viewed: ["当前回看时段（本机时间）", "表示中の時間帯（端末時刻）", "Review interval (local time)"],
  full: ["完整会话", "セッション全体", "Full session"],
  hour: ["最近 1 小时", "直近1時間", "Last hour"],
  dayNow: ["今天", "今日", "Today"],
  week: ["最近 7 天", "過去7日間", "Last 7 days"],
  filters: ["自选时间、网络和高峰时段", "期間・回線・混雑時間を指定", "Custom dates, network and peak hours"],
  tech: ["技术详情和异常区间", "技術情報と変動区間", "Technical details and intervals"],
  rangeLimit: ["完整会话仅包含仍保留的最近 30 天。","保存されている直近30日分が対象です。","Full session shows up to 30 retained days."],
  overviewHelp:["检测 1 分钟会自动结束。持续监测可以最小化，点停止或退出程序就结束。","1分間チェックは自動で終了。継続監視は最小化しても続き、停止または終了で終わります。","The one-minute check stops automatically. Continuous monitoring runs until you stop it or close the app."],
  recentRate:["已完成的检测占比","測定できた割合","Checks recorded"],
  earlier: ["上次会话已中断，仅显示已保存数据。","前回は中断されました。保存済みの測定のみ表示します。","Interrupted session. Only saved observations are available."],
  refresh: ["最近 15 分钟", "直近15分", "Latest 15 min"],
  peak: ["最近一周 · 19–20 时", "過去7日 · 19～20時", "7 days · 19–20"],
  other: [
    "最近一周 · 其余时段",
    "過去7日 · その他の時間",
    "7 days · other hours",
  ],
  instructions: [
    "请填写不同运营方的两个公网 IPv4 地址。网络标签不要写姓名或账户。",
    "異なる運営者の公開 IPv4 アドレスを指定してください。ラベルには氏名やアカウントを入力しないでください。",
    "Choose public IPv4 addresses from different operators. Keep names and accounts out of labels.",
  ],
  scope: ["超出范围", "範囲外", "Out of scope"],
  raw: [
    "逐样本 CSV（最多 1 小时）",
    "測定ごとの CSV（最長1時間）",
    "Samples CSV (up to 1 h)",
  ],
  name: ["网络质量", "ネットワーク品質", "Network quality"],
  checkingStatus: ["正在确认监测状态…", "監視状態を確認中…", "Checking monitoring status…"],
  stopRequested: ["已请求停止，等待确认", "停止要求済み・確認待ち", "Stop requested, awaiting confirmation"],
  stopFailed: [
    "停止请求失败。请再次点击「停止监测」。",
    "停止要求に失敗しました。「監視を停止」をもう一度押してください。",
    "Stop request failed. Select Stop monitoring to try again.",
  ],
  retryStatus: ["重新读取监测状态", "監視状態を再取得", "Retry monitoring status"],
  readingsUnavailable: [
    "暂时无法显示当前读数。",
    "現在の測定値を表示できません。",
    "Current readings are unavailable.",
  ],
  liveUnavailable: [
    "暂时无法读取监测状态，正在重试。",
    "監視状態を取得できません。再試行しています。",
    "Monitoring status is unavailable. Retrying.",
  ],
  ready: ["未在监测", "監視停止中", "Monitoring off"],
  active: ["正在监测", "監視中", "Monitoring active"],
  clear:["刚才的检测都收到了回复。","直近のチェックはすべて応答しました。","All checks received replies in the latest round."],
  issue: ["近期读数有变化", "直近の測定値に変動", "Recent readings changed"],
  uncertain:["还没有足够的记录，暂时无法判断。","記録が足りないため、まだ判断できません。","Not enough readings yet."],
  mixed: ["各路径表现不一", "経路ごとに差あり", "Mixed results across paths"],
  local:["到路由器和互联网的连接都有波动。","ルーターとインターネットの両方で変動があります。","Both router and internet readings fluctuated."],
  shared:["路由器有回复，但连接互联网时出现了波动。","ルーターは応答しましたが、外部との接続に変動があります。","The router replied, but internet readings fluctuated."],
  target:["有一个检测地址的连接不稳定。","一つの宛先で変動があります。","One destination showed changes."],
  today:["今天有波动的时段数和检测时长","本日の変動区間と測定時間","Periods of change and sampled time today"],
  latest: ["最近波动", "直近の変動", "Last fluctuation"],
  elapsed: ["运行时间", "経過時間", "Elapsed"],
  gateway:["路由器","ルーター","Router"],
  ref1:["网络检测点 1","接続先 1","Internet 1"],
  ref2:["网络检测点 2","接続先 2","Internet 2"],
  custom: ["指定目标", "指定先", "Custom target"],
  web: ["网站", "サイト", "Website"],
  host: ["本机", "端末", "This PC"],
  label: [
    "网络标签（可选）",
    "回線ラベル（任意）",
    "Connection label (optional)",
  ],
  config:["自定义监测","監視をカスタマイズ","Customize monitoring"],
  start:["按这些设置开始监测","この設定で監視を開始","Start with these settings"],
  stop: ["停止监测", "監視を停止", "Stop monitoring"],
  history: ["查看完整报告与历史", "詳細レポートと履歴", "Full report and history"],
  rehearsal:["试用演示（不联网）","デモを見る（通信なし）","Try an offline demo"],
  fixture:["这是演示记录，不能用来判断上网是否正常。","デモの記録では実際の接続状態は判断できません。","Demo only. Your internet connection was not tested."],
  options: ["高级设置", "詳細設定", "Advanced settings"],
  duration: ["时长", "期間", "Duration"],
  manual: ["直到手动停止", "停止するまで", "Until stopped"],
  rate: ["公网采样间隔", "外部測定間隔", "Public interval"],
  consent: [
    "点击开始后即按以上设置发送请求。最小化可继续，退出即停止。",
    "開始すると上記の設定で送信します。最小化しても継続し、終了すると停止します。",
    "Start sends requests with these settings. Minimize to continue. Exiting stops monitoring.",
  ],
  rolling: [
    "每滚动小时最多请求数（包括网关）",
    "直近1時間の最大送信数（ゲートウェイ含む）",
    "Maximum requests in any hour including gateway",
  ],
  optional: ["可选", "任意", "Optional"],
  error: [
    "无法完成操作。请检查目标、直连网络和本地存储。",
    "操作できません。宛先、直接接続、保存先を確認してください。",
    "Could not complete this action. Check targets, direct connectivity and local storage.",
  ],
  reconfirm: [
    "路径或电源状态变化，网络探测已暂停。请停止后重新确认。",
    "経路または電源状態の変更により通信を停止しました。監視を停止して再確認してください。",
    "Path or power changed. Probes paused. Stop and review targets again.",
  ],
  offline: [
    "已断网，仍在记录本机",
    "オフライン · 端末の記録を継続",
    "Offline · still recording this PC",
  ],
  permission: ["权限受限", "権限不足", "Permission denied"],
  timeout: ["超时", "タイムアウト", "Timeout"],
  unreachable: ["不可达", "到達不能", "Unreachable"],
  unknown: ["未知", "不明", "Unknown"],
  limit: ["已达上限", "上限到達", "Limit reached"],
  reply: ["已应答", "応答あり", "Reply"],
  dns: ["DNS", "DNS", "DNS"],
  https: ["HTTPS", "HTTPS", "HTTPS"],
  from: ["开始", "開始", "From"],
  to: ["结束", "終了", "Until"],
  day: ["日期类型", "曜日", "Days"],
  hours: ["本地小时", "現地時間帯", "Local hours"],
  all: ["每天", "全日", "All days"],
  weekday: ["工作日", "平日", "Weekdays"],
  weekend: ["周末", "週末", "Weekends"],
  apply: ["分析", "分析", "Analyze"],
  loading: ["分析中…", "集計中…", "Analyzing…"],
  compare: [
    "添加对照时段或网络",
    "比較期間・回線を追加",
    "Compare another period or connection",
  ],
  window: ["对照范围", "比較範囲", "Comparison window"],
  same: [
    "合并相同标签、路径、目标及频率的会话",
    "同じラベル・経路・宛先・頻度の記録を統合",
    "Combine sessions with matching label, route, targets and rates",
  ],
  sessions: ["监测时段", "セッション", "Sessions"],
  incident: ["波动区间", "変動区間", "Fluctuation intervals"],
  median: ["中位数", "中央値", "Median"],
  max: ["最大", "最大", "Max"],
  jitter: ["波动", "変動", "Jitter"],
  valid: ["有效 / 计划", "有効 / 予定", "Valid / due"],
  coverage: ["覆盖率", "カバー率", "Coverage"],
  streak: ["连续未应答", "連続無応答", "Longest silence"],
  spikes: ["尖峰", "急上昇", "Spikes"],
  missed: ["未应答", "無応答", "No reply"],
  gaps: ["未采样", "欠測", "Missing"],
  unavailable: ["不可测", "測定不能", "Unavailable"],
  gapNote: [
    "未采样或不可测会降低覆盖率，不计入 ICMP 未应答率。空白不代表网络正常。",
    "欠測・測定不能はカバー率を下げますが、ICMP 無応答率には含めません。空白は正常を意味しません。",
    "Missing or unavailable samples reduce coverage. They are excluded from the ICMP no-reply rate. Gaps do not prove a healthy connection.",
  ],
  weekend11: ["最近一周 · 周末 11–12 时", "過去7日 · 週末11～12時", "7 days · weekends 11–12"],
  noData: ["此范围没有可用的测量。请检查日期、时段和网络标签。", "測定記録がありません。日時と回線ラベルを確認してください。", "No measurements in this selection. Check dates, hours and connection label."],
  events: ["异常与缺测区间", "異常・欠測区間", "Events and gaps"],
  unreliable: [
    "长期无应答，不适合作参考",
    "応答がなく参照に不適切",
    "Sustained silence. Unsuitable ICMP reference.",
  ],
  pressure: [
    "本机对照（平均值）",
    "端末の比較（平均）",
    "Host comparison (means)",
  ],
  normal: ["正常时段", "平常時", "Baseline periods"],
  during: ["异常重叠", "異常と重複", "Overlapping incidents"],
  lead: [
    "建议排查方向 · 同步轮次",
    "調査の手掛かり · 同時測定数",
    "Where to investigate · aligned rounds",
  ],
  limits:["有些设备不会回复检测请求，单凭这一点无法确定是否断网。","測定に応答しない機器もあります。返信がないだけで切断とは断定できません。","Some devices ignore checks. A missed reply alone does not prove an outage."],
  note: [
    "导出包含公开目标和测量时间。仅保存到新的本地文件。",
    "公開宛先と測定時刻を含みます。新しいローカルファイルに保存します。",
    "Exports include public targets and timestamps. Choose a new local file.",
  ],
  report: ["图表报告", "グラフ付きレポート", "Report with charts"],
  saved: ["已保存", "保存済み", "Saved"],
  edge: [
    "缺少原始数据，边界分钟未纳入统计",
    "生データがない境界の分を除外",
    "Partial minutes excluded because raw data expired",
  ],
  outside: ["监测时段外", "監視時間外", "Outside sessions"],
  latest100: [
    "每项最多列出最近 100 段。空白表示未知，持续时间为采样估算。",
    "各項目は直近100件まで。空欄は不明、長さは推定です。",
    "Last 100 per category. Blank bounds are unknown. Duration is estimated from sampling.",
  ],
};
const translator = (lang: Lang) => (k: string) =>
  words[k]?.[languages.indexOf(lang)] ?? k;
type Sample = [number, string, number | null, number | null, boolean];
type Live = {
  running: boolean;
  key?: string;
  end?: number;
  state?: string;
  addresses?: Record<string, string>;
  recentCoverage?: number | null;
  start: number;
  scope: string;
  label: string;
  rehearsal?: boolean;
  problem?: string;
  incidents: number;
  duration: number;
  latest?: number;
  samples?: Record<string, Sample | null>;
};
const date = (n: number | undefined | null, lang: Lang) =>
  n ? new Date(n * 1000).toLocaleString(lang) : "—";
const timeText = (n: number) =>
  [Math.floor(n / 3600), Math.floor(n / 60) % 60, n % 60]
    .map((x) => String(x).padStart(2, "0"))
    .join(":");
export function hourlyCost(
  cadence: number,
  custom: string,
  site: string,
  https: boolean,
) {
  return (
    3600 + ((custom ? 3 : 2) * 3600) / cadence + (site ? (https ? 120 : 60) : 0)
  );
}
export function useForeground() {
  const [visible,set]=useState(()=>!document.hidden);
  useEffect(()=>{
    const refresh=()=>set(!document.hidden);
    document.addEventListener("visibilitychange",refresh);
    refresh();
    return ()=>document.removeEventListener("visibilitychange",refresh);
  },[]);
  return visible;
}

type MonitorCommand = "monitorStart" | "monitorStop";

export function QualityHome({
  lang,
  history, setup=false, external=false, control,
}: {
  lang: Lang;
  history: (window?:[number,number]) => void;
  setup?:boolean;
  external?:boolean;
  control?:React.ReactNode;
}) {
  const l = translator(lang);
  const reading = useRef<AbortController>(null);
  const [live, setLive] = useState<Live>(),
    [pending, setPending] = useState<MonitorCommand>(),
    [readFailed, setReadFailed] = useState(false),
    [rev, bump] = useState(0),
    [busy, wait] = useState(false),
    [error, fail] = useState<"error" | "stopFailed">();
  // The home page may have remounted since Start. An unreadable session can still be stopped.
  const canStart = live?.running === false && !busy && !external && !pending && !readFailed;
  const showStop = external || live?.running || readFailed || pending !== undefined;
  const stopping = pending === "monitorStop";
  const [editing, edit] = useState(setup),
    [first, a] = useState("1.1.1.1"),
    [second, b] = useState("8.8.8.8"),
    [custom, c] = useState(""),
    [label, tag] = useState("");
  const [site, web] = useState(""),
    [https, head] = useState(false),
    [cadence, rate] = useState(2),
    [hostStep, host] = useState(10),
    [seconds, duration] = useState(0);
  const visible=useForeground();
  const budget = hourlyCost(cadence, custom, site, https);
  useEffect(() => {
    if(!visible) return;
    const ctrl = new AbortController();
    reading.current = ctrl;
    let timer: number;
    async function read() {
      const started = performance.now();
      try {
        const r = await request<Live>("live", ctrl.signal);
        if (ctrl.signal.aborted) return;
        if (typeof r?.running !== "boolean") throw Error("Missing monitoring state");
        setLive(r);
        setPending(undefined);
        if (!r.running) fail(previous => previous === "stopFailed" ? undefined : previous);
        setReadFailed(false);
        if(r.running) edit(false);
        if (r.running) {
          if (r.rehearsal)
            requestAnimationFrame(() =>
              requestAnimationFrame(() => {
                if (!ctrl.signal.aborted) {
                  const resources = performance.getEntriesByType(
                    "resource",
                  ) as PerformanceResourceTiming[];
                  const last = resources
                    .filter((e) => e.name.endsWith("/network-live"))
                    .at(-1);
                  native(
                    "qualityTiming",
                    lang,
                    JSON.stringify({
                      ms: Math.round(performance.now() - started),
                      bytes: last?.transferSize ?? 0,
                    }),
                  ).catch(() => {});
                }
              }),
            );
          timer = window.setTimeout(read, 2500);
        } else if (external) {
          // A stop and another start can fit between two native snapshots.
          timer = window.setTimeout(read, 1200);
        }
      } catch {
        if (!ctrl.signal.aborted) {
          setLive(undefined);
          setReadFailed(true);
          timer = window.setTimeout(read, 5000);
        }
      }
    }
    read();
    return () => {
      ctrl.abort();
      clearTimeout(timer);
    };
  }, [rev, lang, visible, external]);
  async function action(name: MonitorCommand, data?: object) {
    if (busy || stopping || (name === "monitorStart" && !canStart)) return;
    wait(true);
    fail(undefined);
    try {
      await native(name, lang, data ? JSON.stringify(data) : "");
      // Acknowledgement invalidates the previous snapshot. Only a new read confirms state.
      reading.current?.abort();
      setLive(undefined);
      setPending(name);
      edit(false);
      bump((i) => i + 1);
    } catch {
      fail(name === "monitorStop" ? "stopFailed" : "error");
    } finally {
      wait(false);
    }
  }
  function standard(seconds:0|60) {
    // Both shortcuts are fixed. They never reuse a site, tag or custom target from the editor.
    void action("monitorStart", {
      scope:"quality", refs:["1.1.1.1","8.8.8.8"], custom:"", site:"", label:"",
      https:false, hostStep:5, seconds, cadence:2, budget:hourlyCost(2,"","",false), consent:true,
    });
  }
  const samples = Object.entries(live?.samples ?? {}).filter(
    ([k]) => !["host", "web"].includes(k),
  );
  const signal = !live ? "unknown" : live.running ? "active" : live.end ? "stopped" : "ready";
  const status = !live?.running
    ? "ready"
    : live.rehearsal
      ? "fixture"
      : live.problem === "reconfirm"
        ? "reconfirm"
        : samples.some(([, v]) => v?.[1] === "offline")
          ? "offline"
          : samples.some(([, v]) => v?.[4])
            ? "issue"
            : samples.length &&
                samples.every(
                  ([, v]) =>
                    v?.[1] === "reply" &&
                    v[3] != null &&
                    Date.now() / 1000 - v[0] < 12,
                )
              ? "clear"
              : live.scope === "quality"
                ? "uncertain"
                : "active";
  return (
    <section className="q-panel home-panel">
      <div className="home-header">
        <div>
          <div className="home-title"><h1>{editing?l("config"):["持续监测","継続監視","Continuous monitoring"][languages.indexOf(lang)]}</h1>
            <span role="status" className={"signal-state "+(live?.running?"recording":"")}><i/>{l(signal)}</span>
          </div>
          <p>{readFailed ? l("readingsUnavailable") : !live ? l("checkingStatus") : live.running ? l(status) : l("overviewHelp")} {live?.state==="interrupted" && l("earlier")}</p>
        </div>
        {showStop ? (
          <button className="stop" disabled={busy || stopping} onClick={() => action("monitorStop")}>
            <Square size={14} fill="currentColor"/>{l(stopping ? "stopRequested" : "stop")}
          </button>
        ) : editing ? (
          <button disabled={busy} onClick={()=>edit(false)}><X size={16}/>{l("cancel")}</button>
        ) : (
          <div className="q-actions">
            <button className="primary q-quick" disabled={!canStart} onClick={()=>standard(60)}>
              <Timer size={17}/>{l("quick")}
            </button>
            <button className="q-ongoing" disabled={!canStart} onClick={()=>standard(0)}>
              <Play size={15}/>{l("launch")}
            </button>
          </div>
        )}
      </div>
      {!editing && !showStop && <div className="q-extras">
        <details><summary>{l("about")}</summary>
          <p>{l("quickScope")} {l("how")}</p>
          <p>{l("practice")}</p>
        </details>
        <button className="link q-custom" disabled={!canStart} onClick={()=>edit(true)}>{l("customize")}</button>
        <button className="link q-demo" disabled={!canStart}
          onClick={()=>void action("monitorStart", {
            scope:"quality", refs:[], custom:"", site:"", label:"", https:false,
            hostStep:5, seconds:60, cadence:1, budget:180, consent:true,
          })}>
          <FlaskConical size={15}/>{l("rehearsal")}
        </button>
      </div>}
      {control}
      <div className="panel home-body">
      {live?.running && (
        <div className="q-row live-readings">
          {live.scope==="quality" && <span>{l("recentRate")} <b>{percent(live.recentCoverage ?? null)}</b></span>}
          {samples.map(([k, v], index) => (
            <span key={k} title={live.rehearsal ? undefined : live.addresses?.[k]}>
              {live.rehearsal ? l("demoLane")+" "+(index+1) : l(k)}{" "}
              <b>{v?.[2] != null ? v[2] + " ms" : l(v?.[1] ?? "unknown")}</b>
            </span>
          ))}
          <span>
            {l("elapsed")}{" "}
            <b>
              {timeText(
                Math.max(0, Math.floor(Date.now() / 1000 - live.start)),
              )}
            </b>
          </span>
        </div>
      )}
      {live?.samples && live.running && (
        <p>
          {l("today")}{" "}
          <b>
            {live.incidents} · {live.duration} s
          </b>
          {" · "}{l("latest")} {date(live.latest, lang)}
        </p>
      )}
      {(error || readFailed) && (
        <p role="alert">
          {error && l(error)}{" "}{readFailed && l("liveUnavailable")}{" "}
          <button
            aria-label={l("retryStatus")}
            onClick={() => {
              fail(undefined);
              bump((x) => x + 1);
            }}
          >
            ↻
          </button>
        </p>
      )}
      {editing && !live?.running && (
        <form onSubmit={e=>e.preventDefault()}>
          <p className="meta">{l("instructions")}</p>
          <div>
            <div className="q-fields">
              {[first, second, custom, label].map((value, i) => (
                <label key={i}>
                  {l(["ref1", "ref2", "custom", "label"][i])}{" "}
                  {i < 3 ? "IPv4" : ""} {i === 2 ? l("optional") : ""}
                  <input
                    required={i < 2}
                    maxLength={i === 3 ? 32 : 15}
                    value={value}
                    onChange={(e) =>
                      [a, b, c, tag][i](e.target.value.trimStart())
                    }
                  />
                </label>
              ))}
                <label>
                  {l("duration")}
                  <select
                    value={seconds}
                    onChange={(e) => duration(+e.target.value)}
                  >
                    {[0, 60, 900, 3600, 86400].map((s) => (
                      <option value={s} key={s}>
                        {s ? s / 60 + " min" : l("manual")}
                      </option>
                    ))}
                  </select>
                </label>
            </div>
            <details>
              <summary>{l("options")}</summary>
              <div className="q-fields">
                <label>
                  {l("rate")}
                  <select
                    value={cadence}
                    onChange={(e) => rate(+e.target.value)}
                  >
                    {[1, 2, 3, 4, 5].map((x) => (
                      <option value={x} key={x}>
                        {x} s
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  {l("host")}
                  <select
                    value={hostStep}
                    onChange={(e) => host(+e.target.value)}
                  >
                    {[5, 10, 15].map((x) => (
                      <option value={x} key={x}>
                        {x} s
                      </option>
                    ))}
                  </select>
                </label>
                <label>
                  DNS · 60 s · {l("optional")}
                  <input
                    type="url"
                    value={site}
                    placeholder="https://"
                    maxLength={256}
                    onChange={(e) => {
                      web(e.target.value);
                      if (!e.target.value) head(false);
                    }}
                  />
                </label>
              </div>
              <label>
                <input
                  type="checkbox"
                  disabled={!site}
                  checked={https}
                  onChange={(e) => head(e.target.checked)}
                />{" "}
                HTTPS HEAD · 60 s
              </label>
            </details>
          </div>
          <p>
            {l("gateway")} ICMP 1 s · {first}, {second}
            {custom ? ", " + custom : ""} ICMP {cadence} s · {l("host")}{" "}
            {hostStep} s · {seconds ? seconds / 60 + " min" : l("manual")}
          </p>
          {site && (
            <p>
              {site} · DNS {https ? "+ HTTPS HEAD" : ""} · 60 s
            </p>
          )}
          <p>
            {l("rolling")} <b>{budget.toLocaleString(lang)}</b>
          </p>
          <p className="meta">{l("consent")}</p>
          <p>
            <button className="primary" type="button" disabled={!canStart} onClick={e=>{
              // Only the labelled button can start a plan. Enter in a target field cannot.
              if (e.currentTarget.form?.reportValidity()) void action("monitorStart", {
                scope:"quality", refs:[first,second], custom, site, https, seconds,
                cadence, hostStep, label, consent:true, budget,
              });
            }}>
              {l("start")}
            </button>
          </p>
        </form>
      )}
      {!editing && live && <>
        {live.scope==="quality"&&live.key&&(live.running||!!live.end&&live.end>live.start)?
          <Period key={live.key+live.state} compact lang={lang} history={history}
            session={{id:live.key,start:live.start,end:live.end??null,target:live.label,scope:live.scope,state:live.state??""}} sessions={[]}
            rolling={live.running?Math.floor(Date.now()/5000):undefined} />
          :!live.running&&!live.key?<div className="welcome">
            <div className="welcome-icon"><Activity size={25}/></div>
            <div><small>{l("empty")}</small><h2>{l("welcome")}</h2><p>{l("guide")}</p></div>
            <div className="welcome-checks">{["firstStep","secondStep","thirdStep"].map(k=>
              <span key={k}>{l(k)}</span>)}</div>
          </div>:<p>{live.label} · {date(live.start,lang)} — {date(live.end,lang)}</p>}
      </>}
      {!editing&&<div className="home-links">
        <button className="q-history-link" onClick={()=>history()}><History size={16}/>{l("history")}<ArrowRight size={14}/></button>
      </div>}
      </div>
    </section>
  );
}

type Session = {
  id: string;
  start: number;
  end: number | null;
  target: string;
  scope: string;
  state: string;
};
type EventRow = {
  first: number;
  last: number;
  previous: number | null;
  recovery: number | null;
};
type Metrics = {
  median: number | null;
  p95: number | null;
  maximum: number | null;
  jitter: number | null;
  valid: number;
  expected: number;
  coverage: number | null;
  noReply: number | null;
  streak: number;
  spikes: number;
  unsuitable: boolean;
  missing: number;
  unavailable: number;
  counts: Record<string, number>;
  normalMean: number | null;
  spikeMean: number | null;
  events: EventRow[];
  gaps: EventRow[];
  https: number | null;
  resolved: number;
};
type Report = TimelineData & {
  diagnosis?: Record<string,string[]>;
  roles: Record<string, Metrics>;
  host: Record<string, Record<string, { avg: number }>>;
  votes: Record<string, number>;
  sessions: unknown[];
  incidents: number;
  duration: number;
  excluded: number;
  inactive: number[][];
  config: {
    refs: string[];
    custom: string;
    label: string;
    site: string;
    rehearsal?: boolean;
  };
  start: number;
  end: number;
};
export function localInput(t: number) {
  const d = new Date(Math.floor(t) * 1000);
  return new Date(d.getTime() - d.getTimezoneOffset() * 60000)
    .toISOString()
    .slice(0, 19);
}
function percent(x: number | null) {
  return x === null ? "—" : +(100 * x).toFixed(2) + "%";
}
function Diagnosis({view,lang,brief=false}:{view:Report;lang:Lang;brief?:boolean}) {
  const l=translator(lang);
  const lines=view.diagnosis?.[lang]??[];
  if(!lines.length) return null;
  const end = Object.keys(view.findings.loss.longest).length ? 3 : 2;
  if (brief) {
    const t=textFor(lang);
    const targets=["gateway","ref1","ref2",...(view.config.custom?["custom"]:[])].map(role=>view.roles?.[role]);
    const complete=!view.inactive.length && !view.excluded && targets.every(r=>r?.valid>0 && r.expected===r.valid && r.counts);
    const missed=targets.some(r=>r?.valid>0 && r.counts && (r.counts.reply??0)<r.valid);
    const spikes=targets.some(r=>r?.spikes>0);
    const both=view.findings.loss.longest.both;
    const together=both?.count>0 && both.gateway.reply===both.count;
    const n=both?.count;
    const summary=view.config.rehearsal ? l("fixture") :
      together ? t("连续 "+n+" 次，路由器都有回复，但两个网络检测点都没回复。",
        "連続 "+n+" 回、ルーターは応答しましたが、外部の 2 か所からは応答がありませんでした。",
        "For "+n+" checks in a row, the router replied but neither internet destination did.") :
      missed ? t("有些检测没有收到回复。","応答がないチェックがありました。","Some checks received no reply.") :
      !complete ? t("有些时间没有测到，暂时无法判断。","測定できなかった時間があり、判断できません。","There are gaps in the readings.") :
      spikes ? t("每次都有回复，但有时响应较慢。","すべて応答しましたが、遅れることがありました。","All checks got replies, but some were slow.") :
      t("这段时间的检测都收到了回复。","この間のチェックはすべて応答しました。","All checks in this period received replies.");
    return <div className="q-diagnosis"><strong>{summary}</strong>
      {!view.config.rehearsal && missed && <>
        <p>{t("下次卡顿时，用连着同一网络的手机打开网页，看看是否也会卡。","次に遅くなったら同じネットワークのスマホでもページを開いてみてください。","Next time, check whether a phone on the same network is slow too.")}</p>
        <small>{l("limits")}</small>
      </>}
      <details><summary>{l("evidence")}</summary>
        {lines.map((line,i)=><p key={i}>{line}</p>)}
      </details></div>;
  }
  return <div className="q-diagnosis"><strong>{lines[0]}</strong>
    {lines.slice(1,end).map((line,i)=><p key={i}>{line}</p>)}
    {lines.length>end&&<details><summary>{l("evidence")}</summary>
      {lines.slice(end).map((line,i)=><p key={i}>{line}</p>)}</details>}
  </div>;
}

function Evidence({ lang, view, zoom }: { lang: Lang; view: Report; zoom:(a:number,b:number)=>void }) {
  const l = translator(lang),
    cfg = view.config;
  const target: Record<string, string> = {
    ref1: cfg.refs[0],
    ref2: cfg.refs[1],
    custom: cfg.custom,
    web: cfg.site,
  };
  return (
    <>
      <Diagnosis view={view} lang={lang}/>
      <ReviewTimeline view={view} lang={lang} zoom={zoom}/>
      {cfg.rehearsal && <p className="notice">{l("fixture")}</p>}
      <p>
        {cfg.label} · {date(view.start, lang)} – {date(view.end, lang)}
      </p>
      <p>
        <b>
          {l("sessions")} {view.sessions.length} · {l("incident")}{" "}
          {view.incidents} · ≈ {view.duration} s
        </b>
      </p>
      {(!view.series.length || !view.series.some(p=>Object.values(p.lanes).some(r=>r.valid))) && <p role="status">{l("noData")}</p>}
      <p className="meta">{l("gapNote")}</p>
      {view.excluded > 0 && (
        <p role="alert">
          {l("edge")} · {view.excluded}
        </p>
      )}
      <div className="q-cards">
        {Object.entries(view.roles).map(([k,r])=><article key={k}>
          <strong>{l(k)} <small>{target[k]}</small></strong>
          <div>{l("coverage")} <b>{percent(r.coverage)}</b> · {r.valid}/{r.expected}</div>
          {["host","web"].includes(k) ? null : <>
            <div>{l("median")} <b>{r.median??"—"} ms</b> · P95 {r.p95??"—"} ms</div>
            <div>{l("max")} {r.maximum??"—"} ms · {l("jitter")} {r.jitter??"—"} ms</div>
            <div>{l("missed")} <b>{r.valid?(r.valid-(r.counts.reply??0))+" / "+r.valid:"—"}</b> · {percent(r.noReply)} · {l("streak")} {r.streak}</div>
            <small>{l("timeout")} {r.counts.timeout??0} · {l("unreachable")} {r.counts.unreachable??0}</small>
            <div>{l("spikes")} {r.spikes}</div>
          </>}
          <small>{l("gaps")} {r.missing} · {l("unavailable")} {r.unavailable}</small>
        </article>)}
      </div>

      {Object.entries(view.roles).map(([k, r]) => (
        <div key={k}>
          {r.unsuitable && (
            <p role="alert">
              {l(k)} · {l("unreliable")}
            </p>
          )}
          {r.maximum !== null && (
            <>
              <small>
                {l(k)} · {l("max")} {r.maximum} ms · {l("normal")}{" "}
                {r.normalMean ?? "—"} ms · {l("spikes")} {r.spikeMean ?? "—"} ms
              </small>

            </>
          )}
          {k === "web" && (
            <p>
              DNS ✓ {r.resolved} · HTTPS ✓ {percent(r.https)}
            </p>
          )}
        </div>
      ))}
      <details><summary>{l("tech")}</summary><h3>{l("lead")}</h3>
      {Object.entries(view.votes)
        .filter(([, v]) => v > 0)
        .map(([k, n]) => (
          <div key={k}>
            {l(k)} · {n}
          </div>
        ))}
      <p className="meta">{l("limits")}</p>
      <details>
        <summary>{l("pressure")}</summary>
        {Object.entries(view.host).map(([group, data]) => (
          <p key={group}>
            {l(group)} ·{" "}
            {Object.entries(data)
              .map(
                ([k, x]) =>
                  k +
                  " " +
                  x.avg +
                  ({
                    cpu: "%",
                    available_memory: " B",
                    read_latency: " ms",
                    write_latency: " ms",
                    rx: " B/s",
                    tx: " B/s",
                  }[k] ?? ""),
              )
              .join(" · ")}
          </p>
        ))}
      </details>
      <details>
        <summary>{l("events")}</summary>
        <p>{l("latest100")}</p>
        {Object.entries(view.roles).map(([k, r]) => (
          <div key={k}>
            <b>{l(k)}</b> ·{" "}
            {Object.entries(r.counts)
              .map(([s, n]) => l(s) + " " + n)
              .join(" · ")}
            {r.events
              .slice()
              .reverse()
              .map((e, i) => (
                <p key={i}>
                  {l("incident")} [{date(e.previous, lang)},{" "}
                  {date(e.first, lang)}] → [{date(e.last, lang)},{" "}
                  {date(e.recovery, lang)}]
                </p>
              ))}
            {r.gaps.map((e, i) => (
              <p key={i}>
                {l("gaps")} {date(e.first, lang)} – {date(e.last, lang)}
              </p>
            ))}
          </div>
        ))}
        {view.inactive.map(([a, b], i) => (
          <p key={i}>
            {l("outside")} {date(a, lang)} – {date(b, lang)}
          </p>
        ))}
      </details></details>
    </>
  );
}
export function qualityPeriod(session: Pick<Session,"id"|"start"|"end">,preset=0,now=Date.now()/1000) {
  const end=session.end??now;
  const today=new Date(now*1000);
  today.setHours(0,0,0,0);
  const seven=[1,2,3,7].includes(preset);
  return {key:session.id,
    start:preset===6?today.getTime()/1000:seven?end-7*86400:
      Math.max(session.start,end-(preset===4?900:preset===5?3600:30*86400)),
    end:preset===6?now:end,
    begin:[0,19,20,11][preset]??0,finish:[24,20,19,12][preset]??24,
    day:preset===3?"weekend":"all",single:!seven&&preset!==6};
}

// The date controls display whole seconds, but stored session boundaries can be fractional.
export function evidenceInterval(session: Pick<Session,"start"|"end">, from:number, to:number) {
  if (session.end == null) return null;
  const start = Math.max(from, session.start), end = Math.min(to, session.end);
  return start < end ? {start, end} : null;
}

function Period({
  lang,
  session,
  sessions,
  second = false,
  compact = false, rolling, history, initial, findTime, preset=0, onReview,
}: {
  lang: Lang;
  session: Session;
  sessions: Session[];
  second?: boolean;
  compact?: boolean;
  rolling?:number;history?:(span:[number,number])=>void;
  initial?:[number,number]; findTime?:boolean; preset?:number;
  onReview?:(id:string, span:[number,number])=>void;
}) {
  const l = translator(lang);
  const [query, update] = useState(() => ({...qualityPeriod(session,preset),...(initial?{start:initial[0],end:initial[1]}:{})}));
  const [dirty, mark] = useState(false);
  const [revision,reset] = useState(0);
  function choose(next:typeof query){mark(false);set(undefined);reset(i=>i+1);update(next)}
  function zoom(start:number,end:number){choose({...query,start,end})}
  const source = sessions.find((x) => x.id === query.key) ?? session;
  const selection = evidenceInterval(source, query.start, query.end);
  const [result, set] = useState<Report>(),
    [status, show] = useState("loading"),
    [saving, save] = useState(false);
  useEffect(() => {
    const ctrl = new AbortController();
    if(rolling===undefined){set(undefined);show("loading");}
    const end=Date.now()/1000;
    const windowQuery=rolling===undefined?query:{...query,start:Math.max(session.start,end-300),end};
    const params = new URLSearchParams(
      Object.entries(windowQuery).map(([k, v]) => [k, String(v)]),
    );
    request<Report>("quality?" + params, ctrl.signal)
      .then((value) => {
        if (!ctrl.signal.aborted) {
          set(value);
          show("");
        }
      })
      .catch(() => {
        if (ctrl.signal.aborted) return;
        set(undefined);
        show("error");
      });
    return () => ctrl.abort();
  }, [query,rolling]);
  async function download(name: string) {
    if(dirty||!result||saving) return;
    save(true);
    try {
      const res = await native(name, lang, JSON.stringify(query));
      show(res.cancelled ? "" : "saved");
    } catch {
      show("error");
    } finally {
      save(false);
    }
  }
  const reviewWindow = result && query.single && query.day==="all" && query.begin===0 &&
    query.finish===24 && !dirty ? selection : null;
  const statusLine=status && <p role="status">{l(status)}</p>;
  if(compact) return <div className="q-recap">
    <div className="recap-heading"><b><Timer size={15}/> {l(rolling!==undefined?"now":"previous")} {session.target}</b>
      {result&&<small>{date(result.start,lang)} – {date(result.end,lang)} · {timeText(Math.round(result.end-result.start))}</small>}</div>
    {statusLine}
    {result && <>
      <Diagnosis view={result} lang={lang} brief/>
      <ReviewTimeline key={rolling===undefined?"closed":String(result.start)} compact view={result} lang={lang} zoom={(a,b)=>history?.([a,b])}/>
    </>}
  </div>;
  return (
    <section className="panel q-panel period">
      {second&&<h2>{l("window")}</h2>}
      {reviewWindow && result &&
        <ShareSelection key={JSON.stringify([source.id,reviewWindow,lang])}
          lang={lang} id={source.id} {...reviewWindow} readings={result.roles}
          paired={result.findings.loss.longest.both} demo={result.config.rehearsal}/>}
      {query.single && selection && (selection.start!==source.start || selection.end!==source.end) &&
        <p className="ev-interval"><b>{l("viewed")}</b> {date(selection.start,lang)} – {date(selection.end,lang)}</p>}
      <div className="q-row">
        {([["full",0],["refresh",4],["hour",5],["dayNow",6],["week",7]] as const).map(([k,i]) =>
          <button disabled={status==="loading"} key={k} onClick={()=>choose(qualityPeriod(source,i))}>{l(k)}</button>)}
      </div>
      {(source.end??Date.now()/1000)-source.start>30*86400&&<p>{l("rangeLimit")}</p>}
      {!query.single && <p><b>{l(query.day)} · {l("hours")} {query.begin}–{query.finish}</b> · {l("same")}</p>}
      <details open={findTime}><summary>{l("filters")}</summary>
      <div className="q-row">
        {["peak","other","weekend11"].map((k,i) =>
          <button disabled={status==="loading"} key={k} onClick={()=>choose(qualityPeriod(source,i+1))}>{l(k)}</button>)}
      </div>
      <form
        onChange={(e)=>{if(e.target.getAttribute("name")!=="key")mark(true)}}
        key={revision}
        onSubmit={(e) => {
          e.preventDefault();
          const data = new FormData(e.currentTarget);
          const stamp = (k: string) =>
            new Date(String(data.get(k))).getTime() / 1000;
          choose({
            key: String(data.get("key")),
            start: stamp("from"),
            end: stamp("to"),
            day: String(data.get("day")),
            begin: +String(data.get("begin")),
            finish: +String(data.get("finish")),
            single: !data.has("combine"),
          });
        }}
      >
        <div className="q-fields">
          {second?<label>
            {l("sessions")}
            <select name="key" defaultValue={query.key} onChange={(e) => {
              const selected = sessions.find((x) => x.id === e.target.value);
              if (selected) choose(qualityPeriod(selected));
            }}>
              {sessions
                .filter((x) => x.scope === "quality")
                .map((x) => (
                  <option value={x.id} key={x.id}>
                    {x.target} · {date(x.start, lang)}
                  </option>
                ))}
            </select>
          </label>:<input type="hidden" name="key" value={query.key}/>}
          {(["from", "to"] as const).map((k) => (
            <label key={k}>
              {l(k)}
              <input
                required
                name={k}
                step="1"
                type="datetime-local"
                defaultValue={localInput(
                  k === "from" ? query.start : Math.ceil(query.end),
                )}
              />
            </label>
          ))}
          <label>
            {l("day")}
            <select name="day" defaultValue={query.day}>
              {["all", "weekday", "weekend"].map((x) => (
                <option value={x} key={x}>
                  {l(x)}
                </option>
              ))}
            </select>
          </label>
          <label>
            {l("hours")}
            <span className="q-row">
              <input
                type="number"
                name="begin"
                min="0"
                max="23"
                defaultValue={query.begin}
                required
              />{" "}
              –{" "}
              <input
                type="number"
                name="finish"
                min="0"
                max="24"
                defaultValue={query.finish}
                required
              />
            </span>
          </label>
        </div>
        <div className="q-row">
          <label>
            <input
              type="checkbox"
              name="combine"
              defaultChecked={!query.single}
            />{" "}
            {l("same")}
          </label>
          <button disabled={status === "loading"}>{l("apply")}</button>
        </div>
      </form></details>
      {dirty && <p role="alert">{l("pending")}</p>}
      {status && <p role="status">{l(status)}</p>}
      {result && (
        <>
          <Evidence key={JSON.stringify(query)} lang={lang} view={result} zoom={zoom}/>
          {reviewWindow &&
            <EvidenceReview key={JSON.stringify(query)} lang={lang} id={source.id}
              {...reviewWindow} zoom={zoom} sessions={sessions}
              open={(id,a,b)=>{
                if(!second && onReview && id!==session.id) onReview(id,[a,b]);
                else choose({...query,key:id,start:a,end:b});
              }}/>}
          <p>{l("note")}</p>
          <fieldset disabled={dirty||saving} className="q-row exports">
            <button disabled={saving} onClick={() => download("qualityCsv")}>
              CSV
            </button>
            <button
              disabled={saving || query.end - query.start > 3600}
              onClick={() => download("qualitySamples")}
            >
              {l("raw")}
            </button>
            <button disabled={saving} onClick={() => download("qualityReport")}>
              {l("report")}
            </button>
          </fieldset>
        </>
      )}
    </section>
  );
}
export function QualityHistory(props: {
  lang: Lang;
  session: Session;
  sessions: Session[];
  initial?:[number,number]; evening?:boolean;findTime?:boolean;
  onReview:(id:string, span:[number,number])=>void;
}) {
  const [compare, toggle] = useState(!!props.evening);
  return (
    <>
      <label>
        <input
          type="checkbox"
          checked={compare}
          onChange={(e) => toggle(e.target.checked)}
        />{" "}
        {translator(props.lang)("compare")}
      </label>
      <Period {...props} preset={props.evening?1:0} />
      {compare && <Period {...props} initial={undefined} preset={props.evening?2:0} second />}
    </>
  );
}
