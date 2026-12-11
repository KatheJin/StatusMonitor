import { useEffect, useState } from "react";
import {
  Globe2,
  Server,
  Laptop,
  Plus,
  Pencil,
  Trash2,
  Radio,
} from "lucide-react";
import { native, type Report } from "./desktopData";
import type { Lang } from "./i18n";

const words: Record<string, [string, string, string]> = {
  website: ["目标网站", "対象サイト", "Website"],
  node: ["远程节点", "リモートノード", "Remote node"],
  none: ["选择远程节点","リモートノードを選択","Select a remote node"],
  noNode: ["先在设置中添加节点。仅检查本机网站时，请打开「网络检测」。","先に設定でノードを追加してください。この端末だけでサイトを確認する場合は「ネットワーク検査」を開いてください。","Add a node in Settings. For a website check on this computer alone, open Network tests."],
  local_dns: ["正在本机解析域名","この端末で名前解決中","Resolving the website on this computer"],
  local_transfer: ["正在向已验证的地址建立 HTTPS 连接","確認済みアドレスへ HTTPS 接続中","Connecting to the verified address over HTTPS"],
  local_incomplete: ["本机检测未取得完整测量结果。请查看各阶段。","端末側の測定が完了しませんでした。各段階を確認してください。","The local check has incomplete measurements. Review the stages below."],
  run: ["开始网站检测", "サイトを検査", "Test website"],
  consent: [
    "允许本次从本机及所选节点向该网站发送 DNS 查询和 HTTPS HEAD 请求。",
    "この端末と選択したノードから、このサイトへの DNS 照会と HTTPS HEAD を今回のみ許可します。",
    "Allow one DNS lookup and HTTPS HEAD from this PC and the selected node.",
  ],
  manage: ["管理节点", "ノードの管理", "Manage nodes"],
  label: ["节点名称", "表示名", "Node name"],
  address: [
    "节点公网 IPv4 地址",
    "ノードの公開 IPv4 アドレス",
    "Node public IPv4 address",
  ],
  login: ["SSH 用户名", "SSH ユーザー名", "SSH user"],
  key: [
    "Ed25519 主机公钥（Base64）",
    "Ed25519 ホスト公開鍵（Base64）",
    "Ed25519 public host key (Base64)",
  ],
  region: ["区域", "リージョン", "Region"],
  profile: ["本机 AWS 配置名称", "AWS プロファイル名", "Local AWS profile"],
  instance: ["实例 ID", "インスタンス ID", "Instance ID"],
  version: ["文档版本", "ドキュメントのバージョン", "Document version"],
  hash: ["文档 SHA-256", "ドキュメントの SHA-256", "Document SHA-256"],
  alias: ["策略中的网站别名", "ポリシーのサイト名", "Policy target alias"],
  save: ["保存节点", "保存", "Save node"],
  add: ["新增节点", "新規ノード", "New node"],
  edit: ["编辑", "編集", "Edit"],
  remove: ["删除节点", "削除", "Remove node"],
  confirm: [
    "删除此节点配置？已保存的检测报告会保留。",
    "設定を削除しますか？保存済みの結果は残ります。",
    "Remove this node configuration? Saved reports are kept.",
  ],
  connection: ["测试连接", "接続を確認", "Test connection"],
  connected: [
    "已验证节点身份",
    "ノードの認証を確認しました",
    "Node identity verified",
  ],
  document: [
    "已验证 SSM 文档，实际运行时确认节点在线状态。",
    "SSM 文書を確認しました。ノードへの到達性は検査時に確認します。",
    "SSM document verified. Node reachability is checked during a test.",
  ],
  failed: [
    "操作未完成。请检查网址、节点设置、密钥和检测间隔。",
    "処理できませんでした。URL、ノード設定、鍵、検査間隔を確認してください。",
    "Check the website, node settings, key and cooldown, then try again.",
  ],
  clock: [
    "时钟验证（可选）",
    "時刻検証（任意）",
    "Clock verification (optional)",
  ],
  bound: [
    "本次已独立核实的本机 UTC 最大误差（毫秒）；未知请留空",
    "独立に確認した端末の UTC 最大誤差（ms）。不明なら空欄",
    "Independently verified local UTC error bound (ms). Leave blank if unknown.",
  ],
  progress: ["检测进度", "進行状況", "Progress"],
  connecting: ["正在连接节点", "ノードに接続中", "Connecting to node"],
  measuring: ["正在测量", "測定中", "Measuring"],
  waiting_remote: [
    "等待远程回执",
    "リモートの応答待ち",
    "Waiting for remote result",
  ],
  finishing: ["正在保存", "保存中", "Saving"],
  local: ["本机检测结果", "この端末の結果", "Local result"],
  remote: ["远程检测结果", "リモート検査結果", "Remote result"],
  local_only: [
    "本次仅检测本机路径。",
    "今回は端末側のみ検査しました。",
    "Only the local path was requested.",
  ],
  node_unavailable: [
    "节点不可用。请检查网络、认证和节点配置。",
    "ノードに接続できません。通信と認証設定を確認してください。",
    "Node unavailable. Check reachability and authentication.",
  ],
  target_not_approved: [
    "远程节点未批准此网址，请核对节点上的目标清单。",
    "このサイトは許可リストにありません。ノードの設定を確認してください。",
    "The node has not approved this URL. Check its target catalog.",
  ],
  receipt_unconfirmed: [
    "远程执行结果未经确认。请核对节点记录。",
    "リモート実行結果を確認できません。ノードの記録を確認してください。",
    "Remote outcome unconfirmed. Check the node ledger.",
  ],
  both_responded: [
    "两个地点均收到 HTTP 响应。",
    "両地点で HTTP 応答を確認しました。",
    "Both locations received an HTTP response.",
  ],
  same_observed_failure: [
    "两个地点出现相同症状。请检查目标服务及共同依赖。",
    "両地点で同じ症状です。対象サービスと共通の依存先を確認してください。",
    "Both locations saw the same symptom. Check the service and its shared dependencies.",
  ],
  different_observations: [
    "两个地点的结果不同。请从结果首次不同的阶段开始排查。",
    "結果が異なります。最初に違いが出た段階から確認してください。",
    "Results differ. Start with the first stage that differs.",
  ],
  clock_unverified: [
    "时钟误差未知，请分别查看两端结果。",
    "時計の誤差が不明です。両地点の結果を個別に確認してください。",
    "Clock error is unknown. Review the two observations separately.",
  ],
  time_unaligned: [
    "两个观测时间无法对齐，请分别查看。",
    "測定時刻が揃っていません。個別に確認してください。",
    "Observation times do not align. Review each side separately.",
  ],
  insufficient_evidence: [
    "测量证据不足，根因未知。",
    "測定情報が不足しており、原因は不明です。",
    "Evidence is incomplete. The cause is unknown.",
  ],
  missing_observer: [
    "仅取得一端结果。请检查缺少结果的一端并重新授权检测。",
    "片側の結果のみです。もう一方の状態を確認し、再度許可して検査してください。",
    "Only one observation is available. Check the missing side before authorizing another test.",
  ],
  adviceDns: [
    "域名未解析成功。请核对网址，并检查本机 DNS 设置。",
    "名前を解決できませんでした。URL と端末の DNS 設定を確認してください。",
    "The name did not resolve. Check the website spelling and this computer’s DNS settings.",
  ],
  timingScale: [
    "两端的耗时条使用相同刻度（毫秒）。",
    "両地点の時間を同じ目盛り（ms）で表示します。",
    "Timing bars use the same scale in milliseconds for both locations.",
  ],
  noResult: ["未取得测量结果", "測定結果なし", "No measurement"],
  time: ["测量时间", "測定時刻", "Measured interval"],
  cancel: ["取消", "キャンセル", "Cancel"],
  type: ["连接方式", "接続方式", "Connection type"],
  history: ["本次报告", "選択したレポート", "Selected report"],
};
type NodeConfig = {
  id: string;
  label: string;
  kind: "ssh" | "ssm";
  [k: string]: string;
};
type Receipt = {
  sample: {
    started: string;
    ended: string;
    status: number | null;
    outcome: string;
    timings: Record<string, number | null>;
    dns: { outcome: string; elapsed_ms: number | null };
  };
};
type Pair = {
  url: string;
  node?: string;
  status: string;
  progress?: string;
  local?: Receipt;
  remote?: Receipt;
  comparison?: { comparison: string };
};
const localize = (lang: Lang, key: string, fallback: (k: string) => string) =>
  words[key]?.[lang === "zh-CN" ? 0 : lang === "ja-JP" ? 1 : 2] ??
  fallback(key);
