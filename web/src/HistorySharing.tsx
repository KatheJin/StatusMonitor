import { useState } from "react";
import { native } from "./desktopData";
import { languages, type Lang } from "./i18n";
import { desktopCopy } from "./desktopCopy";
import { Snippet } from "./McpConfig";
import { historyConfig } from "./historyConfig";
import { roleNames, textFor, type Selection } from "./evidenceText";

type WindowGrant = {
  alias:string; start:number; end:number; grain_s:number; roles:string[];
  fields:string[]; compare:boolean; expires:number;
};
type Preview = {ticket:string;preview:WindowGrant};

function GrantInfo({item,lang}:{item:WindowGrant;lang:Lang}) {
  const t=textFor(lang), labels=roleNames(lang);
  const utc=(s:number)=>new Date(s*1000).toISOString().replace("T"," ").replace(".000Z","Z");
  const local=(s:number)=>{
    const date=new Date(s*1000);
    const zone=new Intl.DateTimeFormat(lang,{timeZoneName:"longOffset"}).formatToParts(date)
      .find(part=>part.type==="timeZoneName")?.value;
    return date.toLocaleString(lang,{hourCycle:"h23"})+" ("+zone+")";
  };
  return <div className="ev-grant">
    <strong>{item.alias} · {item.roles.map(r=>labels[r]).join(" / ")}</strong>
    <div>{t("本地","現地","Local")}　{local(item.start)} – {local(item.end)}</div>
    <div>UTC　{utc(item.start)} – {utc(item.end)}</div>
    <div>{item.grain_s}s · {t("覆盖与未应答","網羅率と無応答","Coverage and no reply")}
      {item.fields.includes("latency") && t(" · 延迟"," · 遅延"," · Latency")}
      {item.fields.includes("events") && t(" · 异常时间"," · 異常時刻"," · Event times")}
      {item.fields.includes("pairs") && t(" · 可用的同轮依据"," · 利用可能な同時記録"," · Available same-slot data")}
      {item.compare && t(" · 允许比较"," · 比較を許可"," · Comparisons allowed")}</div>
    <div>{t("到期","有効期限","Expires")}　{local(item.expires)} · UTC {utc(item.expires)}</div>
  </div>;
}

