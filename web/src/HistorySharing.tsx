import type { TimelineData } from "./ReviewTimeline";
import { Sparkles } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { native } from "./desktopData";
import { analyze, cleared, refreshAssistant } from "./AssistantPanel";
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
      if(clear){ window.dispatchEvent(new Event(cleared)); refreshAssistant(); }
    }catch{set(undefined);fail(true)}finally{wait(false)}
  }
  useEffect(()=>{const clear=()=>set([]);window.addEventListener(cleared,clear);return ()=>window.removeEventListener(cleared,clear);},[]);
  return <details className="ev-review history-access">
    <summary>{t("监测历史共享","監視履歴の共有","Monitoring history sharing")}</summary>
    <p>{t("默认关闭。监测、报告和趋势分析可独立使用。","初期状態はオフです。監視、レポート、傾向分析は単独で利用できます。","Off by default. Monitoring, reports and trends work independently.")}</p>
    <ol className="history-steps">
      <li>{t("在历史报告中选择已结束的会话和时间范围。","履歴レポートで終了したセッションと時間範囲を選択します。","Choose a closed session and time range in Report history.")}</li>
      <li>{t("选择可查看多久，点「让 AI 分析」。如需少分享一些，选「自选共享内容」。","共有時間を選び「AI に分析を依頼」を押します。共有項目を絞るには「共有をカスタマイズ」を開きます。","Choose an access duration and select Ask AI to analyze. Use Custom sharing to limit the data.")}</li>
      <li>{t("连接 AI 后，在 Codex 新对话里直接问。用完点「停止共享」。","AI を接続し、新しい Codex チャットで質問します。終了後は共有を停止します。","Connect AI, then ask in a new Codex chat. Stop sharing when finished.")}</li>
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
    <details><summary>{t("高级 · 其他客户端","詳細設定 · 他のクライアント","Advanced · Other clients")}</summary>
    {config ? <>
      <div className="history-config" key={config.toml}>
        <Snippet name={t("Codex 本地配置（TOML）","Codex ローカル設定（TOML）","Codex local configuration (TOML)")} value={config.toml} t={copyText}/>
        <Snippet name={t("其他兼容客户端示例（JSON）","その他の対応クライアントの例（JSON）","Other compatible clients (JSON)")} value={config.json} t={copyText}/>
      </div>
      <p className="meta">{t("复制只会写入剪贴板。移动程序后请重新复制。","コピー先はクリップボードのみです。アプリの移動後は再度コピーしてください。","Copy only writes to your clipboard. Copy again after moving the app.")}</p>
    </> : <p>{t("无法确认本机启动路径，暂不提供配置。","起動パスを確認できないため設定は表示できません。","Configuration unavailable. The local launch path could not be verified.")}</p>}
    <details className="history-help">
      <summary>{t("客户端无法连接？","クライアントが接続できない場合","Trouble connecting?")}</summary>
      <p>{t("以下代码仅适用于手动添加的旧版只读连接。","以下は手動で追加した従来の読み取り専用接続に適用されます。","The following codes apply to legacy, manually added read-only clients.")}</p>
      <p><code>sharing_disabled · 2</code>　{t("无有效授权，服务在握手前退出。先授权，再重连。","有効な許可がなく、接続前に終了しました。許可後に再接続します。","No active grant. The service exits before the handshake. Grant access, then reconnect.")}</p>
      <p><code>history_unavailable · 5</code>　{t("档案暂时无法读取。检查历史报告，稍后重试。","履歴を読み取れません。履歴レポートを確認し、後で再試行します。","The archive could not be read. Check Report history and retry later.")}</p>
    </details></details>
  </details>;
}

const durations = [5, 15, 60, 360, 720, 1440] as const;
function DurationOptions({lang}:{lang:Lang}) {
  const t = textFor(lang);
  return durations.map(m=><option key={m} value={m}>
    {m<60 ? m+t(" 分钟"," 分"," min") : m/60+t(" 小时"," 時間",m===60?" hour":" hours")}
  </option>);
}

type QuickEvidence = {
  readings?:Record<string,{valid:number;expected:number;counts:Record<string,number>}>;
  paired?:TimelineData["findings"]["loss"]["longest"][string];
  demo?:boolean;
};