const empty = (kind: "ssh" | "ssm"): NodeConfig =>
  kind === "ssh"
    ? { id: "", label: "", kind, address: "", login: "", key: "" }
    : {
        id: "",
        label: "",
        kind,
        region: "",
        profile: "",
        instance: "",
        version: "",
        hash: "",
        alias: "",
      };

function phases(
  sample: Receipt["sample"],
  w: (key: string) => string,
): [string, string, number | null][] {
  return [
    ["DNS", w(sample.dns.outcome), sample.dns.elapsed_ms],
    ["TCP", "", sample.timings.tcp_ms],
    ["TLS", "", sample.timings.tls_ms],
    ["HTTP", sample.status?.toString() ?? "", sample.timings.first_byte_ms],
  ];
}

export function PairResults({
  report,
  lang,
  t,
}: {
  report?: Report;
  lang: Lang;
  t: (k: string) => string;
}) {
  const row = report?.evidence.comparison as unknown as Pair | undefined;
  if (!row || !row.url) return null;
  const w = (k: string) => localize(lang, k, t);
  const verdict =
    row.status === "received" ? row.comparison?.comparison :
    row.status === "local_only" && !row.local?.sample.status ? "local_incomplete" : row.status;
  const durations = [row.local, row.remote].flatMap((r) =>
    r ? phases(r.sample, w).map((p) => p[2] ?? 0) : [],
  );
  const scale = Math.max(1, ...durations);
  return (
    <section className="panel pair-result" aria-live="polite">
      <h2>{w("history")}</h2>
      <p className="site-title">{row.url}</p>
      {row.progress !== "finished" && report?.state === "running" ? (
        <p role="status">{w(row.progress ?? row.status)}</p>
      ) : (
        <p>{w(verdict ?? "insufficient_evidence")}</p>
      )}
      {row.status === "local_only" &&
        row.local &&
        ["resolver_timeout", "resolver_failure", "name_not_found"].includes(
          row.local.sample.dns.outcome,
        ) && <p>{w("adviceDns")}</p>}
      {row.local?.sample.dns.outcome === "unavailable" && <p>{t("dnsWorkerHint")}</p>}
      {durations.some((n) => n > 0) && <small>{w("timingScale")}</small>}
      <div className="pair-columns">
        {(row.node ? (["local", "remote"] as const) : (["local"] as const)).map((side) => {
          const s = row[side]?.sample;
          return (
            <section key={side}>
              <h3>
                {side === "local" ? <Laptop size={17} /> : <Server size={17} />}{" "}
                {w(side)}
              </h3>
              {side === "remote" && row.node && <p>{row.node}</p>}
              {s ? (
                <>
                  <p>
                    {w("time")} ·{" "}
                    <time>{new Date(s.started).toLocaleString(lang)}</time> –{" "}
                    <time>{new Date(s.ended).toLocaleTimeString(lang)}</time>
                  </p>
                  <dl className="phase-list">
                    {phases(s, w).map(([k, v, n]) => (
                      <div key={String(k)}>
                        <dt>{k}</dt>
                        <dd>
                          {v}{" "}
                          {typeof n === "number"
                            ? n.toFixed(1) + " ms"
                            : !v
                              ? w("noResult")
                              : ""}
                          {typeof n === "number" && (
                            <meter
                              aria-hidden="true"
                              min={0}
                              max={scale}
                              value={n}
                            />
                          )}
                        </dd>
                      </div>
                    ))}
                  </dl>
                  <small>{w(s.outcome)}</small>
                </>
              ) : (
                <p>{w("noResult")}</p>
              )}
            </section>
          );
        })}
      </div>
    </section>
  );
}

