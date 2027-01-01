import { useEffect, useRef, useState } from "react";
import { Cable } from "lucide-react";
import { native, type NativeResult } from "./desktopData";
import { languages, type Lang } from "./i18n";
import { controlConfig } from "./historyConfig";
import { Snippet } from "./McpConfig";
import { useForeground } from "./Quality";
import "./controlPanel.css";

const words = {
  title:["让 AI 帮你监测","AI による監視","Let AI run checks"],
  enable:["允许连接","接続を許可","Enable control for this window"],
  disable: ["撤销并关闭控制", "取り消して操作を無効化", "Revoke and disable control"],
  off: ["默认关闭", "初期状態は無効", "Off by default"],
  on: ["已开启", "有効", "Enabled"],
  setup: ["复制到独立的 MCP 配置。开启后连接客户端，返回持续监测页核对连接。复制配置不会授权，也不会共享历史。",
    "専用の MCP 設定にコピーします。有効化後にクライアントを接続し、継続監視画面で照合してください。コピーだけで操作も履歴共有も許可されません。",
    "Copy into a separate MCP configuration. Enable control, connect the client and verify it on Continuous monitoring. Copying grants no control or history access."],
  wait: ["等待本机客户端连接", "この端末の接続を待機中", "Waiting for a local client"],
  pair:["确认这是你连接的 AI，核对编号","接続した AI の番号を確認","Check the number shown by your AI app"],
  preset: ["本次计划", "今回の計画", "Plan for this connection"],
  local:["试用演示 · 不联网","デモ（通信なし）","Offline demo"],
  net:["检测网络","ネットワークをチェック","Check network"],
  limit:["只在这台电脑上演示 1 分钟，不会检测上网情况。","1分間の端末内デモです。実際の通信は測りません。","One-minute demo on this PC. Your internet connection will not be tested."],
  gateway:["路由器","ルーター","Router"],
  public:["互联网","インターネット","Internet"],
  each: ["各", "各", "each"],
  max: ["上限", "上限", "Max"],
  total: ["合计上限", "合計上限", "Total cap"],
  hourly: ["每小时预算", "1 時間の予算", "Hourly budget"],
  host:["也会记录电脑负载。","端末の負荷も記録します。","PC activity is also recorded."],
  rule:["AI 断开后仍会测到结束。撤销权限可以停止它启动的检测。","AI の切断後も予定時刻まで続きます。許可を取り消すと AI の測定は停止します。","Checks continue if the AI disconnects. Revoke access to stop its check."],
  approve:["允许这次检测","今回の測定を許可","Allow this check"],
  approved: ["已批准一次，等待启动", "1 回許可済み。開始待ち", "Approved once, waiting for start"],
  cancel: ["取消连接", "接続をキャンセル", "Cancel connection"],
  used: ["本次许可已使用", "この許可は使用済みです", "Approval used"],
  running: ["外部启动", "外部から開始", "Started externally"],
  stopping: ["正在停止并写入", "停止して保存中", "Stopping and saving"],
  failed: ["任务未正常完成，请查看本地记录", "正常に完了しませんでした。記録を確認してください", "Task did not finish normally. Check local records."],
  complete: ["监测结束，已写入", "監視終了・保存済み", "Completed and saved"],
  stopped: ["已停止，已写入", "停止・保存済み", "Stopped and saved"],
  cancelled: ["连接已取消", "接続をキャンセルしました", "Connection cancelled"],
  expired: ["许可已过期，请重新连接", "期限切れです。再接続してください", "Approval expired. Reconnect."],
  disconnected: ["客户端已断开", "クライアント切断済み", "Client disconnected"],
  error: ["控制状态未知或操作未获确认，请核对连接和计划。仍可手动停止。",
    "操作の状態または結果を確認できません。接続と計画を確認してください。手動で停止できます。",
    "Control state or action unconfirmed. Check the connection and plan. Manual stop is still available."],
};
type Word = keyof typeof words;
type View = {
  enabled: boolean; external: boolean; network?: boolean; notice?: "cancelled"|"expired"|"disconnected";
  pair?: string; pid?: number; revision?: string; phase?: "pending"|"approved"|"used"; ttl?: number;
  preset?: "loopback"|"network60"|"network900"; gateway?: string; refs?: string[];
  state?: "running"|"stopping"|"draining"|"complete"|"stopped"|"failed";
};
type Action = "Enable"|"Disable"|"Approve"|"Select"|"Cancel";

