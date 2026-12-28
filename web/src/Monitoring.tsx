import { useEffect, useState } from "react";
import { Activity, Play, Square } from "lucide-react";
import { languages, type Lang } from "./i18n";
import { QualityHistory, useForeground } from "./Quality";
import { NetworkProductAdvice } from "./NetworkProductAdvice";
import { native, request } from "./desktopData";

const words: Record<string, string[]> = {
  legacy: ["其他模式 · 仅本机、回环、单目标","その他のモード · 端末、ループバック、単一宛先","Other modes and local checks"],
  home: ["在概览开始网络监测", "概要から監視を開始", "Start network monitoring on Overview"],
  quality: ["网络质量", "ネットワーク品質", "Network quality"],
  reconfirm: ["路径或电源变化。停止后重新授权。","経路・電源の変更。停止して再度許可してください。","Path or power changed. Stop and authorize again."],
  manual: ["直到手动停止", "手動で停止するまで", "Until stopped"],
  hourly: ["每滚动小时上限", "直近1時間の上限", "Limit per rolling hour"],
  host: ["仅本机", "端末のみ", "This PC only"],
  loopback: ["离线回环", "ローカルテスト", "Offline loopback"],
  gateway: ["本地网关", "ゲートウェイ", "Local gateway"],
  public: ["指定公网网站", "指定の公開サイト", "Public website"],
  start: ["开始监测", "監視を開始", "Start monitoring"],
  stop: ["停止监测", "監視を停止", "Stop monitoring"],
  idle: ["监测已关闭", "監視停止中", "Monitoring off"],
  live: ["监测中", "監視中", "Monitoring active"],
  options: ["新建监测", "監視の設定", "New session"],
  step: ["采样间隔", "測定間隔", "Every"],
  period: ["监测时长", "監視時間", "Duration"],
  scope: ["观测范围", "対象", "Scope"],
  minutes: ["分钟", "分", "min"],
  seconds: ["秒", "秒", "s"],
  budget: ["最多操作次数", "最大試行数", "Maximum operations"],
  progress: ["已预留 / 上限", "予約済み / 上限", "Reserved / limit"],
  publicNote: [
    "每轮仅向指定网站执行一次系统 DNS 查询、一次 ICMP 和一次直连 HTTPS HEAD。不会跟随重定向。检测到代理、非物理默认路径或路径变化时停止。",
    "各回は指定先へのシステム DNS、ICMP、直接 HTTPS HEAD を各1回。リダイレクトなし。明示プロキシ、仮想経路や経路変更時に停止します。",
    "Each round allows one system DNS lookup, one echo and one direct HTTPS HEAD to this site only. No redirects. Explicit proxies, virtual default routes or route changes stop the session.",
  ],
  gatewayNote: [
    "每轮仅向当前私有 IPv4 网关发送一次 ICMP。",
    "現在のプライベート IPv4 ゲートウェイに各回1回だけ送信します。",
    "One echo per round to the current private IPv4 gateway only.",
  ],
  loopbackNote: [
    "每轮向本机发送一次 ICMP 和一次 HTTP HEAD。不测试公网。",
    "各回はこの端末に ICMP と HTTP HEAD を各1回送ります。外部通信は測定しません。",
    "One echo and one HTTP HEAD per round on this PC. Internet access is untested.",
  ],
  hostNote: [
    "仅采集本机计数器，不发起网络探测。",
    "端末のカウンターのみ。通信テストは行いません。",
    "Local counters only. No network probes.",
  ],
  grant: [
    "授权以上目标、频率、时长和预算并开始",
    "上記の対象・間隔・時間・上限で許可して開始",
    "Authorize this target, interval, duration and budget",
  ],
  check: ["60 秒网络体检", "60秒ネットワーク診断", "60-second checkup"],
  quick: [
    "在本机做离线体检，或选择单个公网网站查看 60 秒内的连接变化。",
    "端末内で診断するか、公開サイトを1件選んで60秒間の変化を確認します。",
    "Start offline or select one public site to observe changes over 60 seconds.",
  ],
  history: ["监测记录", "監視履歴", "Sessions"],
  latest: ["最新记录", "最新", "Latest"],
  window: ["查看范围", "表示期間", "Time window"],
  custom: ["选择故障时段", "障害時間帯を選択", "Select incident window"],
  apply: ["查看时段", "表示", "Apply range"],
  from: ["开始", "開始", "From"],
  to: ["结束", "終了", "To"],
  within: [
    "范围以所选记录的结束时间为准，时间使用本地时区。",
    "選択した記録の終了時点から遡ります。時刻は現地時間です。",
    "Ranges end at the last session time. Times are local.",
  ],
  observed: [
    "已采样的请求均有响应，未见明显异常。",
    "測定できた要求にはすべて応答がありました。",
    "Sampled requests responded without a detected anomaly.",
  ],
  limited: [
    "采样或回复证据不足，暂时无法评价稳定性。",
    "観測または応答が不足し、安定性は判定できません。",
    "There is too little evidence to assess stability.",
  ],
  mixed: [
    "部分请求成功，部分失败，连接表现有变化。",
    "成功と失敗の両方があり、接続状態が変化しました。",
    "Some requests succeeded and others failed.",
  ],
  failedPath: [
    "所测请求出现失败，尚不能确认是网站还是网络路径的问题。",
    "測定した要求に失敗がありました。サイトと経路の切り分けはできません。",
    "Requests failed. The site and network path remain possible explanations.",
  ],
  slower: [
    "响应时间超过可比历史范围。",
    "過去の同条件より応答が遅くなりました。",
    "Response time rose above the historical range.",
  ],
  noEcho: [
    "有结果的 ICMP 探测均未收到回复。设备可能限制 ICMP。",
    "結果のある ICMP 測定はすべて無応答でした。ICMP が制限されている可能性があります。",
    "No ICMP echo replies were observed. ICMP may be restricted.",
  ],
  partialEcho: [
    "部分 ICMP 探测未收到回复。设备可能限制 ICMP。",
    "一部の ICMP 測定は無応答でした。ICMP が制限されている可能性があります。",
    "Some ICMP echo replies were missing. ICMP may be restricted.",
  ],
  hostOnly: [
    "有本机观测记录，未发现达到阈值的资源压力。",
    "端末の負荷は測定範囲内で閾値未満です。",
    "No pressure threshold was reached in available PC readings.",
  ],
  pressure: [
    "本机出现资源压力。请对照同一时段的任务管理器记录。",
    "端末の負荷が高い時間があります。同時刻のタスク マネージャー記録を確認してください。",
    "This PC showed resource pressure. Compare Task Manager readings from the same time.",
  ],
  noData: [
    "此时段没有样本。",
    "この時間帯には測定値がありません。",
    "No samples in this interval.",
  ],
  limit: [
    "结论仅限观测时段。空档不表示断网，ICMP 未应答不代表业务丢包。",
    "結果は観測期間のみ。欠測は切断、ICMP 無応答は実通信の損失を意味しません。",
    "Applies only to this window. Gaps do not prove outages. Missed echoes do not measure application packet loss.",
  ],
  next: [
    "请对照故障前后的同一路径记录，查看最先变化的阶段。",
    "障害前後の同じ経路で最初に変化した段階を確認してください。",
    "Compare the same path before and after the symptom to see which stage changed first.",
  ],
  together: [
    "次网络异常与本机压力同时出现，不能据此确定因果。",
    "回、通信異常と端末負荷が同時に発生。因果関係は不明です。",
    "samples show both network issues and PC pressure. Causality is unknown.",
  ],
  samples: ["样本", "測定数", "Samples"],
  coverage: ["覆盖率", "カバー率", "Coverage"],
  unanswered: ["ICMP 未应答", "ICMP 無応答", "Missed echoes"],
  jitter: [
    "相邻回显时差中位数",
    "隣接する応答時間差の中央値",
    "Median successive RTT difference",
  ],
  ok: ["成功 / 失败", "成功 / 失敗", "Success / failure"],
  missing: ["不完整", "不完全", "Incomplete"],
  gaps: ["采样空档", "欠測区間", "Gaps"],
  cpu: ["CPU", "CPU", "CPU"],
  available_memory: ["可用物理内存", "使用可能メモリ", "Available RAM"],
  rx: ["下载", "受信", "Download"],
  tx: ["上传", "送信", "Upload"],
  disk_read: ["磁盘读取", "ディスク読込", "Disk read"],
  disk_write: ["磁盘写入", "ディスク書込", "Disk write"],
  read_latency: ["读取延迟", "読込遅延", "Read latency"],
  write_latency: ["写入延迟", "書込遅延", "Write latency"],
  rtt: ["回显往返时间", "往復時間", "Echo RTT"],
  elapsed_ms: ["请求耗时", "所要時間", "Request time"],
  first_byte_ms: ["等待首字节", "最初のバイトまで", "First-byte wait"],
  curves: ["观测趋势", "観測の推移", "Trends"],
  median: ["中位数", "中央値", "Median"],
  current: ["最近样本", "直近の測定", "Latest sample"],
  evidence: ["指标与原始证据", "指標と根拠", "Measurements and evidence"],
  interfaces: ["物理网卡", "物理アダプター", "Physical adapters"],
  up: ["已连接", "接続", "Connected"],
  down: ["未连接", "未接続", "Disconnected"],
  errors: ["累计收发错误", "受信・送信エラー累計", "RX / TX errors"],
  anomalies: ["异常时段", "異常時間帯", "Anomaly intervals"],
  compare: [
    "前后对比（相邻最多 5 分钟）",
    "前後の比較（各最大5分）",
    "Adjacent intervals (up to 5 min each)",
  ],
  before: ["之前", "前", "Before"],
  during: ["所选时段", "選択範囲", "Selected"],
  after: ["之后", "後", "After"],
  baseline: [
    "较早的同条件成功请求",
    "同条件の過去の成功",
    "Earlier comparable successes",
  ],
  few: [
    "至少需 5 个可比样本",
    "同条件で5件以上必要",
    "At least 5 comparable samples needed",
  ],
  storage: [
    "网络质量原始记录最长 6 小时，异常附近 7 天，分钟汇总 30 天。其他监测 7 天或 75,000 条。共用 512 个时段和 96 MiB，达到上限提前滚动。检测备份不包含监测。",
    "品質の生データは最長6時間、異常前後は7日、分集計は30日。その他は7日・75,000行まで。共通上限512件・96 MiBで早期削除あり。検査バックアップの対象外です。",
    "Quality retains up to 6 h raw, 7 days near incidents and 30 days of minute trends. Other monitoring retains up to 7 days or 75,000 rows. Shared limits of 512 sessions and 96 MiB can shorten retention. Test backups exclude monitoring.",
  ],
  clear: ["清空监测记录", "監視履歴を消去", "Clear monitoring history"],
  sure: [
    "永久删除全部监测记录？单次检测不受影响。",
    "監視履歴をすべて削除しますか？単発の検査履歴は残ります。",
    "Permanently erase monitoring history? Individual tests will be kept.",
  ],
  error: [
    "无法完成，请检查目标、时段和存储空间。",
    "対象・期間・空き容量を確認してください。",
    "Check the target, range and available storage.",
  ],
  complete: ["已完成", "完了", "Completed"],
  stopped: ["已停止", "停止", "Stopped"],
  running: ["进行中", "実行中", "Running"],
  route: [
    "路径改变或无法确认，已停止。",
    "経路変更または経路不明のため停止。",
    "Stopped because the route changed or could not be confirmed.",
  ],
  proxy: [
    "代理设置不适用于直连监测。",
    "プロキシ設定のため直接監視はできません。",
    "Proxy settings prevent direct monitoring.",
  ],
  denied: ["Windows 未允许回显测量，未计为丢包。","Windows により応答測定が拒否されました。損失には含めません。","Windows denied the echo measurement. It is excluded from missed replies."],
  rtt_jump: [
    "相邻回显时间变化超过 50 毫秒且超过较低值的一半。请对照当时的下载流量。",
    "連続する応答時間の差が50ミリ秒を超え、短い方の半分を上回りました。同時刻の受信量と比較してください。",
    "Adjacent echo times differed by over 50 ms and over half the lower value. Compare download traffic at that time.",
  ],
  unavailable: [
    "未能采集，请检查权限和存储空间。",
    "権限と空き容量を確認してください。",
    "Check permissions and free space.",
  ],
  unapproved: [
    "解析地址不在授权范围，已停止。",
    "許可範囲外のため停止しました。",
    "Stopped because the address is outside the authorized scope.",
  ],
  exhausted: [
    "已达到授权上限。",
    "許可した上限に達しました。",
    "Authorization limit reached.",
  ],
  diskFull: [
    "可用存储空间不足。",
    "空き容量が不足しています。",
    "Low disk space.",
  ],
  interrupted: [
    "上次监测被中断，未自动重启。",
    "前回中断。自動再開しません。",
    "Interrupted. No automatic restart.",
  ],
  suspend: ["休眠", "スリープ", "Suspend"],
  resume: ["恢复", "復帰", "Resume"],
  gap: ["采样中断", "欠測", "Sampling gap"],
  power: [
    "因休眠或恢复停止。",
    "スリープまたは復帰により停止。",
    "Stopped after a power transition.",
  ],
  clock: ["系统时间变化", "時刻変更", "Clock changed"],
  latency_rise: ["延迟升高", "遅延増加", "Latency rise"],
  echo_missed: ["未收到回显", "応答なし", "Echo missed"],
  dns_issue: ["域名解析失败", "名前解決失敗", "DNS failure"],
  tcp_issue: ["连接失败", "接続失敗", "TCP failure"],
  tls_issue: ["加密握手失败", "暗号化接続失敗", "TLS failure"],
  http_issue: ["网站错误响应", "サイトエラー", "HTTP error"],
  timeout_issue: ["请求超时", "タイムアウト", "Timeout"],
  protocol_issue: ["协议错误", "プロトコルエラー", "Protocol error"],
};
type Numbers = Record<string, number | null>;
type Session = {
  id: string;
  scope: string;
  target: string;
  start: number;
  end: number | null;
  seconds: number;
  cadence: number;
  state: string;
  spent: number;
  budget: number;
};
type View = {
  cards: Record<
    string,
    {
      guidance: Record<Lang, string>;
      limitations: Record<Lang, string>;
      sources: string[];
    }
  >;
  reportId?: string;
  verdict: string;
  samples: number;
  expected: number;
  first: number | null;
  last: number | null;
  start: number;
  end: number;
  coverage: number;
  denied: number;
  attempts: number;
  replied: number;
  unanswered: number | null;
  jitter: number | null;
  pairs: number;
  ok: number;
  errors: number;
  missing: number;
  overlap: number;
  issues: Numbers;
  medians: Numbers;
  valid: Numbers;
  chart: (Numbers & { at: number; alert: boolean })[];
  gap_count: number;
  gaps: number[][];
  events: [number, string][];
  baseline: { n: number; median_ms: number | null; limit_ms: number | null };
  anomaly_count: number;
  anomalies: { first: number; last: number; issues: string[]; count: number }[];
  comparison: Numbers[];
  latest:
    | (Numbers & {
        interfaces: {
          index: number;
          up: boolean;
          rx_link: number | null;
          tx_link: number | null;
          rx_errors: number;
          tx_errors: number;
          rx_rate: number | null;
          tx_rate: number | null;
        }[];
      })
    | null;
};
export function monitoringSummary(
  lang: Lang,
  scope: string,
  v: Pick<View, "verdict" | "attempts" | "replied" | "ok" | "errors">,
) {
  const index = languages.indexOf(lang);
  const parts: string[] = [];
  if (scope === "public" && v.ok + v.errors > 0) {
    parts.push([
      `所选时段内，网站 HTTPS 检测成功 ${v.ok} 次，失败 ${v.errors} 次。`,
      `選択期間中のサイトの HTTPS 確認は成功 ${v.ok} 件、失敗 ${v.errors} 件でした。`,
      `Website HTTPS checks in this window — ${v.ok} succeeded, ${v.errors} failed.`,
    ][index]);
  }
  if (v.verdict !== "echoOnly" && !(parts.length && ["observed", "mixed"].includes(v.verdict))) {
    parts.push(words[v.verdict][index]);
  }
  if (v.attempts > v.replied) {
    parts.push(words[v.replied === 0 ? "noEcho" : "partialEcho"][index]);
  }
  return parts.join(" ");
}

