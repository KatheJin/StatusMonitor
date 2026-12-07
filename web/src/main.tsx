import { useEffect, useState } from "react";
import { createRoot } from "react-dom/client";
import {
  Activity,
  BookOpen,
  CalendarDays,
  ChevronRight,
  Clock3,
  GitBranch,
  Globe2,
  Layers3,
  LayoutDashboard,
  LockKeyhole,
  Menu,
  Network,
  Radio,
  RefreshCw,
  Server,
  Settings2,
  Sparkles,
  TriangleAlert,
} from "lucide-react";
import "@fontsource/inter/latin-400.css";
import "@fontsource/inter/latin-500.css";
import "@fontsource/inter/latin-600.css";
import "@fontsource/inter/latin-700.css";
import "@fontsource/ibm-plex-mono/latin-400.css";
import "./style.css";
import { EventDiagnosis, SavedDiagnoses } from "./EventDiagnosis";
import { NetworkDiagnostics } from "./NetworkDiagnostics";
import { languages, tr, type Lang } from "./i18n";
import { shiftUtc, staleSnapshot, type EventRow, type Meta, type Summary } from "./model";
import { Notice, Overview, useData } from "./widgets";
import {
  Diagnostics,
  Events,
  Hosts,
  Knowledge,
  Monitors,
  Settings,
} from "./pages";