export function useControl(lang: Lang, page: string) {
  const visible = useForeground();
  const [view, set] = useState<View>({enabled:false, external:false});
  const [busy, wait] = useState(false);
  const [error, fail] = useState(false);
  const [unreadable, lost] = useState(false);
  const generation = useRef(0);
  const known = useRef(false);

  useEffect(() => {
    if (!visible || busy || (known.current && !view.enabled)) return;
    const id = ++generation.current;
    let timer: number;
    async function read() {
      try {
        const value = await native("controlView", lang, "{}") as View;
        if (id !== generation.current) return;
        if (typeof value?.enabled !== "boolean") throw Error();
        known.current = true;
        lost(false);
        set(value);
        if (!value.enabled) return;
      } catch {
        if (id !== generation.current || !view.enabled) return;
        lost(true);
      }
      timer = window.setTimeout(read, 1200);
    }
    void read();
    return () => { generation.current++; clearTimeout(timer); };
  }, [lang, page, visible, view.enabled, busy]);

  async function act(action: Action, preset?: string) {
    if (busy) return;
    generation.current++;
    wait(true);
    fail(false);
    try {
      const data = action === "Enable" || action === "Disable" ? {} :
        {pair:view.pair, revision:view.revision, preset};
      const value = await native("control" + action, lang, JSON.stringify(data)) as View;
      if (typeof value?.enabled !== "boolean") throw Error();
      known.current = true;
      lost(false);
      set(value);
    } catch {
      known.current = false;
      fail(true);
    } finally {
      wait(false);
    }
  }
  return {view, busy, act, unreadable, error:error || unreadable};
}

export function ControlPanel({lang, model, t, settings, client}: {
  lang: Lang; model: ReturnType<typeof useControl>; t: (key:string)=>string;
  settings?:boolean; client?: NativeResult["client"];
}) {
  const {view:v, act, busy, error} = model;
  if (!settings && !v.enabled && !error) return null;
  const l = (key:Word) => words[key][languages.indexOf(lang)];
  const config = settings && controlConfig(client);
  const pending = v.phase === "pending";
  const seconds = v.preset === "network900" ? 900 : 60;
  const final = v.state === "stopped" || v.state === "complete" || v.state === "failed";
  return <section className="control-panel panel" aria-label={l("title")}>
    <div className="control-head">
      <h2><Cable size={17}/>{l("title")}</h2>
      {v.external ? <strong role="status">{l("running")}</strong> : <small>{l(v.enabled ? "on" : "off")}</small>}
      <button disabled={busy} onClick={()=>act(v.enabled ? "Disable" : "Enable")}>
        {l(v.enabled ? "disable" : "enable")}
      </button>
    </div>
    {settings && <>
      <p>{l("setup")}</p>
      {config ? <details><summary>MCP · TOML / JSON</summary>
        <Snippet name="Control · config.toml" value={config.toml} t={t}/>
        <Snippet name="Control · JSON" value={config.json} t={t}/>
      </details> : <p>{l("error")}</p>}
    </>}
    {v.enabled && !settings && <>
      <div className="control-info">
        {v.notice && <span>{l(v.notice)}</span>}
        {!v.pair && !v.external && <span>{l("wait")}</span>}
        {v.phase === "used" && <span>{l("used")}</span>}
        {v.state && (final || v.state === "stopping" || v.state === "draining") &&
          <b>{l(v.state === "draining" ? "stopping" : v.state)}</b>}
      </div>
      {(pending || v.phase === "approved") && <div className="control-plan">
        <div className="control-info">
          <b>{l(pending ? "pair" : "approved")}</b>
          <code role="group" aria-label={v.pair}>{v.pair}</code><small>PID {v.pid}</small><time>{v.ttl} s</time>
        </div>
        <label>{l("preset")} <select disabled={!pending || busy} value={v.preset}
            onChange={e=>void act("Select",e.target.value)}>
          <option value="loopback">{l("local")}</option>
          {v.network && [60,900].map(n=><option key={n} value={"network"+n}>{l("net")} · {n/60} min</option>)}
        </select></label>
        {v.preset === "loopback" ? <p>{l("limit")}</p> : <details>
          <summary>{l("net")} · {seconds/60} min · {l("gateway")} + {l("public")}</summary><ul>
          <li>{l("gateway")} {v.gateway} · 1/s · {l("max")} {seconds}</li>
          <li>{l("public")} {v.refs?.join(" + ")} · {l("each")} 1/2 s · {l("max")} {seconds/2} × 2</li>
          <li>{l("total")} {2*seconds} · {l("hourly")} 7,200</li>
        </ul></details>}
        <p>{l("host")} {l("rule")}</p>
        <div className="actions">
          {pending && <button key={v.revision} className="primary"
            disabled={busy || model.unreadable || !v.pair || !v.revision || !v.preset || !v.ttl}
            onClick={()=>act("Approve")}>{l("approve")}</button>}
          <button disabled={busy} onClick={()=>act("Cancel")}>{l("cancel")}</button>
        </div>
      </div>}
    </>}
    {v.enabled && (settings || !pending && v.phase!=="approved") && <p>{l("rule")}</p>}
    {error && <p role="alert">{l("error")}</p>}
  </section>;
}
