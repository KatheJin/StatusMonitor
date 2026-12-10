import { useEffect, useRef, useState } from "react";
import {
  Check,
  CircleDot,
  CircleHelp,
  Clock3,
  History,
  Play,
  Route,
  ShieldCheck,
  TriangleAlert,
} from "lucide-react";
import { languages, tr, type Lang } from "./i18n";
import { numeric } from "./model";
import { PathDetails, pathWords, type PathEvidence } from "./NetworkPaths";
import { NetworkReference, referenceWords } from "./NetworkReference";
import { NetworkAssessment, assessmentWords, type Assessment } from "./NetworkAssessment";
import { NetworkAdvice } from "./NetworkAdvice";
import { NetworkProductAdvice } from "./NetworkProductAdvice";

export const networkWords: Record<string, [string, string, string]> = {
  modeSelect: ["选择本次检测", "今回の診断", "Choose a test"],
  consent: ["允许上述网络请求，仅本次有效", "上記の通信を今回のみ許可する", "Allow the network requests described above for this test only"],
  saveReport: ["导出报告", "レポートを書き出す", "Export report"],
  exportNote: ["报告包含本机网络地址与测量详情。", "レポートには端末のアドレスと測定内容が含まれます。", "The export includes local network addresses and measurement details."],
  ...pathWords,
  ...referenceWords,
  ...assessmentWords,
  localCheck: ["本机连接检测", "端末の接続診断", "Local connection test"],
  readOnly: ["只读检查", "設定の読み取り", "Read-only inspection"],
  activeTest: ["主动检测", "通信を伴う試験", "Active test"],
  completeStage: ["已取得观测", "観測済み", "Observation recorded"],
  reviewStage: ["发现异常", "異常を観測", "Issue observed"],
  unknownStage: ["证据有限", "観測が不十分", "Limited evidence"],
  untestedDns: ["使用本机数字地址，未测试 DNS", "数値アドレスのため DNS は未計測", "Local numeric addresses; DNS untested"],
  rawEvidence: ["原始测量记录", "生の測定記録", "Raw measurement record"],
  routeEnvironment: ["默认路由、VPN 与代理", "既定経路・VPN・プロキシ", "Default route, VPN and proxy"],
  linkConnected: ["已连接", "接続中", "Connected"],
  linkDisconnected: ["未连接", "未接続", "Disconnected"],
  lab: ["回环实验", "ループバック試験", "Loopback lab"],
  public: ["单次公网检测", "外部への単発診断", "Single internet test"],
  "vpn-once": ["VPN 单次检测", "VPN 経由の単発診断", "Single VPN test"],
  "vpn-onceScope": [
    "各通过系统解析一次 one.one.one.one 和 dns.google。仅在目的路由匹配指定隧道且可以绑定其源地址时发送 HTTPS HEAD；跳过网关 Echo。",
    "one.one.one.one と dns.google を各1回 OS で名前解決します。指定トンネルの経路と送信元を確認できた場合のみ HTTPS HEAD を送ります。ゲートウェイへの Echo は省略します。",
    "One OS lookup per host (one.one.one.one and dns.google). HTTPS HEAD requires the selected tunnel route and a verified source bind. Gateway echo is skipped.",
  ],
  vpn_no_echo: ["VPN 模式跳过网关 Echo", "VPN モードではゲートウェイ Echo を省略", "Gateway echo omitted in VPN mode"],
  vpn_not_ready: ["指定隧道未确认，未进行解析或 HTTPS 请求", "指定トンネルを確認できず、名前解決と HTTPS を省略", "Tunnel unconfirmed; DNS and HTTPS skipped"],
  tunnel_mismatch: ["与指定隧道不匹配，已跳过 HTTPS", "指定トンネルと一致せず HTTPS を省略", "Tunnel mismatch; HTTPS skipped"],
  route_unconfirmed: ["未确认所需路径", "必要な経路を確認できません", "Required path unconfirmed"],
  route_observed: ["已读取目的路由", "宛先経路を確認", "Destination route observed"],
  tunnel_matched: ["目的路由匹配指定隧道", "宛先経路と指定トンネルが一致", "Route matched the selected tunnel"],
  vpn_withheld: ["本轮有目标未发送 HTTPS；这些目标的可达性未知。", "HTTPS を省略した宛先があり、到達性は未確認です。", "HTTPS was withheld for one or more targets. Their reachability is unknown."],
  source_bind_failed: ["源地址绑定失败", "送信元アドレスのバインドに失敗", "Source address binding failed"],
  source_mismatch: ["连接源地址不匹配", "接続元アドレスの不一致", "Connection source mismatch"],
  routeBeforeHead: ["HTTPS 前的目的路由", "HTTPS 直前の宛先経路", "Destination route before HTTPS"],
  expectedTunnel: ["指定隧道接口", "指定トンネルのインターフェイス", "Expected tunnel interface"],
  peerPin: ["实际对端与解析地址", "接続先と名前解決結果", "Socket peer vs resolved address"],
  sourceBind: ["实际源地址与绑定地址", "接続元とバインド指定", "Socket source vs bound address"],
  matches: ["一致", "一致", "Match"],
  differs: ["不一致", "不一致", "Mismatch"],
  gatewayScope: [
    "向当前唯一的私网默认网关发最多 3 个 Echo；两个 HTTP 测试服务都位于本机。",
    "現在の一意なプライベートゲートウェイに最大3回 Echo を送り、HTTP は端末内の2つの試験先を使用します。",
    "Up to three echoes to the unique private default gateway. Both HTTP fixtures run on this device.",
  ],
  labScope: [
    "读取本机资源和默认路由，仅向回环地址发送 ICMP 和两次 HTTP HEAD。网关、系统 DNS 和公网 TLS 留待授权检测。",
    "端末の資源と既定経路を読み、ループバックのみで ICMP と2回の HTTP HEAD を試します。ゲートウェイ、システム DNS、外部 TLS は別途承認が必要です。",
    "Reads host counters and the default route. ICMP and two HTTP HEAD requests stay on loopback. Gateway, system DNS and public TLS require a separately approved run.",
  ],
  publicScope: [
    "向已识别的私网网关发最多 3 个 Echo，通过系统解析器分别查询 one.one.one.one 和 dns.google，各发一次 HTTPS HEAD /。此进程仅限一轮。",
    "特定したプライベートゲートウェイへ最大3回の Echo を送ります。システムで one.one.one.one と dns.google を名前解決し、各1回 HTTPS HEAD / を送信します。この起動につき1回限りです。",
    "Up to three echoes to the identified private gateway. Resolve one.one.one.one and dns.google through the OS, then one HTTPS HEAD / each. One run per launch.",
  ],
  run: ["开始检测", "診断を開始", "Start test"],
  running: ["检测中", "実行中", "Running"],
  wait: ["稍后可再次检测", "再実行までお待ちください", "Cooldown"],
  spent: ["本次授权已使用", "今回の許可は使用済み", "Run budget used"],
  history: ["检测历史", "診断履歴", "Test history"],
  empty: [
    "还没有检测记录。",
    "診断履歴はまだありません。",
    "No tests recorded yet.",
  ],
  progress: ["检测进度", "診断の進捗", "Test progress"],
  resources: ["设备资源", "端末の資源", "Device resources"],
  route: ["默认路由", "既定経路", "Default route"],
  icmp: ["Echo 应答", "Echo 応答", "Echo replies"],
  dns: ["名称解析", "名前解決", "Name resolution"],
  summary: ["结论", "まとめ", "Conclusion"],
  completed: ["已完成", "完了", "Completed"],
  interrupted: ["检测中断", "診断中断", "Interrupted"],
  incomplete: ["检测未完成", "一部未完了", "Incomplete"],
  pending: ["待检测", "待機中", "Pending"],
  details: ["测量值与证据", "測定値と観測記録", "Measurements and evidence"],
  next: ["建议核查", "次の確認", "Next check"],
  headline: ["一句话结论", "ひと言でまとめると", "In one sentence"],
  both_local: [
    "两个本机测试端点都已响应，公网状态仍未知。",
    "ローカルの試験先は両方とも応答しました。インターネットの状態は不明です。",
    "Both local fixtures responded. Internet reachability is still unknown.",
  ],
  both_responded: [
    "本次两个端点都返回了成功或重定向状态。",
    "今回の両接続先は成功またはリダイレクトを返しました。",
    "Both endpoints returned success or a redirect in this test.",
  ],
  different_results: [
    "一个端点已响应，另一个未取得成功结果，影响范围有待核实。",
    "一方は応答しましたが、他方の成功は確認できず、影響範囲は未確定です。",
    "One endpoint responded. The other lacks a successful result, so the affected scope remains open.",
  ],
  check_paths: [
    "检测记录了失败，请按端点和失败阶段排查。",
    "失敗を観測しました。接続先と失敗段階ごとに確認してください。",
    "A path failed in this test. Inspect the endpoint and stage involved.",
  ],
  insufficient: [
    "现有证据不足以确定网络状态。",
    "観測が足りず、ネットワーク状態を判断できません。",
    "There is insufficient evidence to determine network state.",
  ],
  advice_ok: [
    "若问题仍在，请比较故障发生时同一应用、位置和路径的记录。",
    "症状が続く場合は、発生時の同じアプリ・地点・経路の記録を照合してください。",
    "If symptoms persist, compare the affected application's path at the time of the symptom.",
  ],
  advice_dns: [
    "先核对该名称在同一观测位置的解析记录，再解释后续连接结果。",
    "後続の接続を判断する前に、同じ地点での名前解決記録を確認してください。",
    "Check resolver records for that name from the same vantage before interpreting downstream stages.",
  ],
  advice_path: [
    "对照两个端点的 TCP、TLS 和 HTTP 结果，并核对同时间的目标或代理日志。",
    "両接続先の TCP・TLS・HTTP を比較し、同時刻の接続先やプロキシの記録を確認してください。",
    "Compare TCP, TLS and HTTP for each endpoint with target or proxy records from the same time.",
  ],
  advice_missing: [
    "核对所选范围以及未测或缺失的阶段，再决定是否需要另行授权。",
    "試験範囲と未計測の段階を確認し、追加の許可が必要か判断してください。",
    "Review the test scope and missing stages before authorizing another observation.",
  ],
  error: [
    "无法完成操作，请刷新核对历史后再试。",
    "操作を完了できません。更新して履歴を確認してください。",
    "Operation unavailable. Refresh and check history before trying again.",
  ],
  not_tested: ["本模式未测试", "このモードは未計測", "Not tested in this mode"],
  unavailable: ["缺少证据", "観測なし", "Evidence unavailable"],
  interface: ["接口索引", "インターフェイス番号", "Interface index"],
  gateway: ["网关", "ゲートウェイ", "Gateway"],
  loopback: ["本机回环", "ループバック", "Loopback"],
  replies: ["应答 / 尝试", "応答 / 試行", "Replies / attempts"],
  loss: ["未获 Echo 应答", "Echo 応答なし", "Echo non-reply"],
  rtt: ["往返中位数", "往復時間の中央値", "Median RTT"],
  no_echo: [
    "未收到 Echo 应答。ICMP 可能被过滤，单凭此项无法判断断网。",
    "Echo の応答はありません。ICMP が制限される場合もあり、回線断とは断定できません。",
    "No echo reply. ICMP may be filtered; connectivity remains uncertain.",
  ],
  icmp_unreachable: [
    "收到明确的不可达状态。",
    "到達不能の状態が返りました。",
    "An explicit unreachable status was returned.",
  ],
  ambiguous: [
    "存在多条同优先级路由",
    "同じ優先度の経路が複数あります",
    "Multiple equally preferred routes",
  ],
  out_of_scope: ["超出测试范围", "試験範囲外", "Outside test scope"],
  resolved: ["已解析", "解決済み", "Resolved"],
  name_not_found: ["名称未找到", "名前が見つかりません", "Name not found"],
  resolver_failure: [
    "解析器未能完成查询",
    "リゾルバーの応答を確認できません",
    "Resolver failed",
  ],
  resolver_timeout: ["解析超时", "名前解決がタイムアウト", "Resolver timeout"],
  scope_mismatch: [
    "解析地址不在授权范围",
    "解決先が許可範囲外",
    "Resolved address outside approved scope",
  ],
  physical: ["物理接口", "物理インターフェイス", "Physical interface"],
};

