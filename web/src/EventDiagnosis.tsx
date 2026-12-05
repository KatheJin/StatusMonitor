import { useEffect, useState } from "react";
import { ArrowDownToLine, ShieldCheck } from "lucide-react";
import { tr, type Lang } from "./i18n";
import { displaySections, saveFile, type Timeline, type View } from "./model";
import { Panel, useData } from "./widgets";

const base = "/api/dashboard/v1/";
type Selection = { event: string; start: string; end: string; as_of: string };
type Preview = {
  ticket: string; url: string; model: string; sha256: string; body_utf8: string;
  body_bytes: number; max_requests: number; max_output_tokens: number; status: string;
};
type Run = { ticket: string; status: string; selection: Selection };
type Saved = Run & { result: null | {
  view?: View; markdown?: string; reason?: string; simulated?: boolean; requests: number;
  receipt?: { reason?: string; usage: {input_tokens: number|null; output_tokens: number|null; known_cost_usd: number|null};
    attempt_latency_ms: number[] };
}};
async function local<T>(path: string, approve = false): Promise<T> {
  const response = await fetch(base + path, {
    method: approve ? "POST" : "GET", cache: "no-store", credentials:"omit",
    headers: { "X-Dashboard-Client": "dashboard-v1", ...(approve ? {"X-Dashboard-Approval":"one-request"} : {}) },
    signal: AbortSignal.timeout(12000),
  });
  if (!response.ok) throw new Error(String(response.status));
  return response.json();
}

export function EventDiagnosis({query,lang,journal,onApproved,onPreview}: {query:string; lang:Lang; journal:boolean; onApproved:(t:string)=>void; onPreview:(q:string)=>void}) {
  const t=(s:string)=>tr(lang,s);
  const events=useData<Timeline>("timeline?"+query+"&limit=50");
  const [event,setEvent]=useState(""), [preview,setPreview]=useState<Preview|null>(null);
  const [busy,setBusy]=useState(false), [consent,setConsent]=useState(false), [error,setError]=useState("");
  const [ticket,setTicket]=useState("");
  async function act(approve:boolean) {
    setBusy(true); setError("");
    if (!approve) { setPreview(null); setTicket(""); setConsent(false); onPreview(""); }
    try {
      const params=query+"&event="+encodeURIComponent(event);
      if (approve && preview && consent) {
        const row=await local<Run>("ai-approve?"+params+"&ticket="+preview.ticket,true);
        setTicket(row.ticket); setConsent(false); onPreview(""); onApproved(row.ticket);
      } else if (!approve) {
        const next=await local<Preview>("ai-preview?"+params);
        setPreview(next); onPreview(next.max_requests ? query : "");
      }
    } catch(e) { setPreview(null); setConsent(false); setError(e instanceof Error && e.message==="409"?"aiChanged":"aiError"); }
    finally { setBusy(false); }
  }
  const items=events.box?.data.items ?? [];

  return <Panel title={t("aiRag")} sub={t("aiBoundary")} action={<ShieldCheck size={20}/>}>
    <div className="diagnose-controls">
      <label>{t("aiEvent")} <select aria-label={t("aiEvent")} value={event} disabled={busy}
        onChange={e=>{setEvent(e.target.value);setPreview(null);setConsent(false);setTicket("");setError("");onPreview("")}}>
        <option value="">{t("aiChoose")}</option>
        {items.map(e=><option value={e.anchor} key={e.anchor}>{e.at} · {t(e.kind)} · {e.anchor}{e.boundary ? " · "+t("gapClipped") : ""}</option>)}
      </select></label>
      <button onClick={()=>act(false)} disabled={!event || busy}>{t("aiPreview")}</button>
    </div>
    {!items.length && <p className="policy">{t(events.error?"aiError":events.box?"aiNoEvent":"loading")}</p>}
    {(events.box?.data.next || events.box?.data.omitted) ? <p>{t("aiNarrow")}</p> : null}
    {preview && <section className="ai-preview">
      <h3>{t("aiTransfer")}</h3>
      <p>{preview.model} · {preview.body_bytes} B · {t("aiBudget")} {preview.max_requests}</p>
      {preview.max_requests ? <>
        <p className="mono">POST {preview.url} · {t("outputLimit")} {preview.max_output_tokens}</p>
        <details><summary>{t("aiExact")}</summary><pre>{preview.body_utf8}</pre></details>
        <button onClick={()=>saveFile("approved-body.json",preview.body_utf8,"application/json")}>{t("export")} JSON</button>
        <p className="mono">SHA-256 · {preview.sha256}</p>
        <p className="mono">{t("aiTicket")} · {preview.ticket}</p>
        {journal ? <><label><input type="checkbox" checked={consent}
          onChange={e=>setConsent(e.target.checked)} disabled={busy||ticket===preview.ticket}/> {t("aiConsent")}</label>
          <button className="accent" onClick={()=>act(true)} disabled={!consent||busy||ticket===preview.ticket}>{t("aiApprove")}</button></>
          : <p className="policy">{t("aiDisabled")}</p>}
      </> : <p>{t("ai.abstained")}</p>}
    </section>}
    {error && <p role="alert">{t(error)}</p>}
  </Panel>;
}

