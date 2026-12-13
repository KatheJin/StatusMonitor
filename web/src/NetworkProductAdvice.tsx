import {useEffect, useRef, useState} from "react";
import { ReportSources, type ReportText, type Sources } from "./ReportSources";
import {languages, type Lang} from "./i18n";

const models = ["gpt-5.4-mini-2026-03-17", "gpt-5.4-2026-03-05"];
const strings:Record<string,[string,string,string]> = {
  insufficient:["这份报告缺少可用于进一步分析的测量。请先按上方建议补测。","追加分析に必要な測定結果が足りません。上の手順で測定してください。","This report lacks measurements for further analysis. Follow the local checks above first."],
  savedOnly:["查看已有调用记录","保存された呼び出し記録を見る","Review saved request records"],
  restored:["此报告来自备份。可以查看预览和已有记录；发送新请求需要重新检测。","復元したレポートです。プレビューと記録を確認できます。新しい送信には再検査が必要です。","Restored from backup. You can review previews and saved receipts. Run a new test to authorize a new request."],
  title:["用自己的 OpenAI 密钥分析","自分の OpenAI キーで分析","Analyze with your OpenAI key"],
  checkDetails:["查看结构化排查步骤","確認手順の詳細","Review structured checks"],
  report_plan:["排查方案与发现不一致","確認手順と所見が不一致","Plan and finding differ"],
  report_text:["观测描述与证据不符","観測内容を照合できません","Observation could not be verified"],
  report_advice:["建议超出可验证范围","提案を照合できません","Advice could not be verified"],
  report_limit:["判断限制或不确定性缺失","判断の制限が不明","Uncertainty could not be verified"],
  report_contrary:["反面证据引用不符","反証の参照が不一致","Counterevidence mismatch"],
  report_knowledge:["知识来源不符","参考資料の不一致","Knowledge source mismatch"],
  report_supporting:["支持证据引用不符","根拠の参照が不一致","Supporting evidence mismatch"],
  report_shape:["报告字段不完整","形式が不正","Invalid report structure"],
  rejectedReport:["报告未通过事实校验，请参考上方本地诊断。","内容を検証できませんでした。上のローカル診断をご参照ください。","The report could not be verified. Use the local findings above."],
  older:["原版本的调用记录","旧バージョンの利用記録","Earlier request record"],
  desktopTitle:["AI 请求预览","AI リクエストのプレビュー","AI request preview"],
  desktopIntro:["一次请求可生成当前语言的报告和排查步骤。请先核对发送内容与费用估算。","現在の言語でレポートと確認手順を1回の要求で作成します。送信内容と概算料金を確認してください。","One request can produce a report in your current language and a plan. Review the payload and estimate before sending."],
  desktopUnavailable:["此设备的 AI 调用台账暂不可用。仍可查看请求预览和本地排障建议。","この端末の AI 呼び出し記録を利用できません。プレビューとローカルの確認手順は引き続き利用できます。","The desktop AI journal is unavailable. Request previews and local guidance are still available."],
  desktopSetup:["请在设置中配置 OpenAI 密钥。","設定で OpenAI キーを登録してください。","Configure your OpenAI key in Settings."],
  intro:["可选。模型只为本次检测选择排查步骤，测量结果和本地诊断始终可用。","任意です。モデルは今回の確認手順を選びます。測定結果とローカル診断はいつでも利用できます。","Optional. The model selects checks for this run. Measurements and local guidance remain available."],
  preview:["预览单次请求","1 回分の送信内容を確認","Preview one request"],
  payload:["查看完整发送内容","送信する本文を表示","Inspect exact request body"],
  setup:["在自己的 Windows PowerShell 中输入密钥（隐藏输入）。配置后重新预览。","Windows PowerShell でキーを非表示入力し、プレビューを更新してください。","Enter the key at the hidden prompt in Windows PowerShell, then refresh the preview."],
  disabled:["此窗口仅供预览。单次授权需要使用默认本地历史的 Windows 8770 实例。","この画面はプレビュー専用です。送信には既定の履歴を使う Windows 版の 8770 が必要です。","Preview only in this workspace. Sending requires the Windows 8770 instance with its default history."],
  consent:["我已检查发送内容、模型和费用估算，同意仅发送这一次。","送信内容・モデル・概算料金を確認し、今回の送信を許可します。","I reviewed the payload, model and estimate, and authorize this single request."],
  send:["授权并发送一次","許可して 1 回だけ送信","Authorize and send once"],
  model:["模型","モデル","Model"], target:["接收方","送信先","Recipient"], estimate:["保守费用估算","料金の上限目安","Conservative cost estimate"],
  limits:["输出 Token 上限 · 超时 · 重试","出力トークン上限・期限・再試行","Output token cap · timeout · retries"],
  noPlan:["本次没有适用的检查，已保留本地报告。","該当する確認項目はありません。ローカル診断を参照してください。","No applicable check. Use the local report."],
  tooLarge:["证据超出单次请求限额。","送信量が上限を超えています。","Evidence exceeds the single-request limit."],
  error:["无法读取或确认请求。请重新预览以查看台账状态。","照会または承認に失敗しました。プレビューで記録を再確認してください。","Request unavailable. Reopen the preview to check its recorded state."],
  changed:["证据已变化，须重新预览。","観測内容が変わりました。再度プレビューしてください。","Evidence changed. Review a fresh preview."],
  outcome:["调用记录","呼び出し記録","Request record"], mock:["模拟传输","模擬通信","Simulated transport"], openai:["OpenAI 调用","OpenAI 呼び出し","OpenAI request"],
  use:["输入 / 输出 Token","入力 / 出力トークン","Input / output tokens"], cost:["回执估算费用","応答に基づく概算料金","Estimated receipt cost"],
  latency:["调用耗时","所要時間","Elapsed"], unknown:["未知","不明","Unknown"], reason:["原因","理由","Reason"],
  approved:["已授权，等待执行","承認済み・待機中","Approved, awaiting dispatch"], in_flight:["请求处理中","処理中","In progress"],
  uncertain:["回执未确定，请核对服务商账单；不会重发。","応答未確認です。請求履歴をご確認ください。再送はしません。","Receipt uncertain. Check provider billing. No resend."],
  validated:["已通过逐项校验","各項目を検証済み","Validated selections"], partial:["部分建议通过","一部の提案を採用","Partially accepted"],
  fallback:["使用本地诊断","ローカル診断を表示","Using local guidance"], abstained:["未选择检查","確認項目の選択を保留","No check selected"],
  failed:["调用失败","呼び出し失敗","Request failed"], busy:["调用器忙，本次未发送","処理中のため未送信","Sender busy, not sent"],
  expired:["授权已过期","承認期限切れ","Approval expired"], rejected:["拒绝项","棄却した項目","Rejected selections"],
  follow:["若首项仍无法区分","判別できない場合","If inconclusive"], for:["支持","支持する観測","Supporting"], against:["反向","反対の観測","Contrary"],
  none:["无记录","記録なし","None recorded"], facts:["证据索引","観測の参照先","Evidence index"], unresolved:["根因仍未知。以下检查需由操作者自行决定。","原因は未確定です。確認手順の実施は利用者が判断してください。","Root cause remains unknown. You decide whether to perform each check."],
  waiting:["正在读取…","読み込み中…","Loading…"],
  unknown_option:["不属于本次可选方案","今回選べない手順を指定","Choice unavailable for this run"],
  duplicate_check:["排查步骤重复","確認項目が重複","Repeated investigation"],
  inapplicable_check:["检查不适用于此候选原因","この仮説に適用できない手順","Check inapplicable to this candidate"],
  key_unavailable:["无法使用本机凭据","端末のキーを利用できません","Local credential unavailable"],
  authentication:["密钥认证失败","キーの認証に失敗","Key authentication failed"],
  quota_exhausted:["服务额度不足","利用枠不足","Provider quota exhausted"],
  timeout:["调用超时","タイムアウト","Request timed out"],
  unexpected_model:["返回模型与授权不一致","承認したモデルと応答モデルが異なります","Returned model differs from approval"],
  invalid_envelope:["输出字段不符合约定","応答の項目が契約外です","Unexpected output fields"],
  invalid_json:["无法解析模型输出","モデルの出力を解析できません","Unreadable model output"],
  incomplete:["模型输出不完整","モデルの応答が未完了","Incomplete model output"],
  refusal:["模型拒绝回答","モデルが回答を辞退","Model declined to answer"],
  otherError:["详见错误代码，可继续阅读本地报告。","詳細はエラーコードを参照してください。ローカル診断は利用できます。","See the error code for details. Local guidance remains available."],
  mockUsage:["下列用量为测试回执，外部请求和实际费用均为零。","以下はテスト用の使用量です。外部送信と実際の請求はありません。","Usage below comes from a test receipt. External requests and actual charges are zero."],
};
type Local = Record<Lang,string>;
type Choice = {candidate:string;description:Local;supporting:string[];contrary:string[];knowledge:string;followup:Local|null;followup_knowledge:string|null};
type Saved = {status:string;result:null|{mode?:string;reason?:string;input_tokens:number|null;output_tokens:number|null;estimated_usd:number|null;latency_ms:number|null;
  references?:Record<string,string>;plan?:{report?:ReportText;accepted:Choice[];rejected:{position:number;reason:string}[]}}};