type State = {
  sessions: Session[];
  current?: Session;
  view?: View;
  running: boolean;
  size: number;
  problem?: string;
};

const bytes = ["rx", "tx", "disk_read", "disk_write", "available_memory"];
function format(k: string, n: number | null | undefined) {
  if (n == null) return "—";
  if (bytes.includes(k))
    return (
      (n / 1048576).toFixed(2) + (k === "available_memory" ? " MiB" : " MiB/s")
    );
  return +n.toFixed(2) + (k === "cpu" ? " %" : k === "link" ? " Mb/s" : " ms");
}
function Trend({ v, k, label }: { v: View; k: string; label: string }) {
  const values = v.chart.map((r) => r[k]).filter((n): n is number => n != null);
  if (!values.length) return null;
  const max = Math.max(...values, k === "cpu" ? 100 : 1),
    width = Math.max(0.01, v.end - v.start);
  const x = (at: number) =>
    Math.max(0, Math.min(490, (490 * (at - v.start)) / width)) + 5;
  const y = (n: number) => 89 - (78 * n) / max;
  return (
    <svg
      className="trend"
      viewBox="0 0 500 100"
      role="img"
      aria-label={label}
      preserveAspectRatio="none"
    >
      {[10, 50, 90].map((n) => (
        <path key={n} d={"M5 " + n + " H495"} stroke="var(--edge)" />
      ))}
      {v.chart.map((r, i) => {
        const last = v.chart[i - 1],
          n = r[k];
        if (n == null) return null;
        const line =
          last &&
          last[k] != null &&
          !v.gaps.some(([a, b]) => a < r.at && b > last.at);
        return (
          <g key={i}>
            {line && (
              <line
                x1={x(last.at)}
                y1={y(last[k]!)}
                x2={x(r.at)}
                y2={y(n)}
                stroke="var(--accent)"
                strokeWidth="2"
              />
            )}
            <circle
              cx={x(r.at)}
              cy={y(n)}
              r={r.alert ? 3 : 2}
              fill={r.alert ? "var(--bad)" : "var(--accent)"}
            >
              <title>
                {new Date(r.at * 1000).toLocaleTimeString()} · {format(k, n)}
              </title>
            </circle>
          </g>
        );
      })}
    </svg>
  );
}