export function SavedDiagnoses({lang,tick,ticket,setTicket}: {
  lang:Lang; tick:number; ticket:string; setTicket:(value:string)=>void
}) {
  const t=(s:string)=>tr(lang,s);
  const [historyFailed,setHistoryFailed]=useState(false), [resultFailed,setResultFailed]=useState(false);
  const [savedLang,setSavedLang]=useState<Lang>(lang);
  const [history,setHistory]=useState<Run[]>([]),[version,refresh]=useState(0);
  const [saved,setSaved]=useState<Saved|null>(null);
  useEffect(()=>{
    let active=true;
    local<Run[]>("ai-history").then(rows=>{if(active){setHistory(rows);setHistoryFailed(false)}}).catch(()=>{if(active)setHistoryFailed(true)});
    return ()=>{active=false};
  },[tick,version,ticket]);
  useEffect(()=>{
    if (!ticket) setSaved(null);
    if (!ticket) return;
    let active=true;
    local<Saved>("ai-result?ticket="+ticket+"&lang="+lang).then(row=>{if(active){setSaved(row);setSavedLang(lang);setResultFailed(false)}})
      .catch(()=>{if(active)setResultFailed(true)});
    return ()=>{active=false};
  },[ticket,lang,version,tick]);

  useEffect(()=>{
    if (!saved || !["approved","in_flight"].includes(saved.status)) return;
    const timer=window.setInterval(()=>refresh(v=>v+1),4000);
    return ()=>window.clearInterval(timer);
  },[saved?.status]);
  const receipt=saved?.result?.receipt;
  return <Panel title={t("aiHistory")}>
    {(historyFailed || (ticket && resultFailed)) && <p role="alert">{t("aiError")}</p>}
    <section className="ai-history">
      <div className="diagnose-controls"><select aria-label={t("aiHistory")} value={ticket} onChange={e=>setTicket(e.target.value)}>
        <option value="">{t("aiChoose")}</option>{history.map(r=><option key={r.ticket} value={r.ticket}>
          {r.selection.as_of} · {r.selection.event} · {t("ai."+r.status)}</option>)}
      </select><button onClick={()=>refresh(v=>v+1)}>{t("refresh")}</button></div>
    </section>
    {savedLang===lang && saved?.ticket===ticket && saved && <section aria-live="polite"><h3>{t("ai."+saved.status)}</h3>
      <p>{saved.selection.event} · {saved.selection.start} — {saved.selection.end}</p>
      <p className="mono">{t("aiTicket")} · {saved.ticket}</p>
      {["expired","changed"].includes(saved.status) && <p role="alert">{t("aiExpiredHelp")}</p>}
      {saved.result && <p>{t("aiRequests")} {saved.result.requests} · {t("aiTokens")} {receipt?.usage.input_tokens??"—"} / {receipt?.usage.output_tokens??"—"}
        {" · "}{t("aiCost")} {receipt?.usage.known_cost_usd??"—"} USD · {receipt?.attempt_latency_ms?.[0]??"—"} ms</p>}
      {saved.result?.simulated && saved.status!=="simulated" && <p>{t("ai.simulated")}</p>}
      {(receipt?.reason || saved.result?.reason) && <p>{receipt?.reason || saved.result?.reason}</p>}
      {saved.result?.view && <><div className="actions">
        <button onClick={()=>saveFile("diagnosis.md",saved.result!.markdown!,"text/markdown")}><ArrowDownToLine size={15}/>{t("export")} Markdown</button>
        <button onClick={()=>saveFile("diagnosis.json",JSON.stringify(saved,null,2),"application/json")}>{t("export")} JSON</button>
        </div><article className="report-text">{saved.result.view.introduction.map((v,i)=><p key={i}>{v}</p>)}
        {displaySections(saved.result.view).map(s=><details key={s.key} open={["overall","causes","checks"].includes(s.key)}>
          <summary>{s.title}</summary>{s.lines.map((l,i)=><p key={i}>{l}</p>)}</details>)}</article></>}
    </section>}
  </Panel>;
}
