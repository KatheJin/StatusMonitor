import { HistoryGrants } from "./HistorySharing";
import { AssistantPanel } from "./AssistantPanel";
import { useEffect, useRef, useState } from "react";
import {
  Activity,
  ArrowRight,
  ChevronRight,
  Database,
  FileDown,
  Globe2,
  History as HistoryIcon,
  KeyRound,
  Radio, SlidersHorizontal,
  Monitor,
  ScanLine,
  Settings2,
  Share2,
  ShieldCheck,
} from "lucide-react";
import { languages, tr, type Lang } from "./i18n";
import { networkWords, stageDetails, type Sample } from "./NetworkDiagnostics";
import { NetworkAssessment } from "./NetworkAssessment";
import { Symptoms, Toolbox, type Action } from "./Symptoms";
import { QualityHome } from "./Quality";
import { Monitoring } from "./Monitoring";
import { McpConfig } from "./McpConfig";
import { ControlPanel, useControl } from "./ControlPanel";
import { NetworkAdvice } from "./NetworkAdvice";
import { NetworkProductAdvice } from "./NetworkProductAdvice";
import { PairResults, RemoteTests } from "./RemoteTests";
import { NetworkReference } from "./NetworkReference";
import { desktopCopy } from "./desktopCopy";
import {
  modeKey,
  native,
  request,
  type History,
  type NativeResult,
  type Report,
  type Row,
} from "./desktopData";

const nav = [
  ["overview", Radio],
  ["quick", ScanLine],
  ["historyPage", HistoryIcon],
  ["tools", SlidersHorizontal],
  ["settings", Settings2],
] as const;
type Page = (typeof nav)[number][0] | "monitoring" | "analysis" | "diagnostics" | "references";
const intro = {
  overview: "overviewIntro",
  diagnostics: "diagIntro",
  monitoring: "monitoringIntro",
  historyPage: "historyLead", quick:"quickIntro", tools:"toolsIntro",
  analysis: "analysisIntro",
  references: "refIntro",
  settings: "settingsIntro",
};
const modes = ["lab", "gateway", "internet-once", "vpn-once", "proxy", "lab-proxy", "website"];
const scopeKeys = ["labScope", "gatewayScope", "publicScope", "vpn-onceScope", "proxyScope", "proxyLabScope", "siteScope"];
const preferred = (): Lang =>
  navigator.language.startsWith("zh") ? "zh-CN" : navigator.language.startsWith("ja") ? "ja-JP" : "en-US";

function stageReading(key: string, sample: Sample, t: (key: string) => string) {
  if (sample.samples)
    return sample.samples.map((row) => (
      <span key={row.target}>
        {t(row.target)} · {t(row.outcome)} {row.status}
      </span>
    ));
  if (key === "icmp" && sample.attempts != null)
    return t("replies") + " · " + (sample.replies ?? "—") + " / " + sample.attempts;
  if (key === "dns" && sample.targets)
    return Object.entries(sample.targets).map(([target, row]) => (
      <span key={target}>
        {t(target)} · {t(row.outcome)}
      </span>
    ));
  return (
    t(sample.outcome ?? sample.quality ?? "completeStage") +
    (sample.status == null ? "" : " · " + sample.status)
  );
}

