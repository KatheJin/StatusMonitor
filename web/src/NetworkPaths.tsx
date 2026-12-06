import { numeric } from "./model";

export const pathWords: Record<string, [string, string, string]> = {
  choose_path: ["检测路径", "診断経路", "Test path"],
  standard: ["原有分阶段检测", "標準の段階別診断", "Standard staged test"],
  inspect: [
    "仅读取本机配置",
    "端末設定の読み取りのみ",
    "Inspect settings only",
  ],
  system: [
    "系统路由（应用直连）",
    "OS 経路（アプリは直接接続）",
    "OS route (no application proxy)",
  ],
  http: ["HTTP 代理隧道", "HTTP プロキシトンネル", "HTTP proxy tunnel"],
  socks5h: [
    "SOCKS5（代理解析）",
    "SOCKS5（プロキシ側で名前解決）",
    "SOCKS5 (proxy-side DNS)",
  ],
  compare: ["对照已授权路径", "許可済み経路を比較", "Compare approved paths"],
  pathLab: [
    "仅访问本机自建测试服务。代理为临时实验代理。",
    "端末内の試験サービスと一時プロキシを使います。",
    "Uses an owned local service and temporary lab proxies.",
  ],
  pathLive: [
    "单次公网路径检测",
    "外部経路の単発診断",
    "One-time internet path test",
  ],
  pathLiveScope: [
    "每条所选路径分别向 one.one.one.one 和 dns.google 各发一次 HTTPS HEAD。无网关 Echo，失败不重试。",
    "選択した経路ごとに one.one.one.one と dns.google へ HTTPS HEAD を各1回送ります。ゲートウェイの Echo と再試行は行いません。",
    "One HTTPS HEAD per selected path to each of one.one.one.one and dns.google. No gateway Echo or retry.",
  ],
  system_hint: [
    "直连使用系统路由，应用代理和 PAC 不参与。VPN 的影响取决于系统策略。",
    "アプリのプロキシや PAC を使わず OS の経路で接続します。VPN の適用は OS ポリシーに依存します。",
    "Connects over the OS route without an application proxy or PAC. VPN policy may still apply.",
  ],
  proxy_hint: [
    "只连接所选本机代理，由代理处理目标名称；失败后结束该路径。",
    "選択したローカルプロキシに接続し、接続先の名前解決を委任します。失敗時はその経路で終了します。",
    "Connects only to the selected local proxy and delegates the target name. A failure ends that path.",
  ],
  recorded_path: [
    "本报告的检测范围",
    "この記録の診断範囲",
    "Scope of this saved report",
  ],
  environment: ["连接环境", "接続環境", "Connection environment"],
  system_proxy: ["系统手动代理", "OS の手動プロキシ", "System manual proxy"],
  pac: ["PAC 配置", "PAC 設定", "PAC configured"],
  auto_detect: ["自动发现设置", "自動検出設定", "Auto-detect configured"],
  winhttp: ["WinHTTP 默认设置", "WinHTTP の既定設定", "WinHTTP default"],
  direct: ["直连", "直接接続", "Direct"],
  configured: ["已配置", "設定あり", "Configured"],
  automatic: ["自动", "自動", "Automatic"],
  yes_flag: ["是", "はい", "Yes"],
  no_flag: ["否", "いいえ", "No"],
  unknown_flag: ["未知", "不明", "Unknown"],
  vpn_profiles: [
    "已连接 Windows VPN 配置数",
    "接続中の Windows VPN プロファイル数",
    "Connected Windows VPN profiles",
  ],
  vpn_adapters: [
    "可能的隧道接口（索引 / 链路状态）",
    "トンネル候補（番号 / リンク状態）",
    "Possible tunnel interfaces (index / link state)",
  ],
  none_found: ["未识别到", "検出なし", "None identified"],
  env_limit: [
    "配置和链路状态不能确认浏览器的实际出口。",
    "設定やリンク状態だけではブラウザーの出口を特定できません。",
    "Settings and link state cannot establish the browser's actual egress.",
  ],
  fixture: ["本机测试服务", "端末内試験サービス", "Local test service"],
  literal: [
    "数字地址，无名称查询",
    "数値アドレス・名前照会なし",
    "Numeric address; no lookup",
  ],
  delegated: [
    "名称交由代理处理，解析耗时未知",
    "名前解決はプロキシに委任、所要時間は不明",
    "Target name delegated; resolver time unknown",
  ],
  delegation_unconfirmed: [
    "计划由代理处理名称，未确认完成",
    "名前はプロキシに委任する設定、完了は未確認",
    "Proxy-side resolution requested; completion unconfirmed",
  ],
  proxy_connect_failed: [
    "本机代理连接失败",
    "ローカルプロキシへの接続失敗",
    "Connection to local proxy failed",
  ],
  proxy_rejected: [
    "代理拒绝建立隧道",
    "プロキシがトンネルを拒否",
    "Proxy refused the tunnel",
  ],
  proxy_negotiation_failed: [
    "代理协商失败",
    "プロキシのネゴシエーション失敗",
    "Proxy negotiation failed",
  ],
  peer_unverified: [
    "无法核实代理对端",
    "プロキシ接続先を確認できません",
    "Proxy peer unverified",
  ],
  peer_ok: [
    "已核实连接对端为指定代理",
    "接続相手が指定プロキシと一致",
    "Connected peer matched the selected proxy",
  ],
  path_responded: [
    "所测路径收到了成功或重定向响应。",
    "測定経路で成功またはリダイレクト応答を確認しました。",
    "The tested paths received a success or redirect response.",
  ],
  path_issue: [
    "所测路径未获得成功响应，请查看失败阶段。",
    "測定経路で成功応答を得られませんでした。該当段階を確認してください。",
    "The tested paths lacked a successful response. Inspect the observed stage.",
  ],
  paths_differ: [
    "同一目标在不同路径上的结果不同，原因仍待核实。",
    "同じ接続先でも経路により結果が異なりました。原因は未確定です。",
    "Paths to the same target gave different results. The cause remains open.",
  ],
  gateway_all: [
    "本次网关探测全部收到应答，公网状态仍未知。",
    "今回のゲートウェイ試験は全て応答しました。外部接続は未確認です。",
    "The gateway answered every echo in this run. Internet reachability is unknown.",
  ],
  gateway_some: [
    "网关仅回应了部分探测，当前样本不足以判断持续丢包。",
    "ゲートウェイは一部の Echo に応答しました。継続的な損失は判定できません。",
    "The gateway answered some echoes. This short sample cannot establish persistent loss.",
  ],
  gateway_unknown: [
    "缺少完整的网关探测证据，公网状态仍未知。",
    "ゲートウェイの観測が不十分で、外部接続も未確認です。",
    "Gateway evidence is incomplete. Internet reachability is unknown.",
  ],
  gateway_unreachable: [
    "网关探测收到了不可达状态，公网连通性仍待核实。",
    "ゲートウェイ試験で到達不能が返りました。外部接続は未確認です。",
    "The gateway test received an unreachable status. Internet reachability is unknown.",
  ],
};