export function Monitoring({
  reports=false, initialScope="host", initial, evening, findTime,
  lang,
  t,
}: {
  lang: Lang;
  t: (k: string) => string;
  reports?:boolean;initialScope?:string;initial?:[number,number];evening?:boolean;findTime?:boolean;
}) {
  const l = (k: string) =>
    words[k]?.[languages.indexOf(lang)] ??
    ({ dns_ms: "DNS", tcp_ms: "TCP", tls_ms: "TLS" } as Record<string, string>)[
      k
    ] ??
    k;
  const stateLabel = (name: string) =>
    l(
      (
        {
          scope: "unapproved",
          limit: "exhausted",
          storage: "diskFull",
        } as Record<string, string>
      )[name] ?? name,
    );
  const date = (n: number | null) =>
    n == null ? "—" : new Date(n * 1000).toLocaleString(lang);
  const [scope, setScope] = useState(initialScope),
    [site, setSite] = useState("https://one.one.one.one/");
  const [duration, durationTo] = useState(0),
    [cadence, setCadence] = useState(15);
  const [key, select] = useState(""),
    [span, setSpan] = useState(900),
    [custom, range] = useState("");
  const [data, set] = useState<State>(),
    [refresh, bump] = useState(0),
    [busy, wait] = useState(false),
    [error, fail] = useState(false);
  const [metric, show] = useState("cpu"),
    s = data?.current,
    v = data?.view;
  const cost = (
    { public: 3, gateway: 1, host: 0, loopback: 2 } as Record<string, number>
  )[scope];
  const budget = ((duration || 3600) / cadence) * cost;
  const scopes = ["host", "loopback", "gateway", "public"];
  const foreground=useForeground();
  const [changed,mark]=useState(false);
  const [review,setReview]=useState<{id:string;span:[number,number]}>();
  function changeSession(id:string, interval?:[number,number]){
    mark(true);
    set(undefined);
    range("");
    setReview(interval ? {id,span:interval} : undefined);
    select(id);
  }
  useEffect(() => {
    if (!foreground) return;
    const ctrl = new AbortController();
    let timer: number;
    async function update() {
      try {
        const value = await request<State>(
          "series?span=" + span + "&key=" + key + custom,
          ctrl.signal,
        );
        if (!ctrl.signal.aborted) {
          if(reports&&!key&&(evening||findTime)&&value.current?.scope!=="quality"){
            const prior=value.sessions.find(r=>r.scope==="quality");
            if(prior){select(prior.id);return}
          }
          set(value);
          fail(false);
          if (value.running)
            timer = window.setTimeout(
              update,
              Math.max(
                2500,
                Math.min(12000, (value.current?.cadence ?? 5) * 500),
              ),
            );
        }
      } catch {
        if (!ctrl.signal.aborted) fail(true);
      }
    }
    update();
    return () => {
      ctrl.abort();
      window.clearTimeout(timer);
    };
  }, [key, span, custom, refresh, foreground,reports,evening,findTime]);
  async function action(name: string, value = "") {
    if (busy) return;
    wait(true);
    fail(false);
    try {
      await native(name, lang, value);
      range("");
      setReview(undefined);
      select("");
      setSpan(900);
      bump((n) => n + 1);
    } catch {
      fail(true);
    } finally {
      wait(false);
    }
  }
  function durationChange(n: number) {
    durationTo(n);
    setCadence(n === 60 ? 10 : n === 86400 ? 60 : 15);
  }
  const stats = v
    ? [
        [l("samples"), v.samples + " / " + v.expected],
        [l("coverage"), v.coverage + " %"],
        [l("gaps"), v.gap_count],
        ...(s?.scope === "host"
          ? []
          : [
              [
                l("unanswered"),
                v.unanswered === null
                  ? "—"
                  : v.attempts -
                    v.replied +
                    " / " +
                    v.attempts +
                    " · " +
                    v.unanswered +
                    "%",
              ],
              [l("rtt"), format("rtt", v.medians.rtt)],
              [l("jitter"), format("jitter", v.jitter) + " · " + v.pairs],
              ...(s?.scope === "gateway"
                ? []
                : [
                    [l("ok"), v.ok + " / " + v.errors],
                    [l("missing"), v.missing],
                  ]),
            ]),
      ]
    : [];
  return (
    <div className="monitoring">
      {(error || data?.problem) && (
        <p className="notice" role="alert">
          {l(data?.problem==="reconfirm"?"reconfirm":"error")}{" "}
          <button
            onClick={() => {
              range("");
              bump((x) => x + 1);
            }}
          >
            {t("refresh")}
          </button>
        </p>
      )}
      {reports&&data&&(!data.sessions.length||((evening||findTime)&&s?.scope!=="quality"))&&<p className="panel">{t("noSession")}</p>}
      {!reports&&<section className="panel">
        <div className="section-title">
          <h2>
            <Activity size={17} />
            {error ? l("unavailable") : !data ? t("working") : l(data.running ? "live" : "idle")}
          </h2>
          {(data?.running || error) && (
            <button onClick={() => action("monitorStop")} disabled={busy}>
              <Square size={13} />
              {l("stop")}
            </button>
          )}
        </div>
        {data?.running ? (
          <p>
            {l(data.sessions[0].scope)} · {data.sessions[0].target} ·{" "}
            {l("progress")} {data.sessions[0].spent} · {l(data.sessions[0].seconds ? "budget" : "hourly")} {data.sessions[0].budget}
          </p>
        ) : (
          <>
            <details open><summary>{l("legacy")}</summary>
            <button type="button" disabled={!data || busy} onClick={() =>
              action("monitorStart", JSON.stringify({scope:"loopback", target:"", cadence:10,
                seconds:60, budget:12, consent:true}))}>{l("check")}</button>
            <div className="series-options">
              <label>
                {l("scope")}
                <select
                  value={scope}
                  onChange={(e) => setScope(e.target.value)}
                >
                  {scopes.map((k) => (
                    <option key={k} value={k}>
                      {l(k)}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {l("period")}
                <select
                  value={duration}
                  onChange={(e) => durationChange(+e.target.value)}
                >
                  {[0, 60, 900, 3600, 86400].map((n) => (
                    <option key={n} value={n}>
                      {n === 0 ? l("manual") : n === 60
                        ? "60 " + l("seconds")
                        : n / 60 + " " + l("minutes")}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {l("step")}
                <select
                  value={cadence}
                  onChange={(e) => setCadence(+e.target.value)}
                >
                  {(duration === 60
                    ? [10, 15]
                    : duration === 86400
                      ? [60, 300]
                      : [15, 30, 60, 300]
                  ).map((n) => (
                    <option key={n} value={n}>
                      {n} s
                    </option>
                  ))}
                </select>
              </label>
              <label>
                {l(duration ? "budget" : "hourly")}
                <b>{budget}</b>
              </label>
            </div>
            {scope === "public" && (
              <label className="field">
                {t("siteAddress")}
                <input
                  type="url"
                  maxLength={256}
                  value={site}
                  onChange={(e) => setSite(e.target.value)}
                />
              </label>
            )}
            <p className="meta">{l(scope + "Note")}</p>
            <button
              className="primary"
              disabled={
                !data ||
                busy ||
                budget > 4320 ||
                (scope === "public" &&
                  !/^https:\/\/[a-zA-Z0-9.-]+(\/[a-zA-Z0-9/_-]*)?$/.test(site))
              }
              onClick={() =>
                action(
                  "monitorStart",
                  JSON.stringify({
                    scope,
                    target: scope === "public" ? site : "",
                    seconds: duration,
                    cadence,
                    budget,
                    consent: true,
                  }),
                )
              }
            >
              <Play size={14} />
              {scope === "gateway" || scope === "public"
                ? l("grant")
                : l("start")}
            </button></details>
          </>
        )}
      </section>}
      {data?.sessions.length ? (
        <section className="panel">
          <div className="series-options">
            <label>
              {l("history")}
              <select
                value={key}
                onChange={(e) => changeSession(e.target.value)}
              >
                <option value="">{l("latest")}</option>
                {data.sessions.map((a) => (
                  <option key={a.id} value={a.id}>
                    {date(a.start)} · {l(a.scope)} {a.scope==="quality"?a.target:""} · {stateLabel(a.state)}
                  </option>
                ))}
              </select>
            </label>
            {s?.scope==="quality"&&<small>{stateLabel(s.state)} · {date(s.start)} – {date(s.end)} · {s.cadence} s</small>}
            {s?.scope!=="quality"&&<label>
              {l("window")}
              <select
                value={custom ? "custom" : span}
                onChange={(e) => {
                  range("");
                  setSpan(+e.target.value);
                }}
              >
                {custom && (
                  <option value="custom" disabled>
                    {l("custom")}
                  </option>
                )}
                {[60, 900, 3600, 86400].map((n) => (
                  <option key={n} value={n}>
                    {n < 3600 ? n / 60 + " " + l("minutes") : n / 3600 + " h"}
                  </option>
                ))}
              </select>
            </label>}
          </div>
          {s?.scope!=="quality"&&<details>
            <summary>{l("custom")}</summary>
            <p>{l("within")}</p>
            <form
              className="series-options"
              onSubmit={(e) => {
                e.preventDefault();
                const fields = new FormData(e.currentTarget);
                const stamp = (name: string) =>
                  new Date(String(fields.get(name))).getTime() / 1000;
                range("&start=" + stamp("from") + "&end=" + stamp("to"));
                bump((n) => n + 1);
              }}
            >
              {["from", "to"].map((k) => (
                <label key={k}>
                  {l(k)}
                  <input name={k} type="datetime-local" step="1" required />
                </label>
              ))}
              <button>{l("apply")}</button>
            </form>
          </details>}
        </section>
      ) : null}
      {s?.scope === "quality" && data && (
        <>
          <QualityHistory initial={review?.id===s.id ? review.span : changed?undefined:initial}
            onReview={changeSession} evening={!changed&&evening} findTime={findTime}
            key={s.id + s.state} session={s} sessions={data.sessions} lang={lang} />
        </>
      )}
      {s && v && !error && (
        <>
          <section className="panel">
            <div className="section-title">
              <h2>
                {l(s.scope)} · {stateLabel(s.state)}
              </h2>
              <span>
                {s.spent} · {l(s.seconds ? "budget" : "hourly")} {s.budget}
              </span>
            </div>
            <p className="meta">
              {s.target} {date(v.start)} – {date(v.end)} · {s.cadence} s
            </p>
            <p>
              <b>{monitoringSummary(lang, s.scope, v)}</b>
            </p>
            {["cpu", "available_memory", "read_latency", "write_latency"].some(
              (k) => v.issues[k],
            ) &&
              v.verdict !== "pressure" && <p>{l("pressure")}</p>}
            {v.overlap > 0 && (
              <p>
                {v.overlap} {l("together")}
              </p>
            )}
            {v.denied>0 && <p>{l("denied")}</p>}
            {s.scope !== "host" && (
              <p>
                {l("next")} {l("limit")}
              </p>
            )}
            <div className="series-stats">
              {stats.map(([label, value]) => (
                <div key={label}>
                  <small>{label}</small>
                  <strong>{value}</strong>
                </div>
              ))}
            </div>
          </section>
          {Object.keys(v.cards).length > 0 && (
            <section className="panel">
              <details>
                <summary>
                  {
                    [
                      "本地排障知识与来源",
                      "ローカルの参考情報と出典",
                      "Local guidance and sources",
                    ][languages.indexOf(lang)]
                  }
                </summary>
                {Object.entries(v.cards).map(([id, card]) => (
                  <article key={id}>
                    <h3>{id}</h3>
                    <p>{card.guidance[lang]}</p>
                    <p>{card.limitations[lang]}</p>
                    <small>{card.sources.join(" · ")}</small>
                  </article>
                ))}
              </details>
            </section>
          )}
          {v.samples > 0 && (
            <section className="panel">
              <div className="section-title">
                <h2>{l("curves")}</h2>
                <select
                  aria-label={l("curves")}
                  value={metric}
                  onChange={(e) => show(e.target.value)}
                >
                  {Object.keys(v.medians).map((k) => (
                    <option key={k} value={k}>
                      {l(k)}
                    </option>
                  ))}
                </select>
              </div>
              <p>
                {l("current")} {format(metric, v.latest?.[metric])} ·{" "}
                {l("median")} {format(metric, v.medians[metric])} ·{" "}
                {v.valid[metric]} / {v.samples}
              </p>
              {v.valid[metric] ? (
                <Trend v={v} k={metric} label={l(metric)} />
              ) : (
                <p>—</p>
              )}
              <div className="section-title meta">
                <span>{date(v.first)}</span>
                <span>{date(v.last)}</span>
              </div>
              <p>
                {l("baseline")} · {v.baseline.n} ·{" "}
                {v.baseline.limit_ms == null
                  ? l("few")
                  : l("median") +
                    " " +
                    format("ms", v.baseline.median_ms) +
                    " / " +
                    format("ms", v.baseline.limit_ms)}
              </p>
              <details>
                <summary>{l("compare")}</summary>
                <table>
                  <thead>
                    <tr>
                      <th>{l("window")}</th>
                      <th>{l("samples")}</th>
                      <th>CPU</th>
                      <th>RAM</th>
                      <th>RTT</th>
                      <th>HTTP</th>
                    </tr>
                  </thead>
                  <tbody>
                    {v.comparison.map((r, i) => (
                      <tr key={i}>
                        <td>{l(["before", "during", "after"][i])}</td>
                        <td>{r.samples}</td>
                        {["cpu", "available_memory", "rtt", "elapsed_ms"].map(
                          (k) => (
                            <td key={k}>{format(k, r[k])}</td>
                          ),
                        )}
                      </tr>
                    ))}
                  </tbody>
                </table>
              </details>
              <details>
                <summary>
                  {l("anomalies")} · {v.anomaly_count} / {l("gaps")} ·{" "}
                  {v.gap_count}
                </summary>
                {v.anomalies.map((a, i) => (
                  <p key={i}>
                    <button
                      onClick={() =>
                        range(
                          "&start=" + a.first + "&end=" + (a.last + s.cadence),
                        )
                      }
                    >
                      {date(a.first)} – {date(a.last)}
                    </button>{" "}
                    {a.issues.map(l).join(" · ")} × {a.count}
                  </p>
                ))}
                {v.gaps.map(([a, b], i) => (
                  <p key={i}>
                    {l("gap")} · {date(a)} – {date(b)}
                  </p>
                ))}
                {v.events.map(([a, k], i) => (
                  <p key={i}>
                    {date(a)} · {l(k)}
                  </p>
                ))}
              </details>
              <details>
                <summary>{l("evidence")}</summary>
                <table>
                  <thead>
                    <tr>
                      <th>{l("curves")}</th>
                      <th>{l("current")}</th>
                      <th>{l("median")}</th>
                      <th>{l("samples")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {Object.keys(v.medians).map((k) => (
                      <tr key={k}>
                        <td>{l(k)}</td>
                        <td>{format(k, v.latest?.[k])}</td>
                        <td>{format(k, v.medians[k])}</td>
                        <td>
                          {v.valid[k]} / {v.samples}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <h3>{l("interfaces")}</h3>
                {v.latest?.interfaces.map((n) => (
                  <p key={n.index}>
                    #{n.index} · {l(n.up ? "up" : "down")} · ↓{" "}
                    {format("rx", n.rx_rate)} / ↑ {format("tx", n.tx_rate)} ·{" "}
                    {format("link", n.rx_link == null ? null : n.rx_link / 1e6)}{" "}
                    /{" "}
                    {format("link", n.tx_link == null ? null : n.tx_link / 1e6)}{" "}
                    · {l("errors")} {n.rx_errors} / {n.tx_errors}
                  </p>
                ))}
                <pre>{JSON.stringify(v.latest, null, 2)}</pre>
              </details>
            </section>
          )}
          {v.reportId && (
            <NetworkProductAdvice
              key={v.reportId + lang}
              id={v.reportId}
              desktop
              lang={lang}
              translate={t}
            />
          )}
        </>
      )}
      {!reports&&<section className="panel">
        <p>
          {l("storage")} · {((data?.size ?? 0) / 1048576).toFixed(2)} MiB
        </p>
        <button
          disabled={busy || data?.running || !s}
          onClick={() => {
            if (window.confirm(l("sure")))
              action("monitorClear", "delete-series");
          }}
        >
          {l("clear")}
        </button>
      </section>}
    </div>
  );
}