type Row = { id: string; profile: string; started: string; state: string };
type HistoryData = {
  profile: string;
  expected_vpn_index?: number | null;
  items: Row[];
  stages: string[];
  choices?: string[];
  endpoints?: string[];
  available_after: number;
  spent: boolean;
  desktop_public_used?: boolean;
};
type Metric = { value: number | null; unit: string; quality: string };
type Sample = PathEvidence & {
  quality?: string;
  scope?: string;
  readings?: Record<string, Metric>;
  interfaces?: Record<string, { measurements: Record<string, Metric> }>;
  interface_index?: number;
  connection?: PathEvidence;
  gateway?: string;
  replies?: number;
  attempts?: number;
  echo_loss_pct?: number | null;
  median_rtt_ms?: number | null;
  unreachable?: number;
  targets?: Record<string, { outcome: string; elapsed_ms: number | null; resolved_ipv4?: string }>;
  route_check?: {resolved_ipv4: string; selected_index: number | null; result: string; checked_utc: string};
  peer_matches_pin?: boolean | null;
  source_matches_bind?: boolean | null;
  outcome?: string;
  target?: string;
  status?: number | null;
  timings?: Record<string, number | null>;
  code?: string;
  observed_utc: string;
};
type Run = Row & {
  assessment?: Assessment;
  vantage: string;
  evidence: Record<string, Sample>;
  stages?: string[];
};