export function DesktopApp() {
  const [page, show] = useState<Page>("overview"),
    [lang, language] = useState<Lang>(preferred);
  const control = useControl(lang, page);
  const [assistantChecking,setAssistantChecking]=useState(false);
  const [problem,pick]=useState(0),[setup,configure]=useState(false);
  const [windowRange,zoom]=useState<[number,number]>(),[evening,compareEvening]=useState(false);
  const [findTime,locate]=useState(false),[legacy,legacyMode]=useState("host");
  const [testId,identify]=useState("");
  const [h, history] = useState<History>(),
    [run, report] = useState<Report>(),
    [selected, select] = useState("");
  const [tick, refresh] = useState(0),
    [failure, fail] = useState(false),
    [message, notify] = useState(""),
    [busy, working] = useState(false);
  const [info, device] = useState<NativeResult>({}),
    [mode, choose] = useState("lab");
  const [adapters, interfaces] = useState<{ index: number; up: boolean }[]>([]),
    [index, adapter] = useState(""),
    [scheme, protocol] = useState("http"),
    [port, proxyPort] = useState("");
  const [ids, chooseIds] = useState<string[]>([]);
  const loadedLang = useRef(false),
    shareEdited = useRef(false);
  const [site, setSite] = useState("");
  const [settingsFocus, setSettingsFocus] = useState("");
  const [advanced, setAdvanced] = useState(false);
  const [showSaved, viewSaved] = useState(false);
  const main = useRef<HTMLElement>(null),
    initial = useRef(true),
    submitting = useRef(false);
  const t = (key: string) =>
    (desktopCopy[key] ?? networkWords[key])?.[languages.indexOf(lang)] ?? tr(lang, key);
  const date = (row: Row) =>
    new Intl.DateTimeFormat(lang, { dateStyle: "medium", timeStyle: "short" }).format(new Date(row.started));
  const latest = h?.items[0],
    active = latest?.state === "running",
    scope =
      mode === "vpn-once"
        ? "vpn-once:" + index
        : mode === "proxy"
          ? "proxy:" + scheme + "://127.0.0.1:" + port
          : mode;
  const [clock, setClock] = useState(Date.now);
  useEffect(() => {
    if (!h || h.available_after * 1000 <= Date.now()) return;
    const timer = window.setInterval(() => {
      if (!document.hidden) {
        setClock(Date.now());
        if (h.available_after * 1000 <= Date.now()) window.clearInterval(timer);
      }
    }, 1000);
    return () => window.clearInterval(timer);
  }, [h?.available_after]);
  const secondsLeft = Math.max(0, Math.ceil((h?.available_after ?? 0) - clock / 1000));
  const wait = secondsLeft > 0;
  const canStart =
    h &&
    !busy &&
    !active &&
    !wait &&
    (mode !== "website" || /^https:\/\/[^\s]+$/i.test(site.trim())) &&
    (mode !== "vpn-once" || adapters.some((a) => a.up && String(a.index) === index)) &&
    (mode !== "proxy" || (/^[1-9][0-9]{0,4}$/.test(port) && +port <= 65535));
  useEffect(() => {
    const stop = new AbortController();
    let timer: ReturnType<typeof setTimeout>;
    let retryMs = 1200;
    async function load() {
      try {
        const data = await request<History>("history", stop.signal);
        if (stop.signal.aborted) return;
        history(data);
        if (!loadedLang.current) {
          loadedLang.current = true;
          if (data.language && languages.includes(data.language)) language(data.language);
        }
        if (!shareEdited.current) chooseIds(data.shared);
        const id = selected || data.items[0]?.id;
        const detail = id ? await request<Report>("run?id=" + id, stop.signal) : undefined;
        if (stop.signal.aborted) return;
        report(detail);
        fail(false);
        retryMs = 1200;
        if (data.items[0]?.state === "running" || data.available_after * 1000 > Date.now())
          timer = setTimeout(
            load,
            data.items[0]?.state === "running"
              ? 1400
              : Math.max(200, data.available_after * 1000 - Date.now() + 100),
          );
      } catch {
        if (!stop.signal.aborted) {
          fail(true);
          timer = setTimeout(load, retryMs);
          retryMs = Math.min(8000, retryMs * 2);
        }
      }
    }
    void load();
    return () => {
      stop.abort();
      clearTimeout(timer);
    };
  }, [tick, selected]);
  useEffect(() => {
    document.documentElement.lang = lang;
  }, [lang]);
  useEffect(() => {
    void native("info", lang)
      .then(device)
      .catch(() => {});
  }, [lang, tick]);
  useEffect(() => {
    if (initial.current) {
      initial.current = false;
      return;
    }
    main.current?.focus();
    main.current?.scrollTo(0, 0);
  }, [page]);
  function go(p: Page) {
    viewSaved(false);
    configure(false);zoom(undefined);compareEvening(false);locate(false);
    identify("");
    notify("");
    if (p === "overview") select("");
    show(p);
  }
  function inspect(span?:[number,number]){
    go("historyPage");zoom(span);
  }
  function symptom(i:number){pick(i);go("quick")}
  function act(a:Action){
    if(a==="setup"){go("overview");configure(true)}
    else if(a==="reports"||a==="evening"){go("historyPage");compareEvening(a==="evening");locate(a==="reports")}
    else if(a==="analysis"||a==="references")go(a);
    else if(a==="monitoring"||a==="host"){legacyMode(a==="host"?"host":"public");go("monitoring")}
    else {selectMode(a);select("");go("diagnostics")}
  }
  function settingsAt(id: string) {
    go("settings");
    setSettingsFocus(id);
  }
  useEffect(() => {
    if (page !== "settings" || !settingsFocus) return;
    document.getElementById(settingsFocus)?.focus();
    setSettingsFocus("");
  }, [page, settingsFocus]);
  function open(row: Row, p: Page) {
    report(undefined);
    select(row.id);
    refresh((v) => v + 1);
    go(p);
    viewSaved(p === "diagnostics");
  }
  async function host(action: string, value = "", locale = lang) {
    if (submitting.current) return;
    submitting.current = true;
    working(true);
    notify("");
    try {
      const result = await native(action, locale, value);
      if (result.cancelled) return;
      if (action === "adapters") {
        const found = result.adapters ?? [];
        interfaces(found);
        adapter("");
        notify(found.some((x) => x.up) ? "" : "noAdapter");
      } else {
        if (action === "share") shareEdited.current = false;
        notify(result.state === "unavailable" ? "importFailed" : action === "export" ? "exported" : "saved");
      }
      refresh((v) => v + 1);
    } catch {
      notify(action === "export" ? "exportFailed" : "failed");
    } finally {
      submitting.current = false;
      working(false);
    }
  }
  async function start() {
    if (!canStart || submitting.current) return;
    submitting.current = true;
    working(true);
    notify("");
    try {
      const result = mode === "website"
        ? {id:(await native("compareWebsite", lang, JSON.stringify({url:site.trim(),node:"",bound:null,consent:true}))).run}
        : await request<{ id: string }>(
        "start?path=" + encodeURIComponent(scope),
        undefined,
        scope,
      );
      if (!result.id) throw Error("missing_run");
      identify(result.id);
      select(result.id);
      report(undefined);
      refresh((v) => v + 1);
    } catch {
      notify("failed");
    } finally {
      submitting.current = false;
      working(false);
    }
  }
  function selectMode(value: string) {
    identify("");
    choose(value);
    notify("");
  }
  function table(items: Row[]) {
    return items.length ? (
      <table className="record-table">
        <thead>
          <tr>
            <th>{t("date")}</th>
            <th>{t("targetPlace")}</th>
            <th>{t("state")}</th>
          </tr>
        </thead>
        <tbody>
          {items.map((row) => (
            <tr key={row.id}>
              <td>
                <button
                  className="record"
                  onClick={() => open(row, "diagnostics")}
                  aria-label={t("report") + " · " + date(row) + " · " + t(modeKey(row.profile))}
                >
                  {date(row)}
                  <ChevronRight size={13} />
                </button>
              </td>
              <td>{row.website || t(modeKey(row.profile))}
                <small className="record-outcome">{row.node ? t("thisPC") + " · " + row.node : t("thisPC")}</small></td>
              <td>
                {t(row.state)}
                {row.outcome && (
                  <small className="record-outcome">
                    {t(
                      row.outcome === "both_responded" && row.profile === "lab" ? "both_local" : row.outcome,
                    )}
                  </small>
                )}
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    ) : (
      <div className="empty">
        <HistoryIcon />
        <span>{h ? t("empty") : t("working")}</span>
      </div>
    );
  }
  const chosenRun = run && (!selected || run.id === selected) ? run : undefined;
  const dnsRows=Object.values(chosenRun?.evidence.dns?.targets??{});
  const pathsSkipped=["target","control"].every(k=>chosenRun?.evidence[k]?.quality==="skipped");
  const dnsHint=pathsSkipped && dnsRows.length>0 ?
    dnsRows.every(r=>r.outcome==="resolver_timeout")?"dnsDeadlineHint":
    dnsRows.every(r=>r.outcome==="unavailable")?"dnsWorkerHint":null:null;
  const localSite = chosenRun?.profile === "website";
  return (
    <div className="shell">
      <aside>
        <div className="product-name"><Activity size={19} strokeWidth={2.25} aria-hidden="true"/>Status Monitor</div>
        <nav aria-label="Status Monitor">
          {nav.map(([key, Icon]) => (
            <button
              key={key}
              aria-current={(["analysis","references","diagnostics","monitoring"].includes(page)?"tools":page) === key ? "page" : undefined}
              title={t(key)}
              onClick={() => go(key)}
            >
              <Icon size={19} />
              <span>{t(key)}</span>
            </button>
          ))}
        </nav>
        <div className="device">
          <Monitor size={19} />
          <div>
            <b>Windows</b>
            <small>{t("localWorkspace")}</small>
          </div>
        </div>
      </aside>
      <main ref={main} tabIndex={-1}>
        {page!=="overview"&&<header className="page-head">
          <div>
            <h1>{t(page)}</h1>
            <p>{t(intro[page])}</p>
          </div>
        </header>}
        <AssistantPanel page={page} lang={lang} onChecking={setAssistantChecking} monitor={()=>go("overview")}/>
        {page==="quick"&&<Symptoms lang={lang} choice={problem} pick={pick} act={act}/>}
        {page==="tools"&&<Toolbox lang={lang} act={act}/>}
        {failure && (
          <p role="alert">
            {t("failed")} <button onClick={() => refresh((v) => v + 1)}>{t("refresh")}</button>
          </p>
        )}
        {message && (
          <p className="notice" role="status">
            {t(message)}
          </p>
        )}
        {page === "overview" && (
          <>
            <QualityHome lang={lang} setup={setup} history={inspect} external={assistantChecking || control.view.external || control.unreadable}
              control={<ControlPanel lang={lang} model={control} t={t}/>}/>
            <Symptoms short lang={lang} choice={problem} pick={symptom} act={act}/>
            <div className="single-links">
            <button onClick={()=>act("lab")}><ScanLine size={15}/>{t("choose")}</button>
            <details className="observation panel">
              <summary>{t("lastTitle")}</summary>
              <div className="section-title">
                {latest && (
                  <button onClick={() => open(latest, "diagnostics")}>
                    {t("report")}
                    <ChevronRight size={14} />
                  </button>
                )}
              </div>
              <p className="meta">
                {latest
                  ? date(latest) + " · " + t(modeKey(latest.profile)) + " · " + t(latest.state)
                  : t(h ? "notMeasured" : "working")}
              </p>
              <div className="vitals">{([
                ["latencyMetric",chosenRun?.evidence.icmp?.median_rtt_ms,"ms"],
                ["lossMetric",chosenRun?.evidence.icmp?.echo_loss_pct,"%"],
                ["responseMetric",chosenRun?.evidence.target?.timings?.first_byte_ms,"ms"],
              ] as const).map(([name,n,unit])=><figure key={name}>
                <figcaption>{t(name)}</figcaption><strong>{typeof n==="number"?n.toLocaleString(lang,{maximumFractionDigits:1}):"—"} <small>{unit}</small></strong>
                {typeof n==="number" && unit==="%" ? <meter aria-label={t(name)} min={0} max={100} value={n}/> :
                  <small>{typeof n==="number"?t("lastMeasured"):t("notMeasured")}</small>}
              </figure>)}</div>
              <dl className="readings">
                {(latest?.profile.includes("/") && chosenRun?.id === latest.id
                  ? chosenRun.stages.filter((key) => !["environment", "summary"].includes(key))
                  : ["target", "control", "icmp"]
                ).map((key) => {
                  const sample = chosenRun?.id === latest?.id ? chosenRun?.evidence[key] : undefined;
                  return (
                    <div key={key}>
                      <dt>{t(key)}</dt>
                      <dd>
                        {sample
                          ? stageReading(key, sample, t)
                          : t(
                              failure
                                ? "missing"
                                : !h || (latest && !chosenRun)
                                  ? "working"
                                  : latest
                                    ? "missing"
                                    : "notMeasured",
                            )}
                      </dd>
                    </div>
                  );
                })}
              </dl>
              {latest?.profile.startsWith("lab") || !latest ? (
                <p className="scope-note">{t("offlineLimit")}</p>
              ) : null}
            </details></div>
          </>
        )}
        {page === "monitoring" && <Monitoring lang={lang} t={t} initialScope={legacy} />}
        {page === "historyPage" && <>
          <Monitoring lang={lang} t={t} reports initial={windowRange} evening={evening} findTime={findTime}/>
          <section className="panel">
            <div className="section-title">
              <h2>{t("records")}</h2>
              <small>{h?.items.length ?? "—"} / 20</small>
            </div>
            {table(h?.items ?? [])}
          </section>
        </>}
        {page === "diagnostics" && (
          <>
            {!showSaved && <div className="back-actions"><button onClick={()=>go("monitoring")}><Activity size={14}/> {t("checkupLink")}</button></div>}
            {showSaved ? (
              <div className="back-actions">
                <button onClick={() => go("historyPage")}>{t("historyPage")}</button>
                <button onClick={() => viewSaved(false)}>{t("choose")}</button>
              </div>
            ) : (
              <section className="panel launcher">
                <div className="section-title">
                  <h2>{t("chooseMode")}</h2>
                  <ScanLine />
                </div>
                <label className="field">
                  {t("mode")}
                  <select value={mode} onChange={(e) => selectMode(e.target.value)} disabled={busy || active}>
                    {modes.map((m) => (
                      <option key={m} value={m}>
                        {t("choice_" + m)}
                      </option>
                    ))}
                  </select>
                </label>
                {mode === "website" && <label className="field">{t("siteAddress")}
                  <input type="url" maxLength={256} placeholder="https://example.org/" value={site}
                    disabled={busy || active} onChange={e=>setSite(e.target.value)} /></label>}
                {mode === "vpn-once" && (
                  <div className="fields">
                    <button disabled={busy} onClick={() => void host("adapters")}>
                      {t("detect")}
                    </button>
                    <label>
                      {t("adapter")}
                      <select
                        value={index}
                        onChange={(e) => {
                          adapter(e.target.value);
                        }}
                      >
                        <option value="">—</option>
                        {adapters
                          .filter((a) => a.up)
                          .map((a) => (
                            <option key={a.index}>{a.index}</option>
                          ))}
                      </select>
                    </label>
                  </div>
                )}
                {mode === "proxy" && (
                  <div className="fields">
                    <label>
                      {t("protocol")}
                      <select
                        value={scheme}
                        onChange={(e) => {
                          protocol(e.target.value);
                        }}
                      >
                        <option value="http">HTTP CONNECT</option>
                        <option value="socks5h">SOCKS5H</option>
                      </select>
                    </label>
                    <label>
                      127.0.0.1 · {t("port")}{" "}
                      <input
                        value={port}
                        maxLength={5}
                        inputMode="numeric"
                        onChange={(e) => {
                          proxyPort(e.target.value);
                        }}
                      />
                    </label>
                  </div>
                )}
                <div className="scope">
                  <ShieldCheck size={20} />
                  <div>
                    <b>{t("scope")}</b>
                    <p>{t(scopeKeys[modes.indexOf(mode)])}</p>
                  </div>
                </div>
                <button className="primary" disabled={!canStart} onClick={() => void start()}>
                  <ScanLine size={16} />
                  {active ? t("running") : wait ? t("cooldown") + " · " + secondsLeft + " s" : t(mode === "lab" ? "start" : "contactOnce")}
                </button>
              </section>
            )}
            {chosenRun && (
              <section className="panel result">
                <div className="section-title">
                  <h2>{t(showSaved||chosenRun.id===testId||chosenRun.state==="running"?"result":"previousResult")}</h2>
                  <span className="state" data-kind={chosenRun.state}>{t(chosenRun.state)}</span>
                </div>
                <PairResults report={chosenRun} lang={lang} t={t}/>
                <p className="meta">
                  {date(chosenRun)} · {chosenRun.website || t(modeKey(chosenRun.profile))} {chosenRun.node} {localSite ? "· " + t("thisPC") : ""}
                </p>
                {chosenRun.evidence.comparison ? <div className="actions"><button onClick={()=>go("analysis")}>{t("localAdvice")}</button>
                  <button title={t("exportNote")} disabled={busy} onClick={() => void host("export", chosenRun.id)}><FileDown size={16}/>{t("saveReport")}</button></div> : <>
                <h3>{chosenRun.assessment ? t(chosenRun.assessment.summary) : t(chosenRun.state)}</h3>
                {dnsHint&&<p className="notice">{t(dnsHint)}</p>}
                {chosenRun.profile.startsWith("lab") && <p>{t("offlineLimit")}</p>}
                {chosenRun.assessment && (
                  <>
                    <p>{t("unknownRoot")}</p>
                    <p>
                      <b>{t("nextStep")}</b> · {t(chosenRun.assessment.next_check)}
                    </p>
                    <div className="actions">
                      <button onClick={() => go("analysis")}>
                        {t("localAdvice")}
                        <ArrowRight size={15} />
                      </button>
                      <button title={t("exportNote")} disabled={busy} onClick={() => void host("export", chosenRun.id)}>
                        <FileDown size={16} />
                        {t("saveReport")}
                      </button>
                    </div>
                  </>
                )}
                <details open={chosenRun.state === "running" ? true : undefined}>
                  <summary>
                    {t("stagesTitle")} · {Object.keys(chosenRun.evidence).length}/{chosenRun.stages.length}
                  </summary>
                  {chosenRun.stages.map((key) => {
                    const measurement = chosenRun.evidence[key];
                    return (
                      <div className="stage" key={key}>
                        <b>{t(key)}</b>
                        <div className="stage-values">
                          {!measurement
                            ? t(chosenRun.state === "running" ? "pending" : "missing")
                            : key === "summary"
                              ? t(
                                  measurement.code === "both_responded" && chosenRun.profile === "lab"
                                    ? "both_local"
                                    : (measurement.code ?? "insufficient"),
                                )
                              : stageReading(key, measurement, t)}
                        </div>
                      </div>
                    );
                  })}
                </details>
                </>}
                <details>
                  <summary>{t("technical")}</summary>
                  {chosenRun.stages
                    .filter((key) => key !== "summary" && chosenRun.evidence[key])
                    .map((key) => (
                      <details key={key}>
                        <summary>{t(key)}</summary>
                        <div className="stage-values">{stageDetails(key, chosenRun.evidence[key], t)}</div>
                      </details>
                    ))}
                  {!chosenRun.evidence.comparison && chosenRun.assessment && <NetworkAssessment a={chosenRun.assessment} t={t} />}
                  <details>
                    <summary>{t("rawEvidence")}</summary>
                    <pre>{JSON.stringify(chosenRun, null, 2)}</pre>
                  </details>
                </details>
              </section>
            )}
          </>
        )}
        {page === "analysis" && (
          <>
            <section className="panel">
              <label className="field">
                {t("selected")}
                <select value={chosenRun?.id ?? ""} onChange={(e) => select(e.target.value)}>
                  {!h?.items.length && <option value="">—</option>}
                  {h?.items.map((row) => (
                    <option key={row.id} value={row.id}>
                      {date(row)} · {row.website || t(modeKey(row.profile))}
                    </option>
                  ))}
                </select>
              </label>
              {chosenRun?.evidence.comparison ? <PairResults report={chosenRun} lang={lang} t={t}/> :
               chosenRun?.assessment ? <div className="guidance-summary"><h2>{t(chosenRun.assessment.summary)}</h2>
                <p>{t("unknownRoot")}</p><p><b>{t("nextStep")}</b> · {t(chosenRun.assessment.next_check)}</p></div> : <p>{t("chooseReport")}</p>}
            </section>
            {chosenRun?.assessment && !chosenRun.evidence.comparison && (
              <>
                <NetworkAdvice desktop key={chosenRun.id} id={chosenRun.id} lang={lang} translate={t} />
                {info.simulation && <p className="notice">{t("mockMode")}</p>}
                {!info.configured && !info.simulation && !dnsHint && chosenRun.evidence.summary?.code !== "insufficient" && <button onClick={()=>settingsAt("ai-settings")}>{t("keySetupLink")}</button>}
                <NetworkProductAdvice
                  key={chosenRun.id + "product" + lang}
                  desktop
                  insufficient={Boolean(dnsHint) || chosenRun.evidence.summary?.code === "insufficient"}
                  readOnly={chosenRun.restored}
                  id={chosenRun.id}
                  lang={lang}
                  translate={t}
                />
              </>
            )}
          </>
        )}
        {page === "references" && (
          <>
            <RemoteTests openSettings={()=>settingsAt("node-settings")} lang={lang} t={t} report={chosenRun} cooldown={secondsLeft} started={id=>{select(id);report(undefined);refresh(v=>v+1)}}/>
            <details className="panel"><summary>{t("imports")}</summary>
            <section>
              <Globe2 className="accent" />
              <h2>{t("references")}</h2>
              <p>{t("pastHint")}</p>
              <div className="actions">
                <button disabled={busy} onClick={() => void host("pilot")}>
                  {t("importPilot")}
                </button>
                <button disabled={busy} onClick={() => void host("pair")}>
                  {t("importPair")}
                </button>
              </div>
            </section>
            <NetworkReference t={t} tick={tick} expanded /></details>
          </>
        )}
        {page === "settings" && (
          <>
            <section className="panel">
              <h2>{t("generalSettings")}</h2>
              <label className="field">
                {t("lang")}
                <select
                  aria-label="Language"
                  value={lang}
                  onChange={(e) => {
                    const l = e.target.value as Lang;
                    language(l);
                    void host("language", "", l);
                  }}
                >
                  {languages.map((l, i) => (
                    <option key={l} value={l}>
                      {["简体中文", "日本語", "English"][i]}
                    </option>
                  ))}
                </select>
              </label>
            </section>
            <details className="panel other-clients" open={control.view.enabled || undefined}>
              <summary>{["高级 · 连接其他 AI 客户端","詳細設定 · 他の AI クライアントを接続",
                "Advanced · Connect other AI clients"][languages.indexOf(lang)]}</summary>
              <ControlPanel lang={lang} model={control} settings client={info.client} t={t}/>
            </details>
            <div tabIndex={-1} id="node-settings"><RemoteTests settings lang={lang} t={t} cooldown={secondsLeft} started={()=>{}}/></div>
            <section className="panel"><h2><Database/>{t("dataManagement")}</h2>
              <p>{t(info.installed ? "retentionHint" : "portableHint")}</p>
              <div className="actions">{["backup","restore","maintenance","uninstall"].map(action=>
                <button key={action} disabled={busy||active||(!info.installed&&["maintenance","uninstall"].includes(action))}
                  onClick={()=>void host(action)}>{t(action)}</button>)}</div></section>
            <section className="panel" id="ai-settings" tabIndex={-1}>
              <div className="section-title">
                <h2>
                  <KeyRound />
                  {t("keyTitle")}
                </h2>
                <span className="state">{t(info.configured ? "keySet" : "keyNone")}</span>
              </div>
              <p>{t("keyHint")}</p>
              <div className="actions">
                <button disabled={busy} onClick={() => void host("key")}>
                  {t(info.configured ? "keyReplace" : "keySave")}
                </button>
                <button disabled={busy || (!info.configured && !info.stagedKey)} onClick={() => void host("forget")}>
                  {t("keyRemove")}
                </button>
              </div>
              <p className="meta">{t("otherModels")}</p>
            </section>
            <section className="panel">
              <HistoryGrants lang={lang} client={info.client}/>
              <button aria-expanded={advanced} onClick={()=>setAdvanced(!advanced)}>{t("advancedSettings")}</button>
              {advanced && <><h2>
                <Share2 />
                {t("mcpTitle")}
              </h2>
              <p>{t("mcpHint")}</p>
              {(h?.items ?? [])
                .filter((r) => r.state !== "running")
                .map((r) => (
                  <label className="check" key={r.id}>
                    <input
                      type="checkbox"
                      checked={ids.includes(r.id)}
                      disabled={busy || (!ids.includes(r.id) && ids.length >= 8)}
                      onChange={(e) => {
                        shareEdited.current = true;
                        chooseIds(e.target.checked ? [...ids, r.id] : ids.filter((id) => id !== r.id));
                      }}
                    />
                    {date(r)} · {t(modeKey(r.profile))}
                  </label>
                ))}
              <div className="actions">
                <button
                  disabled={busy || !shareEdited.current}
                  onClick={() => void host("share", JSON.stringify(ids))}
                >
                  {t("apply")}
                </button>
                <button disabled={busy || !h?.shared.length} onClick={() => void host("share", "[]")}>
                  {t("revoke")}
                </button>
                <small>
                  {t("sharing")} · {h?.shared.length ?? "—"}/8
                </small>
              </div>
              {info.client && (
                <details>
                  <summary>{t("config")}</summary>
                  <McpConfig client={info.client} t={t} />
                </details>
              )}
              </>}
            </section>
          </>
        )}
      </main>
      <footer className="status-line">
        <span>
          <Database size={13} />
          {t("onDevice")}
        </span>
        <span>{failure ? t("failed") : active ? t("running") : ""}</span>
        <span>{lang}</span>
      </footer>
    </div>
  );
}
