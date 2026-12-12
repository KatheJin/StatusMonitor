import {useEffect, useRef, useState} from "react";
import {languages, type Lang} from "./i18n";

type Local = Record<Lang,string>;
type Finding = {rule:string; candidate:string; supporting:string[]; contrary:string[]; tests:Record<string,string>; knowledge:string[]};
type Card = {guidance:Local; requires:Local; limitations:Local; sources:string[]};
type Preview = {model:string;destination:string; bytes:number; body:unknown;digest:string|null;status:string;potential_calls:number;
  authorized_calls:number; max_output_tokens:number;timeout_seconds:number;retries:number};
type Study = {preview:Preview; origin:string; retrieval:string;findings:Record<string,Finding>;cards:Record<string,Card>;
  references:Record<string,string>;context_cards:string[];procedures:Record<string,Local>};
type Result = {status:string; attempts:number;external_requests:number;accepted:{finding:string;test:string;description:Local;
  supporting:string[];contrary:string[];knowledge:string;followup:Local|null;followup_knowledge:string|null}[];
  rejected:{position:number;reason:string;field:string}[]};
const models:Record<string,string>={openai:"gpt-5.4-mini-2026-03-17","openai-compatible":"local-instruct",ollama:"qwen3:4b"};
const labels:Record<string,[string,string,string]>={
  title:["深度排障","詳細な切り分け","Investigate further"], open:["查看本地排障建议","ローカルの手順を見る","Review local checks"],
  library:["本地手册与条件排查","ローカル手順書と条件付きの確認","Local runbooks and differential checks"],
  noFindings:["本次没有可由模型进一步区分的候选解释。可继续查看确定性报告及适用手册。","モデルでさらに切り分けられる所見はありません。基本診断と該当する手順書を確認できます。","No finding qualifies for model-assisted investigation. The local assessment and applicable guidance remain available."],
  loading:["正在读取本机报告…","端末の記録を読み込み中…","Reading local report…"],
  noModel:["这里提供本地手册和离线模拟。","ここではローカル手順書と模擬応答を確認できます。","Browse local runbooks and try the offline simulation here."],
  profile:["预览配置","プレビュー設定","Preview profile"],preview:["查看脱敏请求正文","匿名化したリクエスト本文","Inspect redacted request body"],
  target:["目标服务","送信先候補","Destination"],budget:["已授权外部请求","許可された外部リクエスト","Authorized external calls"],
  limits:["输出 Token 上限 / 超时 / 重试","出力トークン上限 / 期限 / 再試行","Output token cap / timeout / retries"],
  card:["适用手册","該当する手順書","Applicable runbook"], guide:["建议核查","確認手順","Suggested check"],
  localRefs:["本地证据索引（不随请求发送）","ローカル観測索引（送信対象外）","Local evidence index (excluded from request)"],
  previewScope:["范围为选中检测的匿名事实、候选关系、缺失项及适用手册的比较项。","対象は選択した診断の匿名化観測、候補、欠測、手順書の比較項目です。","Scope covers aliased facts, candidates, gaps and applicable runbook comparisons from the selected run."],
  mock:["运行离线模拟","オフライン模擬を実行","Run offline simulation"], scenario:["模拟情形","模擬条件","Simulation scenario"],
  standard:["正常返回","通常の応答","Usual reply"],mixed:["含一条证据误用","観測の役割を1件取り違え","One misassigned evidence role"],
  unavailable:["模型不可用","モデルを利用できません","Model unavailable"], validated:["建议已通过逐项校验","各提案を検証済み","Suggestions validated"],
  partial:["部分建议通过，其余已拒绝","一部を採用し、残りは棄却","Some suggestions accepted; others rejected"],
  rejected:["建议已拒绝","提案を棄却","Suggestions rejected"],abstained:["证据不足，已弃权","根拠不足のため保留","Abstained for lack of evidence"],
  result:["模拟 AI 分析","模擬 AI 分析","Simulated AI analysis"], hypothesis:["待验证假设","未確認の仮説","Hypothesis to test"],
  ifUnknown:["首项检查仍不能区分时","最初の確認で判別できない場合","If the first check is inconclusive"],
  rejectedItems:["被拒绝的建议","棄却した提案","Rejected suggestions"],support:["支持证据","支持する観測","Supporting evidence"],
  contrary:["反向证据","反対の観測","Counterevidence"],empty:["无记录","記録なし","None recorded"],
  fee:["外部请求 0 次 · 费用 $0 · 无模型 Token 回执","外部送信 0 回 · 費用 $0 · モデルトークン計測なし","0 external calls · $0 charged · no model token receipt"],
  noLibrary:["未找到适用手册。","該当する手順書がありません。","No applicable runbook found."],
  libraryError:["知识库不可用，可使用基础诊断。","手順書を読み込めません。基本診断を利用できます。","Runbooks unavailable. The base assessment is available."],
  error:["未能读取当前分析，请重新查看本地建议。","現在の分析を読み込めません。手順を再表示してください。","Analysis unavailable. Reopen the local checks."],
  conflict:["证据或知识版本已变化，请重新查看预览。","観測または知識が更新されました。再度プレビューしてください。","Evidence or knowledge changed. Refresh the preview."],
  deniedCause:["把候选原因写成了确定原因","仮説を原因と断定","Candidate asserted as a proven cause"],
  deniedRole:["支持证据被错列为反向证据","支持する観測を反対の観測として引用","Supporting evidence cited as counterevidence"],
  selectedChecks:["以下核查均可从本地建议获得。模拟模型选择了核查重点和顺序。","以下はローカルでも利用できる手順です。模擬モデルが確認箇所と順序を選びました。","These checks are also available locally. The simulation selected the focus and order."],
  tooLarge:["证据超出单次请求限额；本地报告仍可阅读。","観測が1回の上限を超えました。ローカル診断は引き続き利用できます。","Evidence exceeds the single-request limit. The local report remains available."],
};
export function NetworkAdvice({id,lang,translate,desktop=false}:{desktop?:boolean;id:string;lang:Lang;translate:(k:string)=>string}) {
  const [profile,setProfile]=useState("openai"),[scenario,setScenario]=useState("standard");
  const [study,setStudy]=useState<Study>(),[result,setResult]=useState<Result>();
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const current=useRef<AbortController|null>(null);
  useEffect(()=>()=>current.current?.abort(),[]);
  const t=(k:string)=>labels[k]?.[languages.indexOf(lang)]??translate(k);
  async function read(mock:boolean, selected=profile) {
    current.current?.abort();
    const ctrl=new AbortController();current.current=ctrl;setBusy(true);setError("");setResult(undefined);
    const deadline=setTimeout(()=>ctrl.abort(),6000);
    try{
      const q=new URLSearchParams({id,provider:selected,model:models[selected]});
      const headers:Record<string,string>={"X-Dashboard-Client":"dashboard-v1"};
      if(mock && study?.preview.digest){q.set("digest",study.preview.digest);q.set("scenario",scenario);headers["X-Network-Action"]="simulate-only";}
      const r=await fetch("/api/dashboard/v1/network-"+(mock?"simulate":"advice")+"?"+q,{method:mock?"POST":"GET",headers,cache:"no-store",signal:ctrl.signal});
      if(!r.ok)throw Error(r.status===409?"conflict":"error");
      const data=await r.json();
      if(current.current===ctrl){if(mock)setResult(data);else setStudy(data);}
    }catch(e){if(current.current===ctrl){setError(e instanceof Error && e.message==="conflict"?"conflict":"error");setStudy(undefined);}}
    finally{clearTimeout(deadline);if(current.current===ctrl)setBusy(false);}
  }
  const detailTitle = translate("technical");
  const clinical = study && <>
    {Object.entries(study.cards).map(([key, c])=><article key={key}><b>{key}</b>
      <p>{c.guidance[lang]}</p><small>{c.limitations[lang]}</small></article>)}
    {!Object.keys(study.cards).length && <p>{t(study.retrieval==="unavailable"?"libraryError":"noLibrary")}</p>}
  </>;
  if (desktop) return <section className="net-advice"><h3>{t("library")}</h3>
    {!study && <button disabled={busy} onClick={()=>read(false)}>{t("open")}</button>}
    {busy && <p role="status">{t("loading")}</p>}{error && <p role="alert">{t(error)}</p>}
    {clinical}
    {study && <details><summary>{detailTitle}</summary>
      <p>{t("localRefs")}</p>{Object.entries(study.references).map(([a,ref])=><p key={a}><code>{a} → {ref}</code></p>)}
      {Object.entries(study.findings).map(([key, f])=><article key={key}><b>{translate(f.rule)}</b>
        <ul>{Object.keys(f.tests).map(test=><li key={test}>{study.procedures[test][lang]}</li>)}</ul></article>)}
      {Object.entries(study.cards).map(([id,c])=><p key={id}><code>{id}</code> · {c.sources.join(" · ")}</p>)}
      {study.preview.potential_calls>0 && <><label>{t("scenario")} <select value={scenario} disabled={busy} onChange={e=>{setScenario(e.target.value);setResult(undefined);}}>
        {["standard","mixed","unavailable"].map(k=><option key={k} value={k}>{t(k)}</option>)}</select></label>
        <button disabled={busy} onClick={()=>read(true)}>{t("mock")}</button></>}
      {result && <h4>{t("result")} · {t(result.status)}</h4>}</details>}
  </section>;
  return <section className="net-advice" aria-label={t("title")}>
    <h3>{t("title")}{study && <small> · {translate(study.origin)}</small>}</h3><p>{t("noModel")}</p>
    {!study && <button disabled={busy} onClick={()=>read(false)}>{t("open")}</button>}
    {busy && <p role="status">{t("loading")}</p>}{error && <p role="alert">{t(error)}</p>}
    {study && <>
      <h4>{t("library")}</h4>
      {!Object.keys(study.findings).length && <p>{t("noFindings")}</p>}
      {Object.entries(study.findings).map(([h,f])=><article key={h}><b>{h} · {translate(f.rule)}</b>
        <ul>{Object.entries(f.tests).map(([key,cite])=><li key={key}>{study.procedures[key][lang]} {cite && <code>{cite}</code>}</li>)}</ul>
      </article>)}
      {Object.entries(study.cards).map(([cite,c])=><details key={cite}><summary>{t("card")} · {cite}</summary>
        <p>{c.guidance[lang]}</p><p>{c.requires[lang]}</p><p>{c.limitations[lang]}</p>
        {c.sources.map(url=><p key={url}><a href={url} target="_blank" rel="noreferrer">{url}</a></p>)}</details>)}
      {!Object.keys(study.cards).length && <p>{t(study.retrieval==="unavailable"?"libraryError":"noLibrary")}</p>}
      <label>{t("profile")} <select value={profile} disabled={busy} onChange={e=>{const p=e.target.value;setProfile(p);setStudy(undefined);void read(false,p);}}>
        {Object.entries(models).map(([p,m])=><option key={p} value={p}>{p} · {m}</option>)}</select></label>
      <p>{t("target")} · {study.preview.destination}　{t("budget")} · {study.preview.authorized_calls}</p>
      <p>{t("limits")} · {study.preview.max_output_tokens} / {study.preview.timeout_seconds} s / {study.preview.retries}</p>
      {study.preview.status==="input_limit"?<p>{t("tooLarge")}</p>:<details><summary>{t("preview")} · {study.preview.bytes} B</summary><p>{t("previewScope")}</p>
        <pre>{JSON.stringify(study.preview.body,null,2)}</pre><code>SHA-256 · {study.preview.digest}</code></details>}
      <details><summary>{t("localRefs")}</summary>{Object.entries(study.references).map(([a,ref])=><p key={a}><code>{a} → {ref}</code></p>)}</details>
      {study.preview.potential_calls>0 && <div className="net-advice-controls">
        <label>{t("scenario")} <select value={scenario} disabled={busy} onChange={e=>{setScenario(e.target.value);setResult(undefined);}}>
          {["standard","mixed","unavailable"].map(k=><option key={k} value={k}>{t(k)}</option>)}</select></label>
        <button disabled={busy} onClick={()=>read(true)}>{t("mock")}</button></div>}
      {result && <article aria-live="polite"><h4>{t("result")} · {t(result.status)}</h4>
        {result.accepted.length>0 && <p>{t("selectedChecks")}</p>}
        {result.accepted.map(item=><div key={item.finding+item.test}><p><b>{t("hypothesis")} · {item.finding}</b> · {translate(study.findings[item.finding].candidate==="unknown"?"unknownCause":study.findings[item.finding].candidate)}</p>
          <p>{item.description[lang]} <code>{item.knowledge}</code></p>
          {item.followup && <p>{t("ifUnknown")} · {item.followup[lang]} <code>{item.followup_knowledge}</code></p>}
          <small>{t("support")} {item.supporting.join(", ")} · {t("contrary")} {item.contrary.join(", ")||t("empty")}</small></div>)}
        {result.rejected.length>0 && <p>{t("rejectedItems")} · {result.rejected.map(r=>"#"+r.position+" "+(r.reason==="evidence_role_mismatch"?t("deniedRole"):r.reason==="unsupported_cause"?t("deniedCause"):r.reason)).join(", ")}</p>}
        <p>{t("fee")}</p></article>}
    </>}
  </section>;
}