function stageIcon(key: string, r?: Sample) {
  if (!r) return Clock3;
  if (r.samples?.some((s) => s.quality !== "observed")) return CircleHelp;
  if (r.samples?.some((s) => !["http_ok", "http_redirect"].includes(s.outcome)))
    return TriangleAlert;
  if (
    (r.outcome &&
      [
        "tcp_failure",
        "tls_failure",
        "http_status_error",
        "request_timeout",
        "dns_failure",
        "protocol_error",
      ].includes(r.outcome)) ||
    (key === "icmp" &&
      (r.unreachable || (r.replies === 0 && r.quality === "ok")))
  )
    return TriangleAlert;
  if (
    (r.quality && !["ok", "observed"].includes(r.quality)) ||
    (key === "dns" &&
      Object.values(r.targets ?? {}).some((v) => v.outcome !== "resolved"))
  )
    return CircleHelp;
  return Check;
}

async function request<T>(path: string, method = "GET", consent?: string): Promise<T> {
  const headers: Record<string, string> = {
    "X-Dashboard-Client": "dashboard-v1",
  };
  if (method === "POST") headers["X-Network-Action"] = "start-once";
  if (consent) headers["X-Status-Consent"] = consent;
  const res = await fetch("/api/dashboard/v1/network-" + path, {
    method,
    headers,
    cache: "no-store",
    signal: AbortSignal.timeout(5000),
  });
  if (!res.ok) throw new Error("request");
  return res.json();
}