const menu = {
  overview: LayoutDashboard,
  monitors: Radio,
  host: Network,
  netRun: Activity,
  anomalies: TriangleAlert,
  diagnostics: Sparkles,
  knowledge: BookOpen,
  settings: Settings2,
};
type Page = keyof typeof menu;
const getPage = (): Page => {
  const hash = location.hash.slice(1);
  return Object.hasOwn(menu, hash) ? (hash as Page) : "overview";
};
const utc = (ms: number) => new Date(ms).toISOString();
function App() {
  const [page, setPage] = useState<Page>(getPage),
    [mobile, setMobile] = useState(false);
  const [lang, setLanguage] = useState<Lang>(() => {
    const v = localStorage.getItem("dashboard-lang") as Lang;
    return languages.includes(v) ? v : "zh-CN";
  });
  const setLang = (l: Lang) => {
    setLanguage(l);
    localStorage.setItem("dashboard-lang", l);
  };
  const t = (k: string) => tr(lang, k);
  useEffect(() => {
    document.documentElement.lang = lang;
    document.title = t(page) + " · Status Monitor";
  }, [lang, page]);
  useEffect(() => {
    const change = () => {
      setPage(getPage());
      setMobile(false);
    };
    window.addEventListener("hashchange", change);
    return () => window.removeEventListener("hashchange", change);
  }, []);
  function go(p: Page) {
    location.hash = p;
    setMobile(false);
  }
  const [tick, setTick] = useState(0),
    [id, setId] = useState(0),
    [ver, setVer] = useState(0),
    [interval, setInterval] = useState("h1");
  const [custom, setCustom] = useState<[string, string] | null>(null),
    [draft, setDraft] = useState<[string, string]>(["", ""]),
    [editing, setEditing] = useState(false),
    [bad, setBad] = useState(false);
  const meta = useData<Meta>("workspace", tick),
    env = meta.box,
    ws = env?.data;
  const [lastSource, setLastSource] = useState(env?.source);
  useEffect(() => {
    if (ws?.active_network && !location.hash) location.replace("#netRun");
  }, [ws?.active_network]);
  useEffect(() => {
    if (env) setLastSource(env.source);
  }, [env?.source]);
  const production = (env?.source ?? lastSource) === "production";
  const [selectedTicket,setTicket] = useState("");
  const [previewScope,setPreviewScope] = useState("");
  const [journalKnown,setJournalKnown] = useState(false);
  useEffect(()=>{ if(ws) setJournalKnown(!!ws.diagnostic_journal); },[ws]);
  const [auto, setAuto] = useState(true);
  const [clockNow, setClockNow] = useState(Date.now);
  useEffect(() => {
    if (!production) return;
    const timer = window.setInterval(() => {
      setClockNow(Date.now());
      if (auto && !document.hidden) setTick((v) => v + 1);
    }, 60000);
    return () => window.clearInterval(timer);
  }, [production, auto]);
  const stale = staleSnapshot(ws?.bridge?.freshness, env?.as_of, clockNow);
  const monitor = ws?.monitors.find((m) => m.id === id) || ws?.monitors[0];
  const revision = monitor?.revisions.includes(ver)
    ? ver
    : monitor?.revisions[0];
  const end = ws?.end ? Date.parse(ws.end) : 0,
    floor = ws?.start ? Date.parse(ws.start) : 0;
  const width = interval === "h1" ? 3600000 : interval === "h3" ? 10800000 : Infinity;
  const dates =
    interval === "custom" && custom
      ? custom
      : [
          ws?.end && end - width > floor ? shiftUtc(ws.end, -width) : ws?.start ?? utc(0),
          ws?.end ?? utc(0),
        ];
  const query = new URLSearchParams({
    monitor: String(monitor?.id),
    revision: String(revision),
    start: dates[0],
    end: dates[1],
    ...(production && env?.as_of ? { as_of: env.as_of } : {}),
  }).toString();
  const scoped = !["knowledge", "settings", "netRun"].includes(page);
  const result = useData<Summary>(
    env && scoped && monitor ? "summary?" + query : null,
    tick,
  );
  const s = result.box?.data;
  function select(mid: number) {
    setId(mid);
    setVer(0);
  }
  function inspect(e: EventRow) {
    setCustom([
      Date.parse(e.at) - 60000 <= floor ? ws!.start! : shiftUtc(e.at, -60000),
      Date.parse(e.at) + 60000 >= end ? ws!.end! : shiftUtc(e.at, 60000),
    ]);
    setInterval("custom");
    setEditing(false);
    go("diagnostics");
  }
  function timeChoice(v: string) {
    if (v === "custom") {
      setDraft([dates[0].slice(0, 16), dates[1].slice(0, 16)]);
      setEditing(true);
      setBad(false);
    } else {
      setInterval(v);
      setEditing(false);
    }
  }
  const sub: Record<Page, string> = {
    overview: "overviewSub",
    monitors: "monitorsSub",
    host: "hostSub",
    netRun: "netRunSub",
    anomalies: "anomaliesSub",
    diagnostics: "diagnosticsSub",
    knowledge: "knowledgeSub",
    settings: "settingsSub",
  };
  return (
    <div className="app">
      {mobile && (
        <button
          className="scrim"
          aria-label={t("menu")}
          onClick={() => setMobile(false)}
        />
      )}
      <aside className={mobile ? "open" : ""}>
        <a className="brand" href="#overview">
          <span className="brandmark">
            <Activity size={25} strokeWidth={2.4} />
          </span>
          <span>Status Monitor</span>
        </a>
        <div className="workspace">
          <div className="workspace-icon">
            <Layers3 size={17} />
          </div>
          <div>
            <b>{t("local")}</b>
            <small>{t("workspace")}</small>
          </div>
          <LockKeyhole size={12} />
        </div>
        <nav>
          {(
            [
              ["observe", ["overview", "monitors", "host", "anomalies"]],
              ["investigate", [...(ws?.active_network ? ["netRun"] : []), "diagnostics", "knowledge"]],
              ["preferences", ["settings"]],
            ] as [string, Page[]][]
          ).map(([section, list]) => (
            <div key={section}>
              <p>{t(section)}</p>
              {list.map((k) => {
                const Icon = menu[k];
                return (
                  <a
                    key={k}
                    href={"#" + k}
                    className={k === page ? "active" : ""}
                    aria-current={k === page ? "page" : undefined}
                  >
                    <Icon size={17} />
                    {t(k)}
                    {k === page && <i />}
                  </a>
                );
              })}
            </div>
          ))}
        </nav>
        <footer>
          <div className="footer-mark">
            <LockKeyhole size={15} />
          </div>
          <div>
            <b>{t(page === "netRun" && ws?.active_network ? "localRuns" : "boundary")}</b>
            <small>dashboard-v1</small>
          </div>
        </footer>
      </aside>
      <main>
        <header className="topbar">
          <button
            className="mobile-toggle icon"
            onClick={() => setMobile(!mobile)}
            aria-label={t("menu")}
          >
            <Menu size={20} />
          </button>
          <div className="breadcrumb">
            <span>{t("workspace")}</span>
            <ChevronRight size={14} />
            <b>{t(page)}</b>
          </div>
          <div className="top-right">
            <span className="source-badge">
              <i />
              {env || lastSource
                ? t(page === "netRun" && ws?.active_network ? "activeObserver" : (env?.source ?? lastSource)!)
                : t("loading")}
            </span>
            <span className="top-sep" />
            <label className="lang">
              <Globe2 size={15} />
              <select
                value={lang}
                aria-label={t("lang")}
                onChange={(e) => setLang(e.target.value as Lang)}
              >
                {languages.map((l, i) => (
                  <option key={l} value={l}>
                    {["简体中文", "日本語", "English"][i]}
                  </option>
                ))}
              </select>
            </label>
          </div>
        </header>
        <div className="content">
          <div className="heading">
            <div>
              <h1>{t(page === "overview" ? "hero" : page)}</h1>
              <p>{t(sub[page])}</p>
            </div>
            <button className="refresh" onClick={() => setTick(tick + 1)}>
              <RefreshCw size={15} />
              {t("refresh")}
            </button>
          </div>
          {production && env && (
            <div
              className="live-banner"
              role="status"
              data-warning={
                !env.as_of || stale || ws?.bridge?.refresh_result === "failed"
              }
            >
              <div>
                <b>
                  {t(
                    !env.as_of ? "noSnapshot" : stale ? "snapshotOld" : "fresh",
                  )}
                </b>
                {env.as_of && (
                  <time>
                    {t("asof")} · {env.as_of.slice(0, 19).replace("T", " ")} UTC
                  </time>
                )}
                {ws?.bridge?.refresh_result === "failed" && env.as_of && (
                  <span>{t("failedRefresh")}</span>
                )}
              </div>
              <label>
                <input
                  type="checkbox"
                  checked={auto}
                  onChange={(e) => setAuto(e.target.checked)}
                />{" "}
                {t("autoRefresh")}
              </label>
            </div>
          )}
          {page === "netRun" && ws ? (ws.active_network
            ? <NetworkDiagnostics lang={lang} tick={tick} />
            : <p>{t("netDisabled")}</p>) : production && env && !monitor ? null : !ws || !monitor ? (
            <Notice
              lang={lang}
              error={meta.error}
              retry={() => setTick(tick + 1)}
            />
          ) : (
            <>
              {scoped && (
                <>
                  <div className="filters">
                    <div className="scope-select">
                      <Server size={16} />
                      <select
                        aria-label={t("monitor")}
                        value={monitor.id}
                        onChange={(e) => select(+e.target.value)}
                      >
                        {ws.monitors.map((m) => (
                          <option key={m.id} value={m.id}>
                            {m.name}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="revision">
                      <GitBranch />
                      <select
                        aria-label={t("rev")}
                        value={revision}
                        onChange={(e) => setVer(+e.target.value)}
                      >
                        {monitor.revisions.map((v) => (
                          <option key={v} value={v}>
                            rev {v}
                          </option>
                        ))}
                      </select>
                    </div>
                    <div className="range-select">
                      <CalendarDays size={15} />
                      <select
                        value={editing ? "custom" : interval}
                        aria-label={t("range")}
                        onChange={(e) => timeChoice(e.target.value)}
                      >
                        {["h1", "h3", "all", "custom"].map((v) => (
                          <option value={v} key={v}>
                            {t(v)}
                          </option>
                        ))}
                      </select>
                      {interval === "custom" && !editing && (
                        <button
                          className="icon"
                          onClick={() => timeChoice("custom")}
                          aria-label={t("custom")}
                        >
                          <Clock3 size={13} />
                        </button>
                      )}
                    </div>
                    <span className="range-text mono">
                      {dates[0].slice(0, 10)} · {dates[0].slice(11, 16)}–
                      {dates[0].slice(0, 10) !== dates[1].slice(0, 10) &&
                        dates[1].slice(0, 10) + " "}
                      {dates[1].slice(11, 16)} UTC
                    </span>
                  </div>
                  {editing && (
                    <form
                      className="range-form"
                      onSubmit={(e) => {
                        e.preventDefault();
                        const [a, b] = draft.map((v) => Date.parse(v + "Z"));
                        if (
                          !Number.isFinite(a) ||
                          !Number.isFinite(b) ||
                          a < floor ||
                          b > end ||
                          a >= b
                        ) {
                          setBad(true);
                          return;
                        }
                        setCustom([a === floor ? ws.start! : utc(a), utc(b)]);
                        setInterval("custom");
                        setEditing(false);
                        setBad(false);
                      }}
                    >
                      {[0, 1].map((i) => (
                        <label key={i}>
                          {t(i ? "to" : "from")}
                          <input
                            type="datetime-local"
                            required
                            value={draft[i]}
                            onChange={(e) =>
                              setDraft(
                                i
                                  ? [draft[0], e.target.value]
                                  : [e.target.value, draft[1]],
                              )
                            }
                          />
                        </label>
                      ))}
                      <button>{t("apply")}</button>
                      {bad && <span role="alert">{t("invalidRange")}</span>}
                    </form>
                  )}
                </>
              )}
              {page === "knowledge" ? (
                <Knowledge lang={lang} tick={tick} />
              ) : page === "settings" ? (
                <Settings
                  lang={lang}
                  setLang={setLang}
                  source={env!.source}
                  meta={ws}
                />
              ) : !s ? (
                <Notice
                  lang={lang}
                  error={result.error}
                  retry={() => setTick(tick + 1)}
                />
              ) : page === "overview" ? (
                <Overview
                  s={s}
                  lang={lang}
                  go={() => go("anomalies")}
                  inspect={inspect}
                />
              ) : page === "monitors" ? (
                <Monitors
                  s={s}
                  lang={lang}
                  meta={ws}
                  m={monitor}
                  select={select}
                />
              ) : page === "host" ? (
                <Hosts s={s} lang={lang} demo={env!.source === "demo"} />
              ) : page === "anomalies" ? (
                <Events
                  key={query}
                  s={s}
                  lang={lang}
                  query={query}
                  tick={tick}
                  inspect={inspect}
                />
              ) : (
                <Diagnostics
                  key={query}
                  production={production}
                  lang={lang}
                  query={query}
                  tick={tick}
                />
              )}
              <div className="provenance">
                <LockKeyhole size={12} />
                {t("readOnly")}
                <span>·</span>
                {t("asof")}{" "}
                <time className="mono">
                  {env!.as_of?.slice(0, 19).replace("T", " ")} UTC
                </time>
              </div>
            </>
          )}
          {production && page==="diagnostics" && <>
            {previewScope && previewScope!==query && <p role="status">{t("aiChanged")}</p>}
            {monitor && ws && <EventDiagnosis key={query} query={query} lang={lang} journal={!!ws.diagnostic_journal}
              onApproved={setTicket} onPreview={setPreviewScope}/>}
            {(ws?.diagnostic_journal ?? journalKnown) && <SavedDiagnoses lang={lang} tick={tick}
              ticket={selectedTicket} setTicket={setTicket}/>}
          </>}
        </div>
      </main>
    </div>
  );
}

createRoot(document.getElementById("root")!).render(<App />);