// Only preset roles and numeric observations go into a quick question. Never copy arbitrary labels.
function AnalysisRequest({item,lang,readings,paired,demo}:{item:WindowGrant;lang:Lang} & QuickEvidence) {
  const t=textFor(lang);
  const names:Record<string,string>={
    gateway:t("路由器","ルーター","Router"),
    ref1:t("网络检测点 1","接続先 1","Internet destination 1"),
    ref2:t("网络检测点 2","接続先 2","Internet destination 2")
  };
  const area = useRef<HTMLTextAreaElement>(null);
  const [notice,show]=useState("");
  const lines=item.roles.flatMap(role=>{
    const r=readings?.[role];
    if(!r?.counts || ![r.valid,r.expected,r.counts.reply??0].every(Number.isSafeInteger)) return [];
    return [names[role]+" · "+t("计划 / 有效 / 回复","予定 / 有効 / 応答","scheduled / valid / replies")+
      " "+[r.expected,r.valid,r.counts.reply??0].join(" / ")];
  });
  const local=(s:number)=>new Date(s*1000).toLocaleString(lang);
  if(paired && paired.count>0 && paired.first>=item.start && paired.last<=item.end) {
    const yes=paired.gateway.reply??0;
    const no=(paired.gateway.timeout??0)+(paired.gateway.unreachable??0);
    const unknown=paired.count-yes-no;
    lines.push(local(paired.first)+" – "+local(paired.last)+" · "+
      t("两个检测点连续未回复的最长轮数","両接続先の最長連続無応答回数","Longest run without either destination replying")+
      " "+paired.count+" · "+t("同期路由器回复 / 没回复 / 未知","同時刻のルーター応答 / 無応答 / 不明","router replies / no replies / unknown in those rounds")+
      " "+[yes,no,unknown].join(" / "));
  }
  const prompt=[
    ...(demo?[t("这是演示数据。","これはデモデータです。","These are demo readings.")]:[]),
    t("请分析这段网络监测记录。如果已连接 Status Monitor，请先核对这条记录的汇总、缺失数据和异常时段。",
      "このネットワーク記録を分析してください。Status Monitor に接続済みなら、集計、測定の欠落、異常の時間帯を確認してください。",
      "Analyze this network record. If connected to Status Monitor, check its summary, gaps and incidents."),
    item.alias+" · "+local(item.start)+" – "+local(item.end)+
      " ("+Intl.DateTimeFormat().resolvedOptions().timeZone+")",
    ...lines,
    t("请用简单的话说明发生了什么、还不能确定什么，以及下一步怎么查。请区分没有测到和测了没回复。",
      "未測定と無応答を区別し、起きたこと、不明点、次の確認方法を簡単に説明してください。",
      "Explain what happened, what remains unknown and what to check next. Distinguish missing readings from unanswered checks.")
  ].join("\n");
  async function copy(){
    try {
      await navigator.clipboard.writeText(prompt);
      show(t("已复制，粘贴到 AI 对话框即可。","コピーしました。AI チャットに貼り付けてください。","Copied. Paste into your AI chat."));
    } catch {
      area.current?.focus();area.current?.select();
      show(t("已选中文字，请按 Ctrl+C。","Ctrl+C でコピーしてください。","Press Ctrl+C to copy the selected text."));
    }
  }
  return <div className="ev-ask">
    <div className="q-row">
      <strong role="status">{t("已开启共享，到期时间","共有を開始しました。有効期限","Shared until")} {new Date(item.expires*1000).toLocaleString(lang)}</strong>
    </div><details><summary>{t("其他方式提问","他の方法で質問","Other ways to ask")}</summary>
    <div className="q-row"><button type="button" onClick={()=>void copy()}>{t("复制分析问题","質問をコピー","Copy question")}</button>
      <small role="status">{notice}</small>
    </div>
    <textarea readOnly rows={Math.min(8,prompt.split("\n").length+1)} ref={area} aria-label={t("分析问题","分析の質問","Analysis question")} value={prompt}/>
    <small>{t("把问题粘贴到 AI 对话框。连接或停止共享，请到「设置 → 监测历史共享」。",
      "AI チャットに貼り付けてください。接続と取り消しは「設定 → 監視履歴の共有」から行えます。",
      "Paste this into your AI chat. Connect or revoke access in Settings → Monitoring history.")}</small></details>
  </div>;
}