export function NetworkDiagnostics({
  lang,
  tick,
  desktop = false,
}: {
  lang: Lang;
  tick: number;
  desktop?: boolean;
}) {
  const [desktopMode, setDesktopMode] = useState("lab");
  const [consent, consentToTest] = useState(false);
  const [history, setHistory] = useState<HistoryData>(),
    [run, setRun] = useState<Run>();
  const [selected, setSelected] = useState(""),
    [refresh, setRefresh] = useState(0);
  const [busy, setBusy] = useState(false),
    [error, setError] = useState(false),
    [clock, setClock] = useState(Date.now);
  const sending = useRef(false);
  const [choice, setChoice] = useState("");
  const choices = history?.choices ?? ["standard"];
  const path = choices.includes(choice)
    ? choice
    : choices.includes("standard")
      ? "standard"
      : "";
  const t = (key: string) =>
    networkWords[key]?.[languages.indexOf(lang)] ?? tr(lang, key);
  useEffect(() => {
    let alive = true;
    let timer: ReturnType<typeof setTimeout>;
    async function load() {
      try {
        const h = await request<HistoryData>("history");
        const id = selected || h.items[0]?.id;
        const result = id
          ? await request<Run>("run?id=" + encodeURIComponent(id))
          : undefined;
        if (!alive) return;
        setHistory(h);
        setRun(result);
        setClock(Date.now());
        setError(false);
        if (
          h.items[0]?.state === "running" ||
          (!h.spent && h.available_after * 1000 > Date.now())
        )
          timer = setTimeout(
            load,
            h.items[0]?.state === "running"
              ? 1500
              : Math.min(60000, h.available_after * 1000 - Date.now() + 100),
          );
      } catch {
        if (alive) setError(true);
      }
    }
    void load();
    return () => {
      alive = false;
      clearTimeout(timer);
    };
  }, [selected, refresh, tick]);
  async function start() {
    if (sending.current || (desktop && desktopMode !== "lab" && !consent)) return;
    sending.current = true;
    setBusy(true);
    setError(false);
    try {
      const result = await request<{ id: string }>(
        desktop ? "start?path=" + encodeURIComponent(desktopMode) : "start" +
          (path === "standard" ? "" : "?path=" + encodeURIComponent(path)),
        "POST",
        desktop && consent ? desktopMode : undefined,
      );
      setSelected(result.id);
      setRefresh((v) => v + 1);
    } catch {
      setError(true);
    } finally {
      consentToTest(false);
      sending.current = false;
      setBusy(false);
    }
  }
  const profile = desktop ? desktopMode : history?.profile;
  const mode =
    profile === "path-once"
      ? "pathLive"
      : profile === "internet-once"
        ? "public"
        : profile === "vpn-once" ? "vpn-once"
        : profile === "gateway"
          ? "gateway"
          : "lab";
  const active = history?.items[0]?.state === "running";
  const spent = history?.spent || (desktop && desktopMode === "internet-once" && history?.desktop_public_used);
  const wait = !!history && history.available_after * 1000 > clock;
  const e = run?.evidence ?? {},
    code = e.summary?.code ?? "insufficient";
  const stages = run?.stages ?? history?.stages ?? [];
  const pathRun = run?.profile.includes("/");
  const savedPath = pathRun ? run?.profile.split("/")[1].split("+") : [];
  const gw = e.icmp;
  const headline =
    run?.profile === "gateway"
      ? gw?.quality !== "ok" || !gw.attempts || gw.replies == null
        ? "gateway_unknown"
        : gw.replies === gw.attempts
          ? "gateway_all"
          : gw.replies
            ? "gateway_some"
            : gw.unreachable
              ? "gateway_unreachable"
              : "no_echo"
      : code === "both_responded" && run && !["internet-once","vpn-once"].includes(run.profile)
        ? "both_local"
        : code;
  const selectedKinds =
    path === "compare"
      ? choices.filter((k) => ["system", "http", "socks5h"].includes(k))
      : [path];
  const advice = Object.values(e.dns?.targets ?? {}).some((r) =>
    ["name_not_found", "resolver_failure", "resolver_timeout"].includes(
      r.outcome,
    ),
  )
    ? "advice_dns"
    : code === "both_responded"
      ? "advice_ok"
      : code === "insufficient" || code === "vpn_withheld"
        ? "advice_missing"
        : "advice_path";
  const metric = (m: Metric) => {
    if (m.value == null) return t(m.quality);
    if (m.unit === "B") return numeric(m.value / 2 ** 30, 2) + " GiB";
    if (m.unit === "B/s" && m.value >= 1024)
      return numeric(m.value / 1024, 1) + " KiB/s";
    return numeric(m.value) + " " + m.unit;
  };
  function detail(key: string, r: Sample) {
    if (key === "environment" || r.samples)
      return <PathDetails stage={key} r={r} t={t} />;
    if (key === "resources")
      return (
        <>
          {!Object.keys(r.readings ?? {}).length && t(r.quality ?? "missing")}
          {Object.entries(r.readings ?? {}).map(([k, m]) => (
            <span key={k}>
              {t(k)} <b>{metric(m)}</b>
            </span>
          ))}
          {Object.entries(r.interfaces ?? {}).map(([nic, i]) => (
            <span key={nic}>
              {t("physical")} <code>{nic}</code> ·{" "}
              {t("link_up")} {t(i.measurements.link_up?.quality !== "ok" ? "unknown"
                : i.measurements.link_up.value === 1 ? "linkConnected"
                : i.measurements.link_up.value === 0 ? "linkDisconnected" : "unknown")} ·{" "}
              {["rx", "tx"]
                .map(
                  (k) =>
                    t(k) +
                    " " +
                    (i.measurements[k] ? metric(i.measurements[k]) : "—"),
                )
                .join(" / ")}
            </span>
          ))}
        </>
      );
    if (key === "route")
      return <>
        {r.gateway ? <span>
          {t("interface")} {r.interface_index} · {t("gateway")}{" "}
          <b>{r.gateway}</b>
        </span> : t(r.quality ?? "missing")}
        {r.connection && <PathDetails stage="environment" r={{...r.connection, route:r}} t={t}/>}
      </>;
    if (key === "icmp" && r.scope === "vpn_no_echo") return <span>{t("vpn_no_echo")}</span>;
    if (key === "icmp")
      return (
        <>
          <span>
            {t(r.scope ?? "gateway")} · {t("replies")}{" "}
            <b>
              {r.replies ?? "—"} / {r.attempts ?? "—"}
            </b>
          </span>
          <span>
            {t("loss")} {numeric(r.echo_loss_pct)} % · {t("rtt")}{" "}
            {numeric(r.median_rtt_ms)} ms
          </span>
          {r.unreachable
            ? t("icmp_unreachable")
            : r.replies === 0
              ? t("no_echo")
              : t(r.quality ?? "missing")}
        </>
      );
    if (key === "dns")
      return Object.entries(r.targets ?? {}).map(([id, v]) => (
        <span key={id}>
          {t(id)} · {t(v.outcome)}{" "}
          {v.resolved_ipv4 && <code>{v.resolved_ipv4} · </code>}
          {v.elapsed_ms != null && numeric(v.elapsed_ms) + " ms"}
        </span>
      ));
    return (
      <>
        <span>
          {t(r.target ?? key)} ·{" "}
          <b>
            {t(r.outcome ?? "missing")} {r.status ?? ""}
          </b>
        </span>
        {r.route_check && <span>{t("routeBeforeHead")} · <code>{r.route_check.resolved_ipv4}</code>
          {" · "}{t("interface")} {r.route_check.selected_index ?? "—"} · {t(r.route_check.result)} · {r.route_check.checked_utc}</span>}
        {([["peerPin", r.peer_matches_pin], ["sourceBind", r.source_matches_bind]] as const).map(([label, match]) =>
          match !== undefined && <span key={label}>{t(label)} · {t(match === null ? "unknownStage" : match ? "matches" : "differs")}</span>)}
        {Object.entries(r.timings ?? {}).map(([k, v]) => (
          <span key={k}>
            {t(k)} <b>{numeric(v)} ms</b>
          </span>
        ))}
      </>
    );
  }
  return (
    <section className="net-console">
      <div className="net-launch">
        <div>
          <Route size={21} />
          <strong>{t("localCheck")}</strong>
          {desktop && <label className="desktop-mode">{t("modeSelect")} <select value={desktopMode} disabled={busy || active}
            onChange={event => { setDesktopMode(event.target.value); consentToTest(false); }}>
            {["lab", "gateway", "internet-once"].map(m => <option key={m} value={m}>{t(m === "internet-once" ? "public" : m)}</option>)}
          </select></label>}
          {history && <small className="net-profile">{t(mode)}</small>}
          {mode === "vpn-once" && <small>{t("expectedTunnel")} {history?.expected_vpn_index ?? "—"}</small>}
          {history &&
            choices.length > 0 &&
            (choices.length > 1 || !choices.includes("standard")) && (
              <label className="net-path-choice">
                {t("choose_path")}{" "}
                <select
                  value={path}
                  onChange={(ev) => setChoice(ev.target.value)}
                >
                  {!choices.includes("standard") && <option value="">—</option>}
                  {choices.map((k) => (
                    <option key={k} value={k}>
                      {t(k)}
                    </option>
                  ))}
                </select>
              </label>
            )}
          {history && path && (
            <p>
              <b>{t(path === "inspect" ? "readOnly" : "activeTest")} · </b>
              {path === "inspect"
                ? t("env_limit")
                : t(
                    mode === "lab" && path !== "standard"
                      ? "pathLab"
                      : mode + "Scope",
                  )}
            </p>
          )}
          {desktop && desktopMode !== "lab" && <label><input type="checkbox" checked={consent}
            onChange={event => consentToTest(event.target.checked)} /> {t("consent")}</label>}
          {path && path !== "standard" && path !== "inspect" && (
            <>
              {selectedKinds.includes("system") && <p>{t("system_hint")}</p>}
              {selectedKinds.some((k) => k === "http" || k === "socks5h") && (
                <p>{t("proxy_hint")}</p>
              )}
              {path === "compare" && <p>{selectedKinds.map(t).join(" · ")}</p>}
              {history?.endpoints
                ?.filter((p) => selectedKinds.includes(p.split(":")[0]))
                .map((p) => (
                  <code key={p}>{p} </code>
                ))}
            </>
          )}
        </div>
        <button
          className="net-primary"
          disabled={
            !history || !path || busy || active || wait || spent || (desktop && desktopMode !== "lab" && !consent)
          }
          onClick={start}
        >
          <Play size={16} />
          {t(
            active || busy
              ? "running"
                : spent
                ? "spent"
                : wait
                  ? "wait"
                  : "run",
          )}
        </button>
      </div>
      {error && <p role="alert">{t("error")}</p>}
      <div className="net-history">
        <label>
          <History size={16} />
          {t("history")}{" "}
          <select
            value={run?.id ?? ""}
            onChange={(ev) => setSelected(ev.target.value)}
          >
            {!history?.items.length && <option value="">—</option>}
            {history?.items.map((r) => (
              <option key={r.id} value={r.id}>
                {r.started.slice(0, 19).replace("T", " ")} UTC · {t(r.state)}
              </option>
            ))}
          </select>
        </label>
      </div>
      {!run ? (
        <p>{t(history ? "empty" : "loading")}</p>
      ) : (
        <>
          <h2>
            {t("progress")}{" "}
            <small>
              {Object.keys(e).length} / {stages.length} · {t(run.state)}
            </small>
          </h2>
          <p>
            {t("recorded_path")} ·{" "}
            {t(
              run.profile.startsWith("path-once/")
                ? "pathLive"
                : run.profile === "internet-once"
                  ? "public"
                  : run.profile.split("/")[0],
            )}{" "}
            {savedPath?.map(t).join(" · ")}
          </p>
          {run.assessment && <NetworkAssessment a={run.assessment} t={t}/>}
          {run.state !== "running" && !run.assessment && (
            <div className="net-verdict" role="status">
              <h3><ShieldCheck size={16}/>{t("headline")}</h3>
              <p>{t(headline)}</p>
              <h3><CircleDot size={16}/>{t("next")}</h3>
              <p>{t(pathRun
                ? code === "env_limit" ? "env_limit" : code === "path_responded"
                  ? "advice_ok" : code === "insufficient" ? "advice_missing" : "advice_path"
                : advice)}</p>
            </div>
          )}
        </>
      )}
      <NetworkReference t={t} tick={tick}/>
      {run && (
        <>
          {run.assessment && <NetworkAdvice key={run.id} id={run.id} lang={lang} translate={t}/>}
          {run.assessment && <NetworkProductAdvice desktop={desktop} key={run.id+"-product"} id={run.id} lang={lang} translate={t}/>}
          <ol className="net-stages">
            {stages
              .filter((k) => k !== "summary")
              .map((k) => {
                const Icon = stageIcon(k, e[k]);
                const dns = Object.values(e[k]?.targets ?? {});
                const state = !e[k] ? (run.state === "running" ? "pending" : "missing")
                  : k === "icmp" && e[k].scope === "vpn_no_echo" ? "vpn_no_echo"
                  : k === "dns" && dns.length > 0 && dns.every(v=>v.outcome === "not_tested") ? "untestedDns"
                  : e[k].outcome ? e[k].outcome
                  : Icon === TriangleAlert ? "reviewStage" : Icon === Check ? "completeStage" : "unknownStage";
                return (
                  <li key={k}>
                    <Icon size={16} />
                    <details>
                      <summary><b>{t(k === "route" && e[k]?.connection ? "routeEnvironment" : k)}</b><span>{t(state)} {e[k]?.status}</span></summary>
                      <div className="net-values">
                        {e[k]
                          ? detail(k, e[k])
                          : t(run.state === "running" ? "pending" : "missing")}
                      </div>
                    </details>
                  </li>
                );
              })}
          </ol>
          <details>
            <summary>{t("rawEvidence")}</summary>
            <pre>{JSON.stringify(run, null, 2)}</pre>
          </details>
          {desktop && run.state !== "running" && <div className="desktop-export"><p>{t("exportNote")}</p>
            <button onClick={() => (window as Window & {chrome?: {webview?: {postMessage: (value: string) => void}}})
              .chrome?.webview?.postMessage(JSON.stringify(run, null, 2))}>{t("saveReport")}</button></div>}
        </>
      )}
    </section>
  );
}
