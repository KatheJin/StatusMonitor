import { useCallback, useEffect, useRef, useState } from "react";
import { Check, Plug, Sparkles, Unplug } from "lucide-react";
import type { Lang } from "./i18n";
import { native } from "./desktopData";
import { textFor } from "./evidenceText";
import "./assistant.css";

type View = {
  connection: "online" | "off" | "ready" | "repair";
  phase: "idle" | "analyzing" | "done" | "failed" | "cancelled" | "login";
  answer?: string;
  count?: number;
  shared?: number;
  pending?: string;
  checking?: boolean;
  control?: boolean;
  builds?: {running:string; registered?:string; serving?:string; pathValid:boolean; stale:boolean};
  permit?: number;
  available?: boolean;
};

export const refreshAssistant = () => window.dispatchEvent(new Event("assistant-refresh"));
export const cleared = "assistant-revoked";
export async function revoke(lang: Lang) {
  const value = await native("historyRevoke",lang,"{}") as {enabled?:boolean};
  if (value.enabled !== false) throw Error();
  window.dispatchEvent(new Event(cleared));
  refreshAssistant();
}
export async function analyze(lang: Lang, alias: string, connect=false) {
  if (connect) await native("assistantConnect",lang,"{}");
  await native("assistantAnalyze",lang,JSON.stringify({language:lang, alias}));
  refreshAssistant();
}

