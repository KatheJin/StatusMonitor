import { useId, useRef, useState } from "react";
import {
  ArrowRight,
  ChevronDown,
  MousePointer2,
  RotateCcw,
} from "lucide-react";
import { languages, type Lang } from "./i18n";

type Lane = {
  expected: number;
  valid: number;
  reply: number;
  timeout: number;
  unreachable: number;
  missing: number;
  unavailable: number;
  spikes: number;
};
type Point = {
  at: number;
  until: number;
  source: "raw" | "minute" | "missing" | "excluded";
  lanes: Record<string, Lane>;
  peak: Record<string, number>;
};
type Run = {
  first: number;
  last: number;
  count: number;
  gateway: Record<string, number>;
  span: number;
  coverage: number;
  outcomes: Record<string, number>;
};
export type TimelineData = {
  start: number;
  end: number;
  step: number;
  series: Point[];
  inactive: number[][];
  config: { refs: string[]; custom: string; rehearsal?: boolean };
  findings: {
    loss: {
      runs: Record<string, Run[]>;
      longest: Record<string, Run>;
      unknown: number;
    };
    peak: [number, number, number | null, string] | null;
    syncPeak: [number, number[], boolean] | null;
    simultaneous: number;
  };
};
const copy: Record<string, string[]> = {
  responseTime: ["响应时间（毫秒）","応答時間（ミリ秒）","Response time (ms)"],
  demoLine: ["演示","デモ","Demo"],
  timeline: ["监测时间轴", "監視タイムライン", "Monitoring timeline"],
  silence:["没回复","応答なし","No reply"],
  replied:["有回复","応答あり","Reply"],
  spikes:["响应变慢","応答の遅れ","Slow reply"],
  none:["没有记录","記録なし","No data"],
  out: ["监测范围外", "監視時間外", "Outside sessions"],
  skip: ["筛选范围外", "対象期間外", "Filtered out"],
  raw: ["逐秒", "秒単位", "By second"],
  minute: ["分钟汇总", "分単位の集計", "Minute summary"],
  bucketNote: [
    "每格显示各检测点最长的回复时间。峰值可能出现在不同轮次，色块宽度不代表异常持续时间。",
    "各区間で測定先ごとに最も長い応答時間を表示します。ピークは同時とは限らず、色の幅は異常の長さを示しません。",
    "Each interval shows the slowest reply from each destination. Peaks may occur in different rounds. Bar width does not measure incident duration.",
  ],
  mixed: ["逐秒和分钟汇总", "秒・分単位の混在", "Seconds and minutes"],
  inspect: [
    "悬停查看，拖选或用 Shift + 方向键选择范围",
    "ホバーで確認、ドラッグか Shift + 矢印で範囲選択",
    "Hover to inspect. Drag or use Shift + arrows to select.",
  ],
  reads:["没回复 / 总数","無応答 / 測定数","Missed / tested"],
  rtt:["最慢响应","最長応答時間","Slowest reply"],
  zoom: ["放大选区", "選択範囲を拡大", "Zoom to selection"],
  clear: ["取消选择", "選択を解除", "Clear selection"],
  both:["两个网络检测点","両接続先","Both destinations"],
  gateway:["路由器","ルーター","Router"],
  ref1:["网络检测点 1","接続先 1","Internet 1"],
  ref2:["网络检测点 2","接続先 2","Internet 2"],
  custom: ["指定目标", "指定先", "Custom target"],
  spotlight: ["异常定位", "変動を確認", "Review events"],
  delayed: ["延迟升高", "遅延上昇", "Elevated delay"],
  sync: ["三路同步升高", "3 経路同時上昇", "Three paths rose together"],
  continuous: ["连续未应答", "連続無応答", "Consecutive misses"],
  single: ["单次未应答", "単発の無応答", "Single miss"],
  round: ["轮", "回", "round"],
  rounds: ["轮", "回", "rounds"],
  responses: [
    "网关同轮应答",
    "同じ回のゲートウェイ応答",
    "Gateway replies in these rounds",
  ],
  nominal: [
    "首尾跨度 / 估算覆盖",
    "予定時間差 / 推定範囲",
    "Span / nominal coverage",
  ],
  detail: [
    "超时 / 不可达 / 未采样 / 不可测",
    "時間切れ / 到達不能 / 欠測 / 測定不能",
    "Timeout / unreachable / missing / unavailable",
  ],
  all: ["全部读数", "全測定", "All readings"],
  gap: [
    "该区间没有有效探测",
    "この期間に有効な測定はありません",
    "No valid attempts in this interval",
  ],
  units: ["每格最长", "最大区間幅", "Max bin"],
  noSlot: ["未安排", "予定なし", "Not scheduled"],
  back: ["回看", "確認する", "Inspect"],
  recent: [
    "每类最多列出最近 100 段。估算覆盖不代表断网时长。",
    "各種の直近100件まで。推定範囲は切断時間を示しません。",
    "Up to 100 recent intervals per category. Coverage does not measure downtime.",
  ],
};