export function HistoryGrants({lang, client}:{lang:Lang;client?:{command:string;args:string[]}}){
  const [items,set]=useState<WindowGrant[]>();
  const [failed,fail]=useState(false);
  const [busy,wait]=useState(false);
  const t=textFor(lang);
  const config=historyConfig(client);
  const copyText=(key:string)=>desktopCopy[key][languages.indexOf(lang)];
  async function update(clear:boolean){
    wait(true);
    set(undefined);
    try {
      const value=await native(clear?"historyRevoke":"historyStatus",lang,"{}") as {enabled?:boolean;shared?:WindowGrant[]};
      if(clear ? value.enabled!==false : !Array.isArray(value.shared)) throw Error();
      set(clear?[]:value.shared); fail(false);
    }catch{set(undefined);fail(true)}finally{wait(false)}
  }
  return <details className="ev-review history-access">
    <summary>{t("监测历史共享 · 本地 MCP","監視履歴の共有 · ローカル MCP","Monitoring history · Local MCP")}</summary>
    <p>{t("默认关闭。监测、报告和趋势分析可独立使用。","初期状態はオフです。監視、レポート、傾向分析は単独で利用できます。","Off by default. Monitoring, reports and trends work independently.")}</p>
    <ol className="history-steps">
      <li>{t("在历史报告中选择已结束的会话和时间范围。","履歴レポートで終了したセッションと時間範囲を選択します。","Choose a closed session and time range in Report history.")}</li>
      <li>{t("预览目标、字段、粒度和到期时间，确认限时共享。","対象、項目、粒度、有効期限を確認して共有を許可します。","Preview targets, fields, interval and expiry. Confirm temporary access.")}</li>
      <li>{t("选择下方一种配置交给本地客户端，重连后用 list_sessions 核对，再查询。","下の設定を一つ使い、ローカルクライアントを再接続します。list_sessions で確認してから照会します。","Use one configuration below in the local client. Reconnect and check list_sessions before querying.")}</li>
      <li>{t("用完回到此处撤销。无需再用时，从客户端移除配置。","終了後はここで取り消します。不要な設定はクライアントから削除します。","Return here to revoke access. Remove the client configuration when no longer needed.")}</li>
    </ol>
    <div className="history-scope">
      {t("同一 Windows 账户下，能启动此服务的本地客户端都可能读取授权范围并转发给模型。撤销只阻止后续读取，无法收回副本。",
        "同じ Windows アカウントでこのサービスを起動できるローカルクライアントは許可範囲を読み取り、モデルに転送する場合があります。取り消しても取得済みの内容は回収できません。",
        "Any local client that can start this service under your Windows account may read the shared range and forward it to a model. Revocation blocks future reads. It cannot recall delivered data.")}
    </div>
    <div className="q-row history-controls">
      <button disabled={busy} onClick={()=>update(false)}>{t("查看当前授权","許可を確認","Check grants")}</button>
      <button disabled={busy} onClick={()=>update(true)}>{t("撤销全部监测历史授权","監視履歴の許可をすべて取り消す","Revoke all monitoring history access")}</button>
    </div>
    {failed && <p role="alert">{t("暂时无法核对。请重试或撤销。","検証できません。再試行または取り消してください。","Could not verify. Retry or revoke.")}</p>}
    {items?.map(item=><GrantInfo key={item.alias} item={item} lang={lang}/>)}
    {items?.length===0 && <p role="status">{t("未共享监测历史","共有中の履歴なし","No shared monitoring history")}</p>}
    {config ? <>
      <div className="history-config" key={config.toml}>
        <Snippet name={t("Codex 本地配置（TOML）","Codex ローカル設定（TOML）","Codex local configuration (TOML)")} value={config.toml} t={copyText}/>
        <Snippet name={t("其他兼容客户端示例（JSON）","その他の対応クライアントの例（JSON）","Other compatible clients (JSON)")} value={config.json} t={copyText}/>
      </div>
      <p className="meta">{t("复制只会写入剪贴板。移动程序后请重新复制。","コピー先はクリップボードのみです。アプリの移動後は再度コピーしてください。","Copy only writes to your clipboard. Copy again after moving the app.")}</p>
    </> : <p>{t("无法确认本机启动路径，暂不提供配置。","起動パスを確認できないため設定は表示できません。","Configuration unavailable. The local launch path could not be verified.")}</p>}
    <details className="history-help">
      <summary>{t("客户端无法连接？","クライアントが接続できない場合","Trouble connecting?")}</summary>
      <p>{t("此处无法查看外部客户端状态。若只看到连接失败，先核对授权和程序路径。","外部の接続状態はここでは確認できません。接続エラーのみの場合は許可とパスを確認してください。","This page cannot see client status. For a generic error, check grants and the app path first.")}</p>
      <p><code>sharing_disabled · 2</code>　{t("无有效授权，服务在握手前退出。先授权，再重连。","有効な許可がなく、接続前に終了しました。許可後に再接続します。","No active grant. The service exits before the handshake. Grant access, then reconnect.")}</p>
      <p><code>history_unavailable · 5</code>　{t("档案暂时无法读取。检查历史报告，稍后重试。","履歴を読み取れません。履歴レポートを確認し、後で再試行します。","The archive could not be read. Check Report history and retry later.")}</p>
    </details>
  </details>;
}