export function AssistantPanel({lang,page,onChecking,monitor}:{
  lang:Lang;page:string;onChecking:(active:boolean)=>void;monitor:()=>void;
}) {
  const t=textFor(lang);
  const [view, show]=useState<View>();
  const [busy,wait]=useState(false), [error,fail]=useState(false), [open,expand]=useState(false);
  const [stopped,stop]=useState(false);
  const sequence=useRef(0);
  const panel=useRef<HTMLElement>(null);
  const update=useCallback(async(action="assistantView",revision?:string)=>{
    const current=++sequence.current;
    const write=action!=="assistantView";
    if(write){ wait(true); fail(false); }
    try {
      const next=await native(action,lang,JSON.stringify({revision})) as View;
      if(current===sequence.current && next?.connection) {
        show(next);
        // Wake up the idle home page, including when the client starts or finishes elsewhere.
        onChecking(next.checking===true);
        if(write) { fail(false); stop(false); }
        return next;
      }
    } catch {
      if(current===sequence.current) {
        if(!write) show(undefined);
        fail(true);
      }
    } finally { if(write) wait(false); }
  },[lang,onChecking]);
  useEffect(()=>{
    if (busy) return;
    let active=true, timer=0, generation=0;
    const tick=async()=>{
      clearTimeout(timer);
      const request=++generation;
      const next=await update();
      // No listener or grants need fast progress updates when Codex is off.
      const dormant=next?.connection==="off" && next.shared===0 && !next.control && next.phase==="idle";
      if(active && generation===request) timer=window.setTimeout(tick,dormant ? 15000 : 1500);
    };
    const refresh=()=>{ stop(false); expand(true); void tick(); };
    void tick();
    window.addEventListener("assistant-refresh",refresh);
    const recheck=()=>{ void tick(); };
    window.addEventListener("focus",recheck);
    return ()=>{
      active=false;
      clearTimeout(timer);
      window.removeEventListener("assistant-refresh",refresh);
      window.removeEventListener("focus",recheck);
    };
  },[update,busy]);
  const pending=view?.pending;
  const phase=view?.phase;
  useEffect(()=>{
    if(pending || phase==="analyzing") panel.current?.scrollIntoView({block:"nearest"});
  },[pending,phase]);
  const online=view?.connection==="online";
  const linked=online || view?.connection==="ready";
  const running=phase==="analyzing";
  const done=phase==="done" && !!view?.answer;
  const settings=page==="settings";
  const versions=view?.builds;
  const unknown=t("未确认","未確認","Unconfirmed");
  if(!pending && !view?.checking && !running && !settings && page!=="overview" && page!=="historyPage") return null;
  const connect=view?.connection==="repair" ? t("修复连接","接続を修復","Repair connection") : t("连接 AI","AI を接続","Connect AI");
  return <section ref={panel} className={"ask-bar"+(pending?" pending":"")} aria-label="Codex">
    <div className="ask-actions">
      <span className="ask-mark"><Sparkles size={17}/></span>
      <div className="ask-label">
        <strong>{online?t("Codex 已接入","Codex 接続中","Codex connected"):linked?t("已设置 Codex","Codex 設定済み","Codex configured"):"Codex"}</strong>
        {versions && <small className="app-version">v{versions.running.split(" ")[0]}</small>}
        <small>{view?.connection==="repair"?t("连接指向其他版本或已失效，修复后请新开对话","別のバージョンまたは無効な設定です。修復後は新規チャットへ","Another copy or invalid settings. Repair, then start a new chat."):
          versions?.stale?t("旧对话仍在使用之前的连接，请在 Codex 新建对话。","以前の接続が残っています。Codex で新しいチャットを開いてください。","An older connection is active. Open a new Codex chat."):
          online?t("可以在 Codex 里直接提问","Codex でそのまま質問できます","Ask directly in Codex"):
          linked?t("在 Codex 新开对话即可提问","Codex の新しいチャットで質問できます","Ask in a new Codex chat"):
          t("用自己的 Codex 询问网络情况","Codex にネットワーク状況を質問","Ask your Codex about this network")}</small>
      </div>
      {!!view?.shared && <span className="ask-shared">{t("已开启共享","共有中","Sharing on")} · {view.shared}</span>}
      {linked && view?.shared==null && <small>{t("历史状态未知","履歴の状態不明","History status unknown")}</small>}
      {linked && !view?.control && <small role="alert">{t("实时检测未连接，请在设置中重新连接","測定に未接続です。設定で再接続してください","Live checks unavailable. Reconnect in Settings.")}</small>}
      {view?.control && !pending && !view.checking && <small>{view.permit ?
        t("已允许一次后台检测","バックグラウンド測定を 1 回許可","One background check allowed")+" · "+view.permit+" s" :
        view.available ? t("实时检测可用 · 需本人确认","測定可能 · 確認が必要","Live checks ready · confirmation required") :
        t("当前不能新建检测","現在は測定を開始できません","New check unavailable")}</small>}
      {!!view?.permit && <button disabled={busy} onClick={()=>update("assistantDisarm")}>{t("撤销检测授权","測定許可を取り消す","Revoke check permission")}</button>}
      {linked && view?.shared===0 && !pending && !view.checking && <small>{t("未共享历史","履歴未共有","No history shared")}</small>}
      {running && <span role="status">{t("AI 正在分析","AI が分析中","AI analyzing")} · {view?.count??0} {t("次查询","件の照会","queries")}</span>}
      {running && <button disabled={busy} onClick={()=>update("assistantCancel")}>{t("停止分析","分析を停止","Stop analysis")}</button>}
      {done && <><span role="status"><Check size={14}/>{t("分析已完成","分析完了","Analysis complete")}</span>
        <button aria-expanded={open} onClick={()=>expand(!open)}>{open?t("收起结果","結果を閉じる","Hide results"):t("查看分析结果","分析結果を表示","View results")}</button></>}
      {(!linked||settings) && <button disabled={busy} onClick={()=>update("assistantConnect")}><Plug size={15}/>{linked?t("重新连接","再接続","Reconnect"):connect}</button>}
      {settings && linked && <button disabled={busy} onClick={()=>update("assistantDisconnect")}><Unplug size={15}/>{t("断开连接","切断","Disconnect")}</button>}
      {(running || done || !!view?.shared || view?.checking || (view?.shared==null && (settings || page==="historyPage"))) && <button disabled={busy} onClick={async()=>{
        try{await revoke(lang);stop(true);}catch{fail(true);}
      }}>{t("停止共享","共有を停止","Stop sharing")}</button>}
    </div>
    {settings && versions && <div className="ask-versions">
      <dl>
        <div><dt>{t("正在运行","起動中","Running")}</dt><dd>{versions.running}</dd></div>
        <div><dt>{t("Codex 设置指向","Codex の設定先","Configured copy")}</dt>
          <dd>{versions.registered || (view?.connection==="off"?t("未设置","未設定","Not configured"):unknown)}</dd></div>
        <div><dt>{t("实际接入","接続先","Active connection")}</dt>
          <dd>{versions.serving || (versions.stale?unknown:t("等待连接","接続待ち","Waiting"))}</dd></div>
        <div><dt>{t("程序位置","プログラムの場所","Program location")}</dt>
          <dd>{view?.connection==="off"?"—":versions.pathValid?t("有效","有効","Valid"):t("请修复连接","修復が必要","Repair needed")}</dd></div>
      </dl>
      {linked && <small>{t("更新后旧对话不能检测时，请新建 Codex 对话。仍无法使用时请重启 Codex。","更新後に測定できない場合は新しいチャットを開き、必要なら Codex を再起動してください。","After an update, start a new chat if checks fail. Restart Codex if needed.")}</small>}
    </div>}
    {settings && <small>{t("只配置本机 Codex，原配置自动备份。移动程序后可重新连接。断开不会撤销其他客户端的共享。",
      "この PC の Codex のみ設定し、元の設定を保存します。移動後は再接続できます。切断後も他の共有許可は残ります。",
      "Only local Codex is configured. Original settings are backed up. Reconnect after moving. Disconnecting leaves other sharing grants intact.")}</small>}
    {settings && view?.control && view.available && !view.permit && <div className="ask-actions">
      <button disabled={busy} onClick={()=>update("assistantArm")}>{t("允许 5 分钟内后台检测一次","5 分以内に 1 回の測定を許可","Allow one background check within 5 minutes")}</button>
      <small>{t("可最小化。允许已连接的 AI 检测 1 分钟并读取结果，目标为路由器、1.1.1.1 和 8.8.8.8。",
        "最小化できます。接続した AI にルーター、1.1.1.1、8.8.8.8 の 1 分間の測定と結果の取得を許可します。",
        "You may minimize. Allow the connected AI to check the router, 1.1.1.1 and 8.8.8.8 for one minute and read the result.")}</small>
    </div>}
    {pending && <div className="ask-actions" role="alert">
      <b>{t("允许 AI 检测 1 分钟并读取本次结果？","AI に 1 分間の測定と今回の結果の確認を許可しますか？","Allow a 1-minute check and share this result with AI?")}</b>
      <small>{t("路由器和两个常用检测点","ルーターと 2 つの測定先","Router and two standard destinations")} · 1.1.1.1 · 8.8.8.8</small>
      <button className="primary" disabled={busy} onClick={()=>update("assistantApprove",pending)}>{t("检测网络","接続を測定","Check network")}</button>
      <button disabled={busy} onClick={()=>update("assistantDecline",pending)}>{t("拒绝","拒否","Decline")}</button>
    </div>}
    {view?.checking && <div className="ask-actions" role="status">
      {t("AI 请求的检测正在进行，可在监测页随时停止。","測定中です。監視画面でいつでも停止できます。","Check in progress. Stop it anytime on the monitoring page.")}
      {page!=="overview" && <button onClick={monitor}>{t("查看检测","測定を表示","View check")}</button>}
    </div>}
    {done && open && <div className="ask-answer" aria-live="polite">{view?.answer}</div>}
    {stopped && <p role="status">{t("已停止共享，已发送的内容无法收回。","共有停止済み。送信済みの内容は取り消せません。","Sharing stopped. Already sent data cannot be recalled.")}</p>}
    {phase==="cancelled" && !stopped && <p>{t("分析已停止","分析を停止しました","Analysis stopped")}</p>}
    {(phase==="failed"||phase==="login") && <p role="alert">{t("未取得分析结果。请检查 Codex 登录和共享范围，也可直接在 Codex 中提问。",
      "分析結果がありません。Codex のログインと共有範囲を確認するか、Codex に直接質問してください。",
      "No analysis returned. Check Codex sign-in and sharing, or ask in Codex directly.")}</p>}
    {error && <p role="alert">{t("连接状态未确认，请到设置重新连接。基础监测仍可用。","接続を確認できません。設定で再接続してください。監視は引き続き使えます。","Connection unconfirmed. Reconnect in Settings. Monitoring is still available.")}</p>}
  </section>;
}