export function summarizeLane(points: Point[], role: string) {
  let peak: number | null = null;
  const total: Lane = {
    expected: 0,
    valid: 0,
    reply: 0,
    timeout: 0,
    unreachable: 0,
    missing: 0,
    unavailable: 0,
    spikes: 0,
  };
  for (const point of points) {
    const lane = point.lanes[role];
    if (!lane) continue;
    for (const k of Object.keys(total) as (keyof Lane)[]) total[k] += lane[k];
    const v = point.peak[role];
    if (v != null) peak = Math.max(peak ?? 0, v);
  }
  return { ...total, peak };
}
type Selection = [number, number];
type Zoom = (start: number, end: number) => void;

export function ReviewTimeline({
  view,
  lang,
  zoom,
  compact = false,
}: {
  view: TimelineData;
  lang: Lang;
  zoom?: Zoom;
  compact?: boolean;
}) {
  const id = useId().replace(/[^a-zA-Z0-9]/g, "");
  const t = (k: string) => copy[k]?.[languages.indexOf(lang)] ?? k;
  const [range, set] = useState<Selection>(),
    [hover, over] = useState<number>();
  const dragging = useRef<number | undefined>(undefined);
  const { series, start, end, config, findings } = view;
  const roles = [
    "gateway",
    "ref1",
    "ref2",
    ...(config.custom ? ["custom"] : []),
  ];
  const size = Math.max(0.001, end - start);
  const local = new Intl.DateTimeFormat(lang, {
    hour: "2-digit",
    minute: "2-digit",
    second: "2-digit",
    hourCycle: "h23",
    ...(new Date(start * 1000).toDateString() ===
    new Date(end * 1000).toDateString()
      ? {}
      : { month: "2-digit", day: "2-digit" }),
  });
  const time = (n: number) => local.format(n * 1000);
  const zone = local.resolvedOptions().timeZone;
  const all: Point[] = [];
  let cursor = start;
  function gap(a: number, b: number) {
    if (b - a > 0.0001)
      all.push({ at: a, until: b, source: "missing", lanes: {}, peak: {} });
  }
  for (const p of series) {
    gap(cursor, p.at);
    all.push(p);
    cursor = p.until;
  }
  gap(cursor, end);
  if (!all.length) return null;
  const last = all.length - 1;
  const [anchor, current] =
    range ?? (hover !== undefined ? [hover, hover] : [0, last]);
  const left = Math.min(last, Math.min(anchor, current)),
    right = Math.min(last, Math.max(anchor, current));
  const a = all[left].at,
    b = all[right].until;
  const selection = all.slice(left, right + 1);
  const pos = (n: number) => (1000 * (n - start)) / size;
  const active = !!range || hover !== undefined;
  const scale = Math.max(1, ...series.flatMap((p) => Object.values(p.peak)));
  const label = (role: string) =>
    config.rehearsal
      ? t(role)
      : (
          {
            ref1: config.refs[0],
            ref2: config.refs[1],
            custom: config.custom,
          } as Record<string, string>
        )[role] || t(role);
  const selected = roles.map((k) => summarizeLane(selection, k));
  const readings = (lane: ReturnType<typeof summarizeLane>) =>
    lane.valid ? lane.timeout + lane.unreachable + " / " + lane.valid : "—";
  const duration = time(a) + " – " + time(b);
  const hasRaw = selection.some((p) => p.source === "raw");
  const hasMinutes = selection.some((p) => p.source === "minute");
  const resolution = hasRaw
    ? t(hasMinutes ? "mixed" : "raw")
    : hasMinutes
      ? t("minute") + " · " + t("units") + " " + view.step + " s"
      : t("none");
  const index = (el: SVGSVGElement, x: number) => {
    const r = el.getBoundingClientRect();
    const at = start + Math.max(0, (x - r.left) / r.width) * size;
    const i = all.findIndex((p) => p.until > at);
    return i < 0 ? last : i;
  };
  const inspect = (from: number, to: number) => {
    const first = all.findIndex((p) => p.until > from),
      final = all.findIndex((p) => p.until > to);
    set([first < 0 ? last : first, final < 0 ? last : final]);
    if (zoom && size > 60) {
      // A centred window can cut both boundary minutes in half. Once
      // raw rows expire, neither half is recoverable. Keep whole rollups.
      const loPoint = all[first < 0 ? last : first];
      const hiPoint = all[final < 0 ? last : final];
      if (loPoint.source === "minute" || hiPoint.source === "minute") {
        const lo = Math.max(
          loPoint.at,
          loPoint.at + 60 * Math.floor((from - loPoint.at) / 60),
        );
        const hi = Math.min(
          hiPoint.until,
          hiPoint.at + 60 * (Math.floor((to - hiPoint.at) / 60) + 1),
        );
        if (lo < hi && hi - lo < size) zoom(lo, hi);
        return;
      }
      const width = Math.max(60, to - from + 20);
      const lo = Math.max(
        start,
        Math.min(
          end - width,
          start + Math.floor((from + to - width) / 2 - start),
        ),
      );
      zoom(lo, Math.min(end, lo + width));
    }
  };
  const episodes = Object.entries(findings.loss.runs)
    .flatMap(([role, runs]) => runs.map((run) => ({ role, ...run })))
    .sort(
      (a, b) =>
        Number(b.count > 1) - Number(a.count > 1) ||
        Number(b.role === "both") - Number(a.role === "both") ||
        b.count - a.count ||
        b.first - a.first,
    );
  const { peak, syncPeak } = findings;
  const featured = episodes[0];
  const outside = view.inactive.reduce(
    (sum, [i, j]) => sum + Math.max(0, Math.min(b, j) - Math.max(a, i)),
    0,
  );
  const legend = (["replied", "spikes", "silence", "none"] as const).map(
    (k) => (
      <span key={k}>
        <i className={k} />
        {t(k)}
      </span>
    ),
  );
  return (
    <section className="review" aria-label={t("timeline")}>
      <div className="review-top">
        <b>
          {t("timeline")} <small>· {t("responseTime")}</small>
        </b>
        <div className="legend">{legend}</div>
      </div>
      <div className="trace head">
        <span>{zone}</span>
        <small>{resolution}</small>
        <span>{t("rtt")}</span>
        <span>{t("reads")}</span>
      </div>
      {roles.map((k, i) => {
        const r = selected[i];
        return (
          <div key={k} className="trace" data-role={k}>
            <span title={label(k)}>{config.rehearsal ? t("demoLine")+" "+(i+1) : compact ? t(k) : label(k)}</span>
            <svg
              role="slider"
              tabIndex={0}
              aria-label={t(k) + " · " + t("timeline")}
              aria-valuemin={0}
              aria-valuemax={last}
              aria-valuenow={Math.min(current, last)}
              aria-valuetext={
                duration +
                " · " +
                (r.peak === null ? "—" : r.peak + " ms") +
                " · " +
                t("reads") +
                " " +
                readings(r)
              }
              viewBox="0 0 1000 42"
              preserveAspectRatio="none"
              onPointerDown={(e) => {
                const j = index(e.currentTarget, e.clientX);
                e.currentTarget.setPointerCapture(e.pointerId);
                dragging.current = j;
                set([j, j]);
                over(undefined);
              }}
              onPointerMove={(e) => {
                const j = index(e.currentTarget, e.clientX);
                if (dragging.current !== undefined) set([dragging.current, j]);
                else if (!range) over(j);
              }}
              onLostPointerCapture={() => (dragging.current = undefined)}
              onPointerLeave={() => over(undefined)}
              onKeyDown={(e) => {
                if (e.key === "Escape") {
                  set(undefined);
                  over(undefined);
                  return;
                }
                if (!["Home", "End", "ArrowLeft", "ArrowRight"].includes(e.key))
                  return;
                e.preventDefault();
                const j =
                  e.key === "Home"
                    ? 0
                    : e.key === "End"
                      ? last
                      : Math.max(
                          0,
                          Math.min(
                            last,
                            (range?.[1] ?? hover ?? 0) +
                              (e.key === "ArrowRight" ? 1 : -1),
                          ),
                        );
                set([e.shiftKey ? (range?.[0] ?? 0) : j, j]);
              }}
            >
              <defs>
                <pattern
                  id={id + k}
                  width="8"
                  height="8"
                  patternUnits="userSpaceOnUse"
                  patternTransform="rotate(35)"
                >
                  <rect width="8" height="8" fill="#c34029" />
                  <path d="M0 0v8" stroke="#ffb095" strokeWidth="4" />
                </pattern>
              </defs>
              {series.map((p, j) => {
                const lane = p.lanes[k];
                if (!lane?.expected) return null;
                const x = pos(p.at),
                  w = Math.max(1.2, pos(p.until) - x),
                  v = p.peak[k];
                const h =
                  v == null ? 0 : Math.max(5, Math.min(32, (32 * v) / scale));
                return (
                  <g key={j}>
                    {v != null && (
                      <rect
                        x={x}
                        width={Math.max(1, w - Math.min(w * 0.12, 2))}
                        y={34 - h}
                        height={h}
                        fill={lane.spikes ? "#c87b09" : "#21857c"}
                      />
                    )}
                    {lane.spikes > 0 && (
                      <rect x={x} y={0} width={w} height={3} fill="#c87b09" />
                    )}
                    {lane.timeout + lane.unreachable > 0 && (
                      <rect
                        x={x}
                        width={w}
                        y={lane.reply ? 31 : 1}
                        height={lane.reply ? 11 : 41}
                        fill={"url(#" + id + k + ")"}
                      />
                    )}
                    {lane.missing + lane.unavailable > 0 && (
                      <rect x={x} width={w} y={36} height={5} fill="#79869a" />
                    )}
                  </g>
                );
              })}
              {active && (
                <rect
                  x={pos(a)}
                  width={Math.max(2, pos(b) - pos(a))}
                  height={42}
                  fill="#135ab826"
                  stroke="#1c51a0"
                  strokeWidth={2}
                />
              )}
            </svg>
            <b>{r.peak === null ? "—" : r.peak + " ms"}</b>
            <b className={r.valid > r.reply ? "unanswered" : ""}>
              {readings(r)}
            </b>
          </div>
        );
      })}
      <div className="trace">
        <span />
        <div className="review-times">
          <span>{time(start)}</span>
          <span>{time(end)}</span>
        </div>
      </div>
      {hasMinutes && <small>{t("bucketNote")}</small>}
      <div className="review-foot">
        <output>
          {active ? duration : t("all")}{" "}
          {outside > 0 && " · " + t("out") + " " + +outside.toFixed(2) + " s"}
          {active &&
            !selected.some((x) => x.valid) &&
            " · " +
              t(
                !selection.some((p) => Object.keys(p.lanes).length) && !outside
                  ? "skip"
                  : "gap",
              )}
        </output>
        {active ? (
          <div>
            {range && zoom && b - a < size && (
              <button onClick={() => zoom(a, b)}>{t("zoom")}</button>
            )}
            <button
              onClick={() => {
                set(undefined);
                over(undefined);
              }}
            >
              <RotateCcw size={13} />
              {t("clear")}
            </button>
          </div>
        ) : (
          <small>
            <MousePointer2 size={13} /> {t("inspect")}
          </small>
        )}
      </div>
      {active && (
        <div className="read-detail">
          <small>{t("detail")}</small>
          {roles.map((k, i) => {
            const r = selected[i];
            return (
              <span key={k}>
                {t(k)} ·{" "}
                {r.expected
                  ? [r.timeout, r.unreachable, r.missing, r.unavailable].join(
                      " / ",
                    )
                  : t("noSlot")}
              </span>
            );
          })}
        </div>
      )}
      {(episodes.length > 0 || peak) && (
        <div className="highlights">
          {featured && (
            <button onClick={() => inspect(featured.first, featured.last)}>
              <span className="signal loss" />
              {t(featured.count > 1 ? "continuous" : "single")} ·{" "}
              {t(featured.role)} · {time(featured.first)} · {featured.count}{" "}
              {t(featured.count === 1 ? "round" : "rounds")}{" "}
              <ArrowRight size={14} />
            </button>
          )}
          {peak && (
            <button onClick={() => inspect(peak[0], peak[0])}>
              <span className="signal delay" />
              {t("delayed")} · {time(peak[0])} · {t(peak[3])} · {peak[1]} ms{" "}
              <ArrowRight size={14} />
            </button>
          )}
          {syncPeak && (
            <button onClick={() => inspect(syncPeak[0], syncPeak[0])}>
              {t("sync")} · {syncPeak[1].join(" / ")} ms
            </button>
          )}
        </div>
      )}
      {!compact && episodes.length > 0 && (
        <details>
          <summary>
            {t("spotlight")} <ChevronDown size={13} />
          </summary>
          <small>{t("recent")}</small>
          <div className="review-list">
            {episodes.map((e, i) => (
              <button key={i} onClick={() => inspect(e.first, e.last)}>
                <div>
                  <strong>
                    {t(e.role)} · {t(e.count > 1 ? "continuous" : "single")} ·{" "}
                    {e.count} {t(e.count === 1 ? "round" : "rounds")}
                  </strong>
                  <div>
                    {time(e.first)} – {time(e.last)} · {t("nominal")} {e.span} /{" "}
                    {e.coverage} s
                  </div>
                  {e.role !== "gateway" && (
                    <small>
                      {t("responses")} {e.gateway.reply ?? 0} / {e.count}
                    </small>
                  )}
                </div>
                <span>{t("back")} →</span>
              </button>
            ))}
          </div>
        </details>
      )}
    </section>
  );
}