type Data = {sources?:Sources;previous?:Saved|null;enabled:boolean;configured:boolean;wire:string|null;body_sha256:string|null;preview:{ticket:string;bytes:number;model:string;destination:string;estimated_max_usd:number;max_requests:number;max_output_tokens:number;timeout_seconds:number;retries:number;status:string};saved:Saved|null};
const base = "/api/dashboard/v1/network-ai-";
const headers = {"X-Dashboard-Client":"dashboard-v1"};

export function NetworkProductAdvice({id,lang,translate,desktop=false,readOnly=false,insufficient=false}:{insufficient?:boolean;id:string;lang:Lang;desktop?:boolean;readOnly?:boolean;translate:(key:string)=>string}){
  const [model,setModel]=useState(models[0]), [data,setData]=useState<Data>(), [agree,setAgree]=useState(false);
  const [busy,setBusy]=useState(false),[error,setError]=useState("");
  const generation=useRef(0);
  useEffect(()=>()=>{generation.current++;},[]);
  const t=(key:string)=>strings[key]?.[languages.indexOf(lang)]??key;
  const ticket=data?.preview.ticket, status=data?.saved?.status;
  useEffect(()=>{
    if(!ticket || !["approved","in_flight"].includes(status||""))return;
    const ctrl=new AbortController();
    let timer:ReturnType<typeof setTimeout>;
    async function poll(){
      try {
        const r=await fetch(base+"result?ticket="+ticket,{headers,cache:"no-store",signal:ctrl.signal});
        if(!r.ok)throw Error();
        const saved=await r.json();
        if(!ctrl.signal.aborted)setData(d=>d && d.preview.ticket===ticket?{...d,saved}:d);
        if(!ctrl.signal.aborted && ["approved","in_flight"].includes(saved.status))timer=setTimeout(poll,2000);
      } catch {if(!ctrl.signal.aborted)setError("error");}
    }
    timer=setTimeout(poll,2000);
    return ()=>{ctrl.abort();clearTimeout(timer);};
  },[ticket,status]);
  async function read(send:boolean){
    const seq=++generation.current;
    setBusy(true);setError("");setAgree(false);
    try{
      const q=new URLSearchParams({id,model});
      if(desktop)q.set("language",lang);
      if(send){if(!ticket||!agree)return;q.set("ticket",ticket);}
      const r=await fetch(base+(send?"approve":"preview")+"?"+q,{method:send?"POST":"GET",cache:"no-store",
        headers:send?{...headers,"X-Network-Action":"approve-one"}:headers});
      if(!r.ok)throw Error(r.status===409?"changed":"error");
      const value=await r.json();
      if(seq===generation.current){if(send)setData(d=>d&&{...d,saved:value});else setData(value);}
    }catch(e){if(seq===generation.current){setError(e instanceof Error && e.message==="changed"?"changed":"error");setData(undefined);}}
    finally{if(seq===generation.current)setBusy(false);}
  }
  const p=data?.preview, s=data?.saved, r=s?.result;
  if(insufficient && !data) return <section className="net-product"><p>{t("insufficient")}</p>
    <details><summary>{t("savedOnly")}</summary><label>{t("model")} <select value={model} onChange={e=>setModel(e.target.value)}>
      {models.map(m=><option key={m}>{m}</option>)}</select></label><button disabled={busy} onClick={()=>read(false)}>{t("savedOnly")}</button>
      {error && <p role="alert">{t(error)}</p>}</details></section>;
  return <section className="net-product"><h3>{t(desktop?"desktopTitle":"title")}</h3><p>{t(readOnly?"restored":desktop?"desktopIntro":"intro")}</p>
    <label>{t("model")} <select aria-label={t("model")} value={model} disabled={busy} onChange={e=>{generation.current++;setModel(e.target.value);setData(undefined);setAgree(false);setError("");}}>
      {models.map(m=><option key={m}>{m}</option>)}</select></label> <button disabled={busy} onClick={()=>read(false)}>{t("preview")}</button>
    {busy && <p role="status">{t("waiting")}</p>}{error && <p role="alert">{t(error)}</p>}
    {desktop && data?.previous && <details>
      <summary>{t("older")} · {t(data.previous.status)}</summary>
      <p>{t("use")} {data.previous.result?.input_tokens??"—"} / {data.previous.result?.output_tokens??"—"} · {t("cost")} {data.previous.result?.estimated_usd==null?"—":"USD "+data.previous.result.estimated_usd}</p>
      {data.previous.result?.plan?.accepted.map((c,i)=><p key={i}>{c.description[lang]} <code>{c.knowledge}</code></p>)}
    </details>}
    {desktop && data?.sources && <ReportSources data={data.sources} lang={lang} report={r?.plan?.report}
      translate={translate} received={r?.input_tokens!=null} simulated={r?.mode==="mock"} />}
    {p && data && <>{p.max_requests===0 ? <p>{t(p.status==="input_limit"?"tooLarge":"noPlan")}</p>:<>
      <dl><dt>{t("target")}</dt><dd>OpenAI</dd><dt>{t("estimate")}</dt><dd>USD {p.estimated_max_usd}</dd></dl>
      <details><summary>{translate("technical")}</summary><dl><dt>{t("target")}</dt><dd>{p.destination}</dd>
      <dt>{t("limits")}</dt><dd>{p.max_output_tokens} · {p.timeout_seconds} s · {p.retries}</dd></dl></details>
      <details><summary>{t("payload")} · {p.bytes} B</summary><pre>{data.wire}</pre><code>SHA-256 · {data.body_sha256}</code></details>
      {!data.enabled ? <p>{t(desktop?"desktopUnavailable":"disabled")}</p> : !insufficient && !data.configured && <p>{desktop?t("desktopSetup"): <>{t("setup")} <code>python -m dashboard.network_sender configure</code></>}</p>}
      {insufficient && <p>{t("noPlan")}</p>}
      {!insufficient && !readOnly && !s && data.configured && <div><label><input type="checkbox" checked={agree} disabled={busy} onChange={e=>setAgree(e.target.checked)}/> {t("consent")}</label>
        <button disabled={!agree||busy} onClick={()=>read(true)}>{t("send")}</button></div>}</>}
      {s && <article aria-live="polite"><h4>{t("outcome")} · {t(s.status)}</h4>
        {r && <><p>{r.mode && t(r.mode)} · {p.model}</p>{r.mode==="mock" && <p>{t("mockUsage")}</p>}<p>{t("use")} {r.input_tokens??t("unknown")} / {r.output_tokens??t("unknown")} · {t("latency")} {r.latency_ms==null?t("unknown"):r.latency_ms+" ms"} · {t("cost")} {r.estimated_usd==null?t("unknown"):"USD "+r.estimated_usd}</p>
        {r.reason?.startsWith("report_") && <p>{t("rejectedReport")} {strings[r.reason]?t(r.reason):""} <code>{/^report_(?:binding|wording|knowledge|evidence|plan|supporting|contrary|shape|text|advice|limit)$/.test(r.reason)?r.reason:"report_invalid"}</code></p>}
        {r.reason && !r.reason.startsWith("report_") && <p>{t("reason")} · {t(strings[r.reason]?r.reason:"otherError")} <code>{r.reason}</code></p>}
        {r.plan && (!desktop || r.plan.accepted.length>0) && <details open={!desktop}><summary>{t("checkDetails")}</summary>
          {!desktop && <p>{t("unresolved")}</p>}<ol>{r.plan.accepted.map((c,i)=><li key={i}><strong>{translate(c.candidate==="unknown"?"unknownCause":c.candidate)}</strong><p>{c.description[lang]} <code>{c.knowledge}</code></p>
          <small>{t("for")} {c.supporting.join(", ")} · {t("against")} {c.contrary.join(", ")||t("none")}</small>
          {c.followup && <p>{t("follow")} · {c.followup[lang]} <code>{c.followup_knowledge}</code></p>}</li>)}</ol>
          {r.plan.rejected.length>0 && <p>{t("rejected")} · {r.plan.rejected.map(v=>"#"+v.position+" "+t(v.reason)).join(", ")}</p>}
          {!desktop && <details><summary>{t("facts")}</summary>{Object.entries(r.references||{}).map(([a,b])=><p key={a}><code>{a} → {b}</code></p>)}</details>}
        </details>}</>}
      </article>}
    </>}
  </section>;
}