export function RemoteTests({
  lang,
  t,
  report,
  cooldown,
  started, settings = false, openSettings,
}: {
  settings?: boolean;
  openSettings?: () => void;
  lang: Lang;
  t: (k: string) => string;
  report?: Report;
  cooldown: number;
  started: (id: string) => void;
}) {
  const w = (k: string) => localize(lang, k, t);
  const [nodes, setNodes] = useState<NodeConfig[]>([]),
    [node, pick] = useState(""),
    [draft, edit] = useState<NodeConfig | null>(null);
  const [url, website] = useState(""),
    [grant, approve] = useState(false),
    [busy, working] = useState(false),
    [message, notify] = useState(""),
    [bound, setBound] = useState("");
  useEffect(() => {
    let active = true;
    native("listNodes", lang)
      .then((r) => {
        if (active) setNodes(r.nodes ?? []);
      })
      .catch(() => {
        if (active) notify("failed");
      });
    return () => {
      active = false;
    };
  }, [lang]);
  async function act(action: string, value: unknown) {
    if (busy) return;
    working(true);
    notify("");
    try {
      const r = await native(action, lang, JSON.stringify(value));
      if (r.nodes) {
        setNodes(r.nodes);
        edit(null);
        if (action === "deleteNode") pick("");
      }
      if (r.connected)
        notify(
          nodes.find((n) => n.id === node)?.kind === "ssm"
            ? "document"
            : "connected",
        );
      if (r.run) {
        approve(false);
        started(r.run);
      }
    } catch {
      notify("failed");
    } finally {
      working(false);
    }
  }
  return (
    <>
      <section className="panel website-form">
        <h2>
          <Globe2 />
          {settings ? w("node") : w("website")}
        </h2>
        {!settings && <label>
          {w("website")}
          <input
            type="url"
            maxLength={256}
            placeholder="https://example.org/"
            value={url}
            onChange={(e) => {
              website(e.target.value);
              approve(false);
            }}
          />
        </label>}
        <label>
          {w("node")}
          <select
            value={node}
            onChange={(e) => {
              pick(e.target.value);
              approve(false);
            }}
          >
            <option value="">{w("none")}</option>
            {nodes.map((n) => (
              <option key={n.id} value={n.id}>
                {n.label}
              </option>
            ))}
          </select>
        </label>
        {!settings && <><button onClick={openSettings}>{w("manage")}</button>{!nodes.length && <p>{w("noNode")}</p>}</>}
        {settings && <details>
          <summary>{w("manage")}</summary>
          <div className="actions">
            <button onClick={() => edit(empty("ssh"))}>
              <Plus />
              {w("add")}
            </button>
            <button
              disabled={!node || busy}
              onClick={() => edit({ ...nodes.find((n) => n.id === node)! })}
            >
              <Pencil />
              {w("edit")}
            </button>
            <button
              disabled={!node || busy}
              onClick={() => void act("testNode", node)}
            >
              <Radio />
              {w("connection")}
            </button>
            <button
              disabled={!node || busy}
              onClick={() => {
                if (window.confirm(w("confirm"))) void act("deleteNode", node);
              }}
            >
              <Trash2 />
              {w("remove")}
            </button>
          </div>
          {draft && (
            <form
              onSubmit={(e) => {
                e.preventDefault();
                void act("saveNode", draft);
              }}
            >
              <label>
                {w("type")}
                <select
                  value={draft.kind}
                  onChange={(e) =>
                    edit({
                      ...empty(e.target.value as "ssh" | "ssm"),
                      id: draft.id,
                      label: draft.label,
                    })
                  }
                >
                  <option value="ssh">OpenSSH</option>
                  <option value="ssm">AWS SSM</option>
                </select>
              </label>
              {Object.keys(draft)
                .filter((k) => k !== "kind" && k !== "id")
                .map((k) => (
                  <label key={k}>
                    {w(k)}
                    <input
                      required
                      maxLength={k === "key" ? 100 : 64}
                      value={draft[k]}
                      onChange={(e) => edit({ ...draft, [k]: e.target.value })}
                    />
                  </label>
                ))}
              <div className="actions">
                <button disabled={busy}>{w("save")}</button>
                <button type="button" onClick={() => edit(null)}>
                  {w("cancel")}
                </button>
              </div>
            </form>
          )}
        </details>}
        {!settings && <>{node && (
          <details>
            <summary>{w("clock")}</summary>
            <label>
              {w("bound")}
              <input
                type="number"
                min={0}
                max={60000}
                value={bound}
                onChange={(e) => {
                  setBound(e.target.value);
                  approve(false);
                }}
              />
            </label>
          </details>
        )}
        <label className="check">
          <input
            type="checkbox"
            checked={grant}
            onChange={(e) => approve(e.target.checked)}
          />
          {w("consent")}
        </label>
        <button
          className="primary"
          disabled={
            !node || !grant ||
            busy ||
            !url.trim() ||
            cooldown > 0 ||
            report?.state === "running"
          }
          onClick={() =>
            void act("compareWebsite", {
              url: url.trim(),
              node,
              bound: node && bound ? Number(bound) : null,
              consent: grant,
            })
          }
        >
          {w("run")}
          {cooldown > 0 ? " · " + cooldown + " s" : ""}
        </button></>}
        {message && <p role="status">{w(message)}</p>}
      </section>
      {!settings && report?.profile === "paired" && <PairResults report={report} lang={lang} t={t} />}
    </>
  );
}
export type { NodeConfig };
