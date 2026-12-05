import { useState, useEffect, type ReactNode } from "react";
import {
  Activity,
  ArrowUpRight,
  AlertTriangle,
  Check,
  CircleDot,
  Clock3,
  Database,
  Layers3,
  RefreshCw,
  Server,
  ShieldCheck,
  Workflow,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import { Chart } from "./Chart";
import {
  clock,
  numeric,
  pct,
  read,
  type Box,
  type Check as CheckRow,
  type EventRow,
  type Summary,
} from "./model";
import { type Lang, tr } from "./i18n";

export function useData<T>(path: string | null, tick = 0) {
  const key = path + "@" + tick;
  const [state, set] = useState<{
    key: string;
    path?: string;
    box?: Box<T>;
    error?: boolean;
  }>({ key: "" });
  useEffect(() => {
    if (!path) return;
    const ctrl = new AbortController();
    const timeout = setTimeout(() => ctrl.abort("timeout"), 12000);
    let active = true;
    read<T>(path, ctrl.signal)
      .then((box) => {
        if (active) set({ key, path, box });
      })
      .catch(() => {
        if (active) set({ key, error: true });
      });
    return () => {
      active = false;
      clearTimeout(timeout);
      ctrl.abort();
    };
  }, [path, key]);
  // Retain the same immutable generation during a refresh. A scope change or a failed read clears it.
  return state.key === key || (path === state.path && state.box)
    ? state
    : { key };
}
export function Notice({
  lang,
  error,
  retry,
}: {
  lang: Lang;
  error?: boolean;
  retry?: () => void;
}) {
  return (
    <div className="notice" role={error ? "alert" : "status"}>
      {error ? (
        <AlertTriangle size={20} />
      ) : (
        <RefreshCw size={18} className="spin" />
      )}
      {tr(lang, error ? "err" : "loading")}
      {error && retry && <button onClick={retry}>{tr(lang, "retry")}</button>}
    </div>
  );
}
export function Panel({
  title,
  sub,
  action,
  children,
  className = "",
}: {
  title: string;
  sub?: string;
  action?: ReactNode;
  children: ReactNode;
  className?: string;
}) {
  return (
    <section className={"panel " + className}>
      <header className="panel-head">
        <div>
          <h2>{title}</h2>
          {sub && <p>{sub}</p>}
        </div>
        {action}
      </header>
      {children}
    </section>
  );
}
export function Tag({
  children,
  tone = "gray",
}: {
  children: ReactNode;
  tone?: string;
}) {
  return <span className={"tag " + tone}>{children}</span>;
}
export const eventIcon = (kind: string) =>
  kind === "slow_success"
    ? Clock3
    : kind === "shadow_anomaly"
      ? Layers3
      : kind === "gap"
        ? CircleDot
        : AlertTriangle;
export const eventTone = (kind: string) =>
  kind === "shadow_anomaly"
    ? "violet"
    : kind === "http_error" || kind === "transport_error"
      ? "red"
      : kind === "gap"
        ? "slate"
        : "amber";
export function EventList({
  events,
  lang,
  onInspect,
}: {
  events: EventRow[];
  lang: Lang;
  onInspect?: (e: EventRow) => void;
}) {
  return (
    <div className="event-list">
      {events.length ? (
        events.map((e) => {
          const Icon = eventIcon(e.kind);
          return (
            <div className="event-row" key={e.anchor}>
              <span className={"tile small " + eventTone(e.kind)}>
                <Icon size={15} />
              </span>
              <div>
                <b>{tr(lang, e.kind)}</b>
                <small className="mono">{e.anchor}</small>
              </div>
              <time className="mono">{clock(e.at)}</time>
              {onInspect && (
                <button
                  className="icon"
                  aria-label={tr(lang, "inspect") + " " + e.anchor}
                  onClick={() => onInspect(e)}
                >
                  <ArrowUpRight size={15} />
                </button>
              )}
            </div>
          );
        })
      ) : (
        <p className="empty">{tr(lang, "empty")}</p>
      )}
    </div>
  );
}
export function Kpi({
  title,
  value,
  detail,
  icon: Icon,
  tone,
  unit,
}: {
  title: string;
  value: string;
  detail: string;
  icon: LucideIcon;
  tone: string;
  unit?: string;
}) {
  return (
    <article className="kpi">
      <div className="kpi-top">
        <span>{title}</span>
        <span className={"tile " + tone}>
          <Icon size={17} />
        </span>
      </div>
      <strong>
        {value}
        <em>{unit}</em>
      </strong>
      <small>{detail}</small>
    </article>
  );
}
export function HistoryTable({
  rows,
  lang,
  scores = false,
}: {
  rows: CheckRow[];
  lang: Lang;
  scores?: boolean;
}) {
  const [page, set] = useState(0),
    size = 10,
    idx = Math.min(page, Math.max(0, Math.ceil(rows.length / size) - 1));
  const entries = [...rows].reverse().slice(idx * size, (idx + 1) * size);
  return (
    <>
      <div className="table-wrap">
        <table>
          <thead>
            <tr>
              {[
                "id",
                "time",
                "status",
                ...(scores ? ["score", "threshold"] : ["latency"]),
              ].map((k) => (
                <th key={k}>{tr(lang, k)}</th>
              ))}
            </tr>
          </thead>
          <tbody>
            {entries.map((r) => (
              <tr key={r.id}>
                <td className="mono">#{r.id}</td>
                <td className="mono">{r.at.slice(0, 19).replace("T", " ")}</td>
                <td>
                  {scores ? (
                    <Tag tone={r.prediction === "anomaly" ? "violet" : "gray"}>
                      {tr(lang, r.prediction || "unscored")}
                    </Tag>
                  ) : (
                    <Tag tone={r.up ? "green" : "red"}>
                      {r.status ?? "—"} · {tr(lang, r.up ? "up" : "down")}
                    </Tag>
                  )}
                </td>
                <td className="mono">
                  {numeric(scores ? r.score : r.ms, 2)}
                  {!scores && r.ms != null ? " ms" : ""}
                </td>
                {scores && <td className="mono">{numeric(r.threshold, 2)}</td>}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {!entries.length && <p className="empty">{tr(lang, "empty")}</p>}
      <div className="pager">
        <small>
          {entries.length ? idx * size + 1 : 0}–
          {Math.min(rows.length, (idx + 1) * size)} / {rows.length}
        </small>
        <button disabled={idx === 0} onClick={() => set(idx - 1)}>
          {tr(lang, "prev")}
        </button>
        <button
          disabled={(idx + 1) * size >= rows.length}
          onClick={() => set(idx + 1)}
        >
          {tr(lang, "next")}
        </button>
      </div>
    </>
  );
}
export function Overview({
  s,
  lang,
  go,
  inspect,
}: {
  s: Summary;
  lang: Lang;
  go: () => void;
  inspect: (e: EventRow) => void;
}) {
  const t = (k: string) => tr(lang, k),
    c = s.checks,
    l = s.latency,
    sh = s.shadow;
  const metrics = s.runtime.prometheus.samples;
  return (
    <>
      <div className="kpis">
        <Kpi
          title={t("availability")}
          value={pct(c.availability)}
          detail={c.up + " / " + c.automatic + " " + t("actual")}
          icon={ShieldCheck}
          tone="green"
        />
        <Kpi
          title={t("checks")}
          value={String(c.automatic)}
          detail={t("up") + " " + c.up + "  ·  " + t("down") + " " + c.down}
          icon={Activity}
          tone="blue"
        />
        <Kpi
          title={t("p95")}
          value={numeric(l.p95_ms)}
          unit={l.p95_ms == null ? "" : "ms"}
          detail={l.valid_successes + " " + t("valid")}
          icon={Clock3}
          tone="amber"
        />
        <Kpi
          title={t("shadow")}
          value={pct(sh.coverage)}
          detail={sh.scored + " / " + sh.eligible + " " + t("anchors")}
          icon={Layers3}
          tone="violet"
        />
      </div>
      <div className="split primary">
        <Panel
          title={t("history")}
          sub={t("trendSub")}
          action={
            <span className="legend">
              <i />
              {t("latency")}
            </span>
          }
        >
          <div className="quantiles">
            {(["p50_ms", "p95_ms", "p99_ms"] as const).map((k) => (
              <span key={k}>
                <small>{k.split("_")[0].toUpperCase()}</small>{" "}
                <b>{numeric(l[k])}</b> ms
              </span>
            ))}
          </div>
          <Chart
            start={s.scope.start}
            end={s.scope.end}
            points={s.series.map((r) => ({
              at: r.at,
              value: r.up ? r.ms : null,
            }))}
            unit="ms"
            lang={lang}
          />
          <div className="chart-note">
            <CircleDot size={13} />
            {t("gapNote")}
          </div>
        </Panel>
        <Panel title={t("outcomes")} sub={t("outcomeSub")}>
          <div className="donut-wrap">
            <div
              className="donut"
              style={{
                background: c.automatic
                  ? `conic-gradient(#0b9b88 0 ${(c.up / c.automatic) * 100}%, #eb856e 0)`
                  : "#e4eaec",
              }}
            >
              <div>
                <strong>{c.automatic}</strong>
                <small>{t("checks")}</small>
              </div>
            </div>
          </div>
          {(["up", "down"] as const).map((k) => (
            <div className="outcome-row" key={k}>
              <i className={"dot " + k} />
              {t(k)}
              <b>{c[k]}</b>
              <small>{pct(c.automatic ? c[k] / c.automatic : null)}</small>
            </div>
          ))}
        </Panel>
      </div>
      <div className="split">
        <Panel
          title={t("events")}
          sub={t("time")}
          action={
            <button onClick={go} className="link">
              {t("allEvents")} <ArrowUpRight size={14} />
            </button>
          }
        >
          {s.omitted > 0 && (
            <p className="policy">
              {t("omitted")} · {s.omitted}
            </p>
          )}
          <EventList events={s.recent} lang={lang} onInspect={inspect} />
          <div className="footline">
            {t("recentInc")} <b>{s.incidents.overlapping}</b>
          </div>
          {s.incidents.first_20.slice(-1).map((i) => (
            <div className="footline" key={i.id}>
              <code>INC-{i.id}</code>
              <time>{clock(i.opened)} UTC</time>
              <Tag>
                {t(i.closed_in_or_before_period_end ? "closed" : "open")}
              </Tag>
            </div>
          ))}
        </Panel>
        <Panel
          title={t("pipeline")}
          sub={t("snapshot") + " · UTC " + clock(s.scope.snapshot_at)}
        >
          {(
            [
              ["api", "statusmonitor-api", Server],
              ["worker", "statusmonitor-worker", Workflow],
              ["ai", "statusmonitor-ai", Layers3],
            ] as const
          ).map(([k, job, I]) => {
            const m = metrics[job + "/up"];
            return (
              <div className="runtime-row" key={k}>
                <I size={16} />
                <b>{t(k)}</b>
                <Tag tone={m?.value === 1 ? "green" : "gray"}>
                  {m?.value === 1 ? <Check size={11} /> : null}
                  {t(m ? (m.value === 1 ? "ok" : "unavailable") : "unknown")}
                </Tag>
              </div>
            );
          })}
          <div className="footline">
            <Database size={14} />
            {t("backlog")}{" "}
            <b>
              {numeric(
                metrics["statusmonitor-ai/statusmonitor_ai_backlog"]?.value,
                0,
              )}
            </b>
          </div>
        </Panel>
      </div>
      <Panel title={t("samples")} action={<Tag>{t("observations")}</Tag>}>
        <div className="coverage">
          <b>{pct(s.sampling.coverage)}</b>
          <progress max={1} value={s.sampling.coverage} />
          <small>
            {s.sampling.occupied_slots} / {s.sampling.expected_slots}{" "}
            {t("slots")}
          </small>
        </div>
      </Panel>
    </>
  );
}