type T = (k: string) => string;
export type PathEvidence = {
  system_proxy?: boolean | null;
  pac?: boolean | null;
  auto_detect?: boolean | null;
  winhttp?: string | null;
  connected_profiles?: number | null;
  vpn_adapters?: { index: number; up: boolean }[] | null;
  route?: { gateway?: string; interface_index?: number };
  samples?: {
    target: string;
    outcome: string;
    status: number | null;
    quality: string;
    proxy_peer: boolean | null;
    timings: { elapsed_ms?: number | null };
    dns: { outcome: string; elapsed_ms: number | null };
  }[];
};

export function PathDetails({
  stage,
  r,
  t,
}: {
  stage: string;
  r: PathEvidence;
  t: T;
}) {
  if (stage === "environment") {
    const flag = (v: boolean | null | undefined) =>
      t(v == null ? "unknown_flag" : v ? "yes_flag" : "no_flag");
    return (
      <>
        {(["system_proxy", "pac", "auto_detect"] as const).map((k) => (
          <span key={k}>
            {t(k)} <b>{flag(r[k])}</b>
          </span>
        ))}
        <span>
          {t("winhttp")} <b>{t(r.winhttp ?? "unknown_flag")}</b>
        </span>
        <span>
          {t("route")}{" "}
          <b>
            {r.route?.gateway ?? "—"} · {r.route?.interface_index ?? "—"}
          </b>
        </span>
        <span>
          {t("vpn_profiles")} <b>{r.connected_profiles ?? "—"}</b>
        </span>
        <span>
          {t("vpn_adapters")}{" "}
          <b>
            {r.vpn_adapters
              ?.map((a) => a.index + " / " + t(a.up ? "up" : "down"))
              .join(", ") || t(r.vpn_adapters ? "none_found" : "unknown_flag")}
          </b>
        </span>
        <span>{t("env_limit")}</span>
      </>
    );
  }
  return (
    <>
      {r.samples?.map((s) => (
        <span key={s.target}>
          <b>{s.target === "fixture" ? t("fixture") : s.target}</b> ·{" "}
          {t(s.outcome)} {s.status ?? ""} · {t("elapsed_ms")}{" "}
          {numeric(s.timings.elapsed_ms)} ms · DNS: {t(s.dns.outcome)}{" "}
          {s.dns.elapsed_ms != null && numeric(s.dns.elapsed_ms) + " ms"}{" "}
          {s.proxy_peer === true && " · " + t("peer_ok")}
        </span>
      ))}
    </>
  );
}