export function ShareSelection({id,start,end,lang}:Selection) {
  const t=textFor(lang), labels=roleNames(lang);
  const [draft,set]=useState<Preview>();
  const [busy,wait]=useState(false);
  const [status,message]=useState("");
  async function cancel(){
    message("");
    if(!draft) return;
    wait(true);
    set(undefined);
    try {
      await native("historyCancel",lang,JSON.stringify({ticket:draft.ticket}));
    } catch {
      message(t("预览已关闭。请重新核对当前授权。","プレビューを閉じました。現在の許可を確認してください。","Preview closed. Check current grants."));
    } finally {wait(false)}
  }
  async function send(data:FormData){
    wait(true);message("");
    try {
      if(draft){
        const result=await native("historyEnable",lang,JSON.stringify({ticket:draft.ticket})) as {enabled?:boolean};
        if(result.enabled!==true) throw Error();
        message(t("已启用。请到设置 → 监测历史共享复制配置并重连，用完后在那里撤销。","許可しました。設定 → 監視履歴の共有で設定をコピーして再接続し、終了後に取り消してください。","Enabled. Copy the configuration in Settings → Monitoring history, reconnect, then revoke there when done."));
        set(undefined);
      }else{
        const value={key:id,start,end,roles:data.getAll("roles"),minutes:Number(data.get("minutes")),
          grain:Number(data.get("grain")),latency:data.has("latency"),compare:data.has("compare")};
        if(!value.roles.length){
          message(t("请至少选择一个目标。","対象を一つ以上選択してください。","Select at least one target."));
          return;
        }
        set(await native("historyPreview",lang,JSON.stringify(value)) as unknown as Preview);
      }
    }catch{
      set(undefined);
      message(t("未确认授权。请核对范围和当前授权。分钟模式需要完整分钟块。","許可を確認できません。範囲と設定を確認してください。分単位では完全な区間が必要です。","Access unconfirmed. Check the selection and current grants. Minute mode needs a complete block."));
    }finally{wait(false)}
  }
  return <details className="ev-share">
    <summary>{t("向本地 MCP 共享此选区","この範囲をローカル MCP に共有","Share this selection with local MCP")}</summary>
    <p>{t("同一 Windows 账户下的其他本地客户端也可能读取并转发给模型。撤销无法收回副本。","同じ Windows ユーザーの他のクライアントも読み取り、モデルに転送する場合があります。取り消してもコピーは回収できません。","Other clients under your Windows account may also read and forward data to a model. Revocation cannot recall copies.")}</p>
    <p>{t("60 秒仅含完整分钟块。1 秒可披露异常时间，选齐三路才包含可用的同轮依据。有效期从预览开始，90 秒内确认。",
      "60 秒は完全な分単位のみ。1 秒は異常時刻を含み、3 対象を選ぶと同時記録も共有できます。有効期間はプレビューからです。90 秒以内に確認してください。",
      "60 s shares whole minute blocks. 1 s can reveal event times and, with all three targets, available same-slot evidence. Access time starts at preview. Confirm within 90 seconds.")}</p>
    <form onSubmit={e=>{e.preventDefault();void send(new FormData(e.currentTarget))}}
          onChange={()=>void cancel()}>
      <fieldset disabled={busy} className="q-row">
        {Object.keys(labels).map(role=><label key={role}><input name="roles" type="checkbox" value={role} defaultChecked={role==="gateway"}/>{labels[role]}</label>)}
        <label>{t("最细粒度","最小粒度","Finest interval")}
          <select name="grain"><option value="60">60 s</option><option value="1">1 s</option></select></label>
        <label>{t("有效期","有効期間","Expires in")}
          <select name="minutes">{[5,15,60].map(v=><option key={v} value={v}>{v} min</option>)}</select></label>
        <label><input type="checkbox" name="latency"/>{t("延迟统计","遅延統計","Latency statistics")}</label>
        <label><input type="checkbox" name="compare"/>{t("允许与其他已批准选区比较","許可した範囲同士の比較","Compare with other approved windows")}</label>
      </fieldset>
      {draft && <GrantInfo item={draft.preview} lang={lang}/>}
      <button disabled={busy} type="submit">{draft?t("确认启用","共有を有効にする","Confirm access"):t("预览共享内容","共有内容をプレビュー","Preview access")}</button>
      {draft && <button type="button" disabled={busy} onClick={()=>void cancel()}>{t("取消预览","プレビューを取り消す","Cancel preview")}</button>}
    </form>
    <p role="status">{status}</p>
  </details>
}
