import { useEffect, useState } from "react";
import {
  ArrowDownToLine,
  ArrowUpRight,
  BookOpen,
  ChevronRight,
  Clock3,
  Database,
  FileText,
  GitBranch,
  Globe2,
  Layers3,
  LockKeyhole,
  Monitor as MonitorIcon,
  Search,
  Server,
  Sparkles,
} from "lucide-react";
import { Chart } from "./Chart";
import { EventDiagnosis } from "./EventDiagnosis";
import { tr, type Lang, languages } from "./i18n";
import {
  clock,
  numeric,
  saveFile,
  type Book,
  type Diagnosis,
  type EventRow,
  type Meta,
  type Monitor,
  type Summary,
  type Timeline,
} from "./model";
import { HistoryTable, Notice, Panel, Tag, useData } from "./widgets";

export function Monitors({
  s,
  meta,
  m,
  lang,
  select,
}: {
  s: Summary;
  meta: Meta;
  m: Monitor;
  lang: Lang;
  select: (id: number) => void;
}) {
  const t = (k: string) => tr(lang, k);
  return (
    <>
      <div className="split">
        <Panel title={t("monitors")} action={<Tag>{meta.monitors.length}</Tag>}>
          {meta.monitors.map((x) => (
            <button
              className={"monitor-row " + (m.id === x.id ? "selected" : "")}
              key={x.id}
              onClick={() => select(x.id)}
            >
              <Server size={18} />
              <div>
                <b>{x.name}</b>
                <small className="mono">
                  #{x.id} · r{x.current_revision}
                </small>
              </div>
              <Tag tone={x.active ? "green" : "gray"}>
                {t(x.active ? "enabled" : "disabled")}
              </Tag>
              <ChevronRight size={14} />
            </button>
          ))}
        </Panel>
        <Panel title={m.name} sub={t("detail")}>
          <div className="kv">
            <span>{t("current")}</span>
            <b>r{m.current_revision}</b>
          </div>
          <div className="kv">
            <span>{t("status")}</span>
            <b>{t(m.active ? "enabled" : "disabled")}</b>
          </div>
          <p className="policy">
            <LockKeyhole size={15} />
            {t("locked")}
          </p>
          <div className="actions">
            {["create", "edit", "pause", "probe"].map((k) => (
              <button key={k} disabled>
                {t(k)}
              </button>
            ))}
          </div>
        </Panel>
      </div>
      <Panel title={t("historyChecks")} sub={t("actual") + " · " + m.name}>
        <HistoryTable
          key={s.scope.start + m.id + s.scope.revision}
          rows={s.series}
          lang={lang}
        />
      </Panel>
    </>
  );
}
export function Hosts({
  s,
  lang,
  demo,
}: {
  s: Summary;
  lang: Lang;
  demo: boolean;
}) {
  const t = (k: string) => tr(lang, k),
    keys = Object.keys(s.host);
  const [selected, setSelected] = useState("host/cpu");
  const item = s.host[selected] || s.host[keys[0]];
  const last = item?.points.at(-1);
  const fresh = last && Date.parse(s.scope.end) - Date.parse(last.at) < 120000;
  const unit = item?.unit || "";
  // Mixed or unknown collection cadence is shown as individual observations.
  const gap = (s.host_archive.cadence_seconds ?? 0) * 1500;
  const ext = [
    "process_cpu",
    "process_read",
    "process_write",
    "rx_discards",
    "disk_queue",
  ];
  return (
    <>
      <Panel
        title={t("res")}
        sub={t("vantages") + " · Windows"}
        action={
          <Tag>
            {t(
              s.host_archive.status === "not_enabled"
                ? "notEnabled"
                : item
                  ? fresh
                    ? last?.quality || "missing"
                    : "stale"
                  : "missing",
            )}
          </Tag>
        }
      >
        {keys.length > 0 && (
          <div className="series-picker">
            <label>
              {t("metric")}{" "}
              <select
                value={item && keys.find((k) => s.host[k] === item)}
                onChange={(e) => setSelected(e.target.value)}
              >
                {keys.map((k) => (
                  <option key={k} value={k}>
                    {t(s.host[k].metric)} · {s.host[k].scope}
                  </option>
                ))}
              </select>
            </label>
            {last && (
              <Tag tone={fresh && last.quality === "ok" ? "green" : "amber"}>
                {t(fresh ? last.quality || "ok" : "stale")}
              </Tag>
            )}
          </div>
        )}
        <Chart
          start={s.scope.start}
          end={s.scope.end}
          lang={lang}
          points={item?.points || []}
          unit={unit}
          label={item ? t(item.metric) : t("res")}
          gap={Number.isFinite(gap) ? gap : 0}
        />
        <div className="chart-note">
          {t("gapNote")}{" "}
          {s.host_archive.status === "minute_samples" && t("compactHost")}
          {s.host_archive.status === "archive_event_neighborhoods" &&
            t("neighborhoods")}
        </div>
      </Panel>
      <div className="split">
        <Panel title={t("path")} sub={t("pathLimit")}>
          {s.paths.length === 0 ? (
            <div className="info-block">
              <Globe2 />
              <div>
                <Tag>{t("notEnabled")}</Tag>
                <p>{t("pathOff")}</p>
              </div>
            </div>
          ) : (
            s.paths.map((p, i) => (
              <div key={i}>
                {p.status !== "loaded" ? (
                  <p>{t("unavailable")}</p>
                ) : (
                  Object.entries(p.endpoints || {}).map(([role, ep]) => (
                    <div className="attempt" key={role}>
                      <b>
                        {t(role)} · {t(p.vantage || "unknown")} / {t(ep.zone)}
                      </b>
                      <small>{ep.latest?.ended ?? t("missing")}</small>
                      {ep.latest && (
                        <>
                          <Tag>
                            {t(ep.latest.outcome || "unknown")} ·{" "}
                            {ep.latest.status ?? "—"}
                          </Tag>
                          <dl>
                            {Object.entries(ep.latest.timings).map(([k, v]) => (
                              <div key={k}>
                                <dt>{t(k)}</dt>
                                <dd>{numeric(v, 3)} ms</dd>
                              </div>
                            ))}
                          </dl>
                          <code>{ep.latest.evidence_id}</code>
                        </>
                      )}
                    </div>
                  ))
                )}
              </div>
            ))
          )}
          {s.comparisons.map((c, i) => (
            <p key={i}>
              {t(c.code)} · {c.evidence.join(" / ")}
            </p>
          ))}
        </Panel>
        <Panel title={t("extra")} sub={t("quality")}>
          {ext.map((k) => {
            const xs = Object.values(s.host).filter((s) => s.metric === k);
            return (
              <div className="kv" key={k}>
                <span>{t(k)}</span>
                <Tag>
                  {t(
                    xs.length
                      ? xs[0].points.at(-1)?.quality || "missing"
                      : demo
                        ? "notEnabled"
                        : "unknown",
                  )}
                </Tag>
              </div>
            );
          })}
        </Panel>
      </div>
    </>
  );
}
export function Events({
  s,
  lang,
  query,
  tick,
  inspect,
}: {
  s: Summary;
  lang: Lang;
  query: string;
  tick: number;
  inspect: (e: EventRow) => void;
}) {
  const t = (k: string) => tr(lang, k),
    [stack, setStack] = useState<string[]>([""]),
    [expanded, setExpanded] = useState("");
  const data = useData<Timeline>(
    "timeline?" +
      query +
      "&limit=5&cursor=" +
      encodeURIComponent(stack.at(-1) || ""),
    tick,
  );
  return (
    <>
      <Panel title={t("timeline")} sub={t("time")}>
        {!data.box ? (
          <Notice lang={lang} error={data.error} />
        ) : (
          <>
            {data.box.data.items.map((e) => (
              <div key={e.anchor} className="timeline-event">
                <button
                  className="event-toggle"
                  aria-expanded={expanded === e.anchor}
                  onClick={() =>
                    setExpanded(expanded === e.anchor ? "" : e.anchor)
                  }
                >
                  <Clock3 size={16} />
                  <b>{t(e.kind)}</b>
                  <code>{e.anchor}</code>
                  <time>{clock(e.at)}</time>
                  <ChevronRight size={14} />
                </button>
                {expanded === e.anchor && (
                  <div className="event-detail">
                    {e.candidates.map((c, i) => (
                      <div key={i}>
                        <b>{t(c.code)}</b>
                        {(["supporting", "contradictory"] as const).map((k) => (
                          <p key={k}>
                            {t(k === "supporting" ? "support" : "against")} ·{" "}
                            {c[k].length
                              ? c[k]
                                  .map((id) => {
                                    const v = data.box!.data.evidence[id];
                                    return (
                                      id +
                                      " (" +
                                      (v
                                        ? String(v.value ?? "—") + " " + v.unit
                                        : "—") +
                                      ")"
                                    );
                                  })
                                  .join(", ")
                              : t("none")}
                          </p>
                        ))}
                      </div>
                    ))}
                    <button onClick={() => inspect(e)}>
                      {t("inspect")} <ArrowUpRight size={13} />
                    </button>
                  </div>
                )}
              </div>
            ))}
            {!data.box.data.items.length && (
              <p className="empty">{t("empty")}</p>
            )}
            <div className="pager">
              <small>
                {t("omitted")} · {data.box.data.omitted}
              </small>
              <button
                disabled={stack.length === 1}
                onClick={() => setStack(stack.slice(0, -1))}
              >
                {t("prev")}
              </button>
              <button
                disabled={!data.box.data.next}
                onClick={() => setStack([...stack, data.box!.data.next!])}
              >
                {t("next")}
              </button>
            </div>
          </>
        )}
      </Panel>
      <Panel
        title={t("incident")}
        action={<Tag>{s.incidents.overlapping}</Tag>}
      >
        {s.incidents.first_20.length ? (
          s.incidents.first_20.map((i) => (
            <div className="kv" key={i.id}>
              <b>INC-{i.id}</b>
              <small>
                {i.opened} → {i.closed_in_or_before_period_end || "—"}
              </small>
              <Tag>
                {t(i.closed_in_or_before_period_end ? "closed" : "open")}
              </Tag>
            </div>
          ))
        ) : (
          <p className="empty">{t("empty")}</p>
        )}
      </Panel>
      <Panel title={"Shadow · fixed:v1"} sub={t("fixedNote")}>
        <Chart
          points={s.series.map((r) => ({ at: r.at, value: r.score }))}
          label={t("score")}
          lang={lang}
          unit={t("score")}
          start={s.scope.start}
          end={s.scope.end}
        />
        <HistoryTable rows={s.series} lang={lang} scores />
      </Panel>
    </>
  );
}
export function Diagnostics({
  lang,
  query,
  tick,
  production,
  journal,
}: {
  lang: Lang;
  query: string;
  tick: number;
  production: boolean;
  journal: boolean;
}) {
  const t = (k: string) => tr(lang, k),
    [mode, setMode] = useState("offline"),
    [run, setRun] = useState(0);
  const res = useData<Diagnosis>(
    run ? "diagnosis?" + query + "&lang=" + lang + "&mode=" + mode : null,
    tick + run,
  );
  const value = res.box?.data;
  return (
    <>
      <Panel
        title={t("reports")}
        sub={t(production ? "localOnlyReport" : "noExternal")}
        action={<FileText size={20} />}
      >
        <div className="diagnose-controls">
          <label>
            {t("mode")}{" "}
            <select
              value={mode}
              onChange={(e) => {
                setMode(e.target.value);
                setRun(0);
              }}
            >
              <option value="offline">{t("localReport")}</option>
              {!production && <option value="mock">{t("mock")}</option>}
            </select>
          </label>
          <button className="accent" onClick={() => setRun(run + 1)}>
            <Sparkles size={15} />
            {t("generate")}
          </button>
        </div>
      </Panel>
      {production && <EventDiagnosis query={query} lang={lang} journal={journal}/>}
      {run === 0 ? (
        <Panel title={t("notRun")}>
          <p className="empty">{t("noReport")}</p>
        </Panel>
      ) : !value ? (
        <Notice error={res.error} lang={lang} retry={() => setRun(run + 1)} />
      ) : (
        <Panel
          title={value.view.title}
          action={
            <Tag tone="violet">
              {t(
                value.report.diagnostic_run.fallback
                  ? "fallback"
                  : mode === "mock"
                    ? "mock"
                    : "localReport",
              )}
            </Tag>
          }
        >
          <div className="actions">
            {["markdown", "json"].map((fmt) => (
              <button
                key={fmt}
                onClick={() =>
                  saveFile(
                    "status-monitor-report." + (fmt === "json" ? "json" : "md"),
                    fmt === "json"
                      ? JSON.stringify(value.report, null, 2)
                      : value.markdown,
                    fmt === "json" ? "application/json" : "text/markdown",
                  )
                }
              >
                <ArrowDownToLine size={15} />
                {t("export")} {fmt === "json" ? "JSON" : "Markdown"}
              </button>
            ))}
          </div>
          {value.report.diagnostic_run.fallback ||
          (value.report.knowledge as { status?: string })?.status ===
            "unavailable" ? (
            <p className="policy">{t("narrow")}</p>
          ) : null}
          <article className="report-text">
            {value.view.introduction.map((v, i) => (
              <p key={i}>{v}</p>
            ))}
            {value.view.sections.map((sec) => (
              <details
                key={sec.key}
                open={["overall", "causes", "checks", "knowledge"].includes(
                  sec.key,
                )}
              >
                <summary>{sec.title}</summary>
                {sec.lines.map((line, i) => (
                  <p key={i}>{line.replace(/^- /, "")}</p>
                ))}
              </details>
            ))}
          </article>
        </Panel>
      )}
    </>
  );
}
export function Knowledge({ lang, tick }: { lang: Lang; tick: number }) {
  const [q, setQ] = useState(""),
    t = (k: string) => tr(lang, k);
  const [search, setSearch] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setSearch(q), 180);
    return () => clearTimeout(timer);
  }, [q]);
  const res = useData<Book[]>(
    "knowledge?lang=" + lang + "&q=" + encodeURIComponent(search),
    tick,
  );
  return (
    <>
      <div className="search">
        <Search size={17} />
        <input
          maxLength={80}
          aria-label={t("find")}
          placeholder={t("find")}
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
      </div>
      {!res.box ? (
        <Notice lang={lang} error={res.error} />
      ) : !res.box.data.length ? (
        <p className="empty">{t("noMatch")}</p>
      ) : (
        <div className="book-grid">
          {res.box.data.map((b) => (
            <section className="panel book" key={b.id}>
              <div className="book-title">
                <span className="tile green">
                  <BookOpen size={17} />
                </span>
                <code>{b.id}</code>
                <Tag tone="green">{t("approved")}</Tag>
              </div>
              <p>{b.guidance}</p>
              <details>
                <summary>
                  {t("req")} / {t("sources")}
                </summary>
                <p>{b.requirements}</p>
                <small>
                  {t("limit")} · {b.limitations}
                </small>
                {b.sources.map((src) => (
                  <a
                    key={src}
                    href={src}
                    target="_blank"
                    rel="noopener noreferrer"
                  >
                    {new URL(src).hostname} ↗
                  </a>
                ))}
              </details>
            </section>
          ))}
        </div>
      )}
    </>
  );
}
export function Settings({
  lang,
  setLang,
  meta,
  source,
}: {
  lang: Lang;
  setLang: (x: Lang) => void;
  meta: Meta;
  source: string;
}) {
  const t = (k: string) => tr(lang, k);
  return (
    <>
      <Panel title={t("preferences")}>
        <div className="kv">
          <b>{t("lang")}</b>
          <select
            aria-label={t("lang")}
            value={lang}
            onChange={(e) => setLang(e.target.value as Lang)}
          >
            {languages.map((l, i) => (
              <option key={l} value={l}>
                {["简体中文", "日本語", "English"][i]}
              </option>
            ))}
          </select>
        </div>
      </Panel>
      <Panel title={t("configured")}>
        {[
          [Database, "source", t(source + "Info")],
          [
            MonitorIcon,
            "host",
            t(meta.host_enabled ? "enabled" : "notEnabled"),
          ],
          [GitBranch, "mode", t("noExternal")],
          [Layers3, "retention", t("retentionInfo")],
          [LockKeyhole, "boundary", t("locked")],
        ].map(([Icon, k, v]) => {
          const I = Icon as typeof Database;
          return (
            <div className="setting-row" key={String(k)}>
              <I size={17} />
              <b>{t(String(k))}</b>
              <span>{String(v)}</span>
            </div>
          );
        })}
      </Panel>
    </>
  );
}