export function ShareSelection({id,start,end,lang,...evidence}:Selection & QuickEvidence) {
  const t=textFor(lang), labels=roleNames(lang);
  const [minutes,choose]=useState<number>(1440);
  const [enabled,setEnabled]=useState<{item:WindowGrant;quick:boolean}>();
  const [draft,set]=useState<Preview>();
  const [busy,wait]=useState(false);
  const [status,message]=useState("");
  const scope = useRef(0);
  const sending = useRef(false);
  const [retry,offer]=useState(false);
  useEffect(()=>{
    const clear=()=>{ scope.current++;setEnabled(undefined);offer(false);set(undefined); };
    window.addEventListener(cleared,clear);
    return ()=>window.removeEventListener(cleared,clear);
  },[]);
  useLayoutEffect(()=>()=>{scope.current++;},[id,start,end,lang]);

  useEffect(()=>{
    if(!enabled) return;
    const timer=window.setTimeout(()=>setEnabled(undefined), Math.max(0,enabled.item.expires*1000-Date.now()));
    return ()=>window.clearTimeout(timer);
  },[enabled]);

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
  async function send(data?:FormData){
    if (sending.current || busy || (!data && draft)) return;
    sending.current=true;
    const active=scope.current;
    wait(true);message("");setEnabled(undefined);offer(false);
    try {
      let request=draft;
      if(!data){
        const roles=Object.keys(labels);
        const value={key:id,start,end,roles,minutes,grain:1,latency:true,compare:true};
        const earliestExpiry=Math.floor(Date.now()/1000)+minutes*60;
        request=await native("historyPreview",lang,JSON.stringify(value)) as unknown as Preview;
        const {preview:p,ticket}=request;
        // A delayed preview, a snapped window or different fields require a fresh click.
        if(!ticket || !p || scope.current!==active || p.start!==start || p.end!==end ||
           p.grain_s!==1 || p.compare!==true || JSON.stringify(p.roles)!==JSON.stringify(roles) ||
           JSON.stringify(p.fields)!==JSON.stringify(["counts","latency","events","pairs"]) ||
           !Number.isInteger(p.expires) || p.expires<earliestExpiry || p.expires>Math.floor(Date.now()/1000)+minutes*60){
          if(ticket) await native("historyCancel",lang,JSON.stringify({ticket}));
          throw Error();
        }
      }
      if(request){
        const result=await native("historyEnable",lang,JSON.stringify({ticket:request.ticket})) as {enabled?:boolean;alias?:string};
        if(result.enabled!==true || result.alias!==request.preview.alias) throw Error();
        refreshAssistant();
        if(scope.current===active) {
          setEnabled({item:request.preview,quick:!data});
          if(!data) {
            try { await analyze(lang,request.preview.alias); }
            catch { offer(true); }
          }
        }
        set(undefined);
      }else if(data){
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
    }finally{sending.current=false;wait(false)}
  }
  return <div className="ev-share">
    <div className="q-row ev-toolbar">
      <button className="primary ev-quick-share" type="button" disabled={busy||!!draft} onClick={()=>void send()}>
        <Sparkles size={17} aria-hidden="true"/>{t("让 AI 分析","AI に分析を依頼","Ask AI to analyze")}
      </button>
      <label>{t("允许查看","共有時間","Allow access for")}
        <select className="ev-duration" disabled={busy||!!draft} value={minutes} onChange={e=>choose(Number(e.target.value))}>
          <DurationOptions lang={lang}/>
        </select>
      </label>
      <small>{t("共享所选时段。已连接时会交给 Codex 分析，使用你的订阅额度。","選択範囲を共有します。接続済みの場合は Codex の契約枠で分析します。","Shares the selection. When connected, analysis uses your Codex allowance.")}</small>
    </div>
    {enabled && retry && <div className="q-row" role="status">
      <span>{t("已共享，分析尚未开始。","共有済み。分析は未開始です。","Shared. Analysis has not started.")}</span>
      <button disabled={busy} onClick={async()=>{
        wait(true);
        try{ await analyze(lang,enabled.item.alias,true); offer(false); }
        catch { message(t("未能启动，请检查连接或在 Codex 中提问。","開始できません。接続を確認するか Codex で質問してください。","Could not start. Check the connection or ask in Codex.")); }
        finally{ wait(false); }
      }}>{t("连接并分析","接続して分析","Connect and analyze")}</button>
    </div>}
    {enabled && <AnalysisRequest key={enabled.item.alias} item={enabled.item} lang={lang} {...(enabled.quick?evidence:{demo:evidence.demo})}/>}
    <small className="ev-scope">{t("本机同一账户的 AI 应用可读取并转发三路读数和异常，与已共享的记录比较。可随时停止共享。",
      "同じアカウントのアプリは 3 対象の記録と異常を読み取り、転送し、共有済みの範囲と比較できます。いつでも取り消せます。",
      "Apps under your account can read and forward all three sets of readings and incidents, and compare shared records. Revoke anytime.")}</small>
    <details className="ev-custom"><summary>{t("自选共享内容","共有をカスタマイズ","Custom sharing")}</summary>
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
          <select name="minutes"><DurationOptions lang={lang}/></select></label>
        <label><input type="checkbox" name="latency"/>{t("延迟统计","遅延統計","Latency statistics")}</label>
        <label><input type="checkbox" name="compare"/>{t("允许与其他已批准选区比较","許可した範囲同士の比較","Compare with other approved windows")}</label>
      </fieldset>
      {draft && <GrantInfo item={draft.preview} lang={lang}/>}
      <button disabled={busy} type="submit">{draft?t("确认启用","共有を有効にする","Confirm access"):t("预览共享内容","共有内容をプレビュー","Preview access")}</button>
      {draft && <button type="button" disabled={busy} onClick={()=>void cancel()}>{t("取消预览","プレビューを取り消す","Cancel preview")}</button>}
    </form></details>
    {status && <p role="status">{status}</p>}
  </div>;
}
