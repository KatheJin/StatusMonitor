import { useState } from "react";
import { native } from "./desktopData";
import type { Lang } from "./i18n";
import { roleNames, textFor, type Selection } from "./evidenceText";

type WindowGrant = {
  alias:string; start:number; end:number; grain_s:number; roles:string[];
  fields:string[]; compare:boolean; expires:number;
};
type Preview = {ticket:string;preview:WindowGrant};

function GrantInfo({item,lang}:{item:WindowGrant;lang:Lang}) {
  const t=textFor(lang), labels=roleNames(lang);
  const utc=(s:number)=>new Date(s*1000).toISOString().replace("T"," ");
  return <div className="ev-grant">
    <strong>{item.alias} · {item.roles.map(r=>labels[r]).join(" / ")}</strong>
    <div>UTC　{utc(item.start)} – {utc(item.end)}</div>
    <div>{item.grain_s}s · {t("覆盖与未应答","網羅率と無応答","Coverage and no reply")}
      {item.fields.includes("latency") && t(" · 延迟"," · 遅延"," · Latency")}
      {item.fields.includes("events") && t(" · 异常时间和同轮依据"," · 異常時刻と同時記録"," · Event times and available same-slot data")}
      {item.compare && t(" · 允许比较"," · 比較を許可"," · Comparisons allowed")}</div>
    <div>{t("到期","有効期限","Expires")}　{new Date(item.expires*1000).toLocaleString(lang)}</div>
  </div>;
}

export function HistoryGrants({lang, client}:{lang:Lang;client?:{command:string;args:string[]}}){
  const [items,set]=useState<WindowGrant[]>();
  const [failed,fail]=useState(false);
  const t=textFor(lang);
  async function update(clear:boolean){
    try {
      const value=await native(clear?"historyRevoke":"historyStatus",lang,"{}") as {shared?:WindowGrant[]};
      set(value.shared??[]); fail(false);
    }catch{set(undefined);fail(true)}
  }
  return <details className="ev-review">
    <summary>{t("监测历史共享 · 本地 MCP","監視履歴の共有 · ローカル MCP","Monitoring history · Local MCP")}</summary>
    <p>{t("默认关闭。请从历史中选择已结束的会话，预览后单独启用。","初期状態はオフです。終了した履歴の選択範囲を確認して有効にしてください。","Off by default. Preview and enable a selection from a closed session in History.")}</p>
    <div className="q-row">
      <button onClick={()=>update(false)}>{t("查看当前授权","許可を確認","Check grants")}</button>
      <button onClick={()=>update(true)}>{t("撤销全部监测历史授权","監視履歴の許可をすべて取り消す","Revoke all monitoring history access")}</button>
    </div>
    {failed && <p role="alert">{t("暂时无法核对。请重试或撤销。","検証できません。再試行または取り消してください。","Could not verify. Retry or revoke.")}</p>}
    {items?.map(item=><GrantInfo key={item.alias} item={item} lang={lang}/>)}
    {items?.length===0 && <p role="status">{t("未共享监测历史","共有中の履歴なし","No shared monitoring history")}</p>}
    {client && <details><summary>{t("历史专用配置示例","履歴専用の設定例","History-only configuration example")}</summary>
      <pre>{JSON.stringify({mcpServers:{"status-monitor-history":{command:client.command,args:[...client.args,"--history"]}}},null,2)}</pre>
    </details>}
  </details>;
}

export function ShareSelection({id,start,end,lang}:Selection) {
  const t=textFor(lang), labels=roleNames(lang);
  const [draft,set]=useState<Preview>();
  const [busy,wait]=useState(false);
  const [status,message]=useState("");
  async function send(data:FormData){
    wait(true);message("");
    try {
      if(draft){
        await native("historyEnable",lang,JSON.stringify({ticket:draft.ticket}));
        message(t("已启用。可在设置中撤销。","有効にしました。設定から取り消せます。","Enabled. Revoke in Settings."));
        set(undefined);
      }else{
        const value={key:id,start,end,roles:data.getAll("roles"),minutes:Number(data.get("minutes")),
          grain:Number(data.get("grain")),latency:data.has("latency"),compare:data.has("compare")};
        set(await native("historyPreview",lang,JSON.stringify(value)) as unknown as Preview);
      }
    }catch{
      set(undefined);
      message(t("未确认授权。请核对范围和当前授权。分钟模式需要完整分钟块。","許可を確認できません。範囲と設定を確認してください。分単位では完全な区間が必要です。","Access unconfirmed. Check the selection and current grants. Minute mode needs a complete block."));
    }finally{wait(false)}
  }
  return <details className="ev-share">
    <summary>{t("向本地 MCP 共享此选区","この範囲をローカル MCP に共有","Share this selection with local MCP")}</summary>
    <p>{t("仅对当前 Windows 用户开放，客户端可保留或转发已读取的证据。撤销无法收回副本。","現在の Windows ユーザーに限ります。クライアントは保存・転送でき、取り消してもコピーは回収できません。","Current Windows user only. Clients can keep or forward evidence. Revoking access cannot recall copies.")}</p>
    <form onSubmit={e=>{e.preventDefault();void send(new FormData(e.currentTarget))}}
          onChange={()=>{set(undefined);message("")}}>
      <fieldset disabled={busy} className="q-row">
        {Object.keys(labels).map(role=><label key={role}><input name="roles" type="checkbox" value={role} defaultChecked/>{labels[role]}</label>)}
        <label>{t("最细粒度","最小粒度","Finest interval")}
          <select name="grain"><option value="60">60 s</option><option value="1">1 s</option></select></label>
        <label>{t("有效期","有効期間","Expires in")}
          <select name="minutes">{[5,15,60].map(v=><option key={v} value={v}>{v} min</option>)}</select></label>
        <label><input type="checkbox" name="latency"/>{t("延迟统计","遅延統計","Latency statistics")}</label>
        <label><input type="checkbox" name="compare"/>{t("允许与其他已批准选区比较","許可した範囲同士の比較","Compare with other approved windows")}</label>
      </fieldset>
      {draft && <GrantInfo item={draft.preview} lang={lang}/>}
      <button disabled={busy} type="submit">{draft?t("确认启用","共有を有効にする","Confirm access"):t("预览共享内容","共有内容をプレビュー","Preview access")}</button>
    </form>
    <p role="status">{status}</p>
  </details>
}
