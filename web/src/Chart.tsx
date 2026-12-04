import { useEffect, useId, useRef, useState } from "react";
import type { Point } from "./model";
import { numeric, segments } from "./model";
import { tr, type Lang } from "./i18n";

export function Chart({
  points,
  start,
  end,
  unit,
  lang,
  gap = 75000,
  label,
}: {
  points: Point[];
  start: string;
  end: string;
  unit: string;
  lang: Lang;
  gap?: number;
  label?: string;
}) {
  const id = useId().replace(/:/g, "");
  const [hover, setHover] = useState<number | null>(null);
  const rows = segments(points, gap),
    valid = rows.flat();
  const canvas = useRef<HTMLDivElement>(null);
  const [w, setWidth] = useState(740);
  const visible = valid.length > 0;
  useEffect(() => {
    const el = canvas.current;
    if (!el) return;
    const resize = new ResizeObserver(() =>
      setWidth(Math.max(250, el.clientWidth)),
    );
    resize.observe(el);
    return () => resize.disconnect();
  }, [visible]);
  if (!valid.length)
    return <div className="no-chart">{tr(lang, "noSample")}</div>;
  const h = w < 450 ? 165 : 184,
    left = w < 450 ? 34 : 48,
    right = 19,
    top = 13,
    base = h - 28;
  const lo = Date.parse(start),
    hi = Date.parse(end);
  const max = Math.max(1, ...valid.map((p) => p.value!)),
    mag = 10 ** Math.floor(Math.log10(max));
  const ymax = (Math.ceil((max / mag) * 2) / 2) * mag;
  const x = (at: string) =>
    left + ((w - right - left) * (Date.parse(at) - lo)) / (hi - lo);
  const y = (v: number) => base - ((base - top) * v) / ymax;
  const nearest =
    hover == null
      ? null
      : valid.reduce((a, b) =>
          Math.abs(x(a.at) - hover) <= Math.abs(x(b.at) - hover) ? a : b,
        );
  return (
    <div ref={canvas} className="plot">
      <svg
        viewBox={`0 0 ${w} ${h}`}
        role="img"
        aria-label={(label || tr(lang, "history")) + " · " + unit}
        tabIndex={0}
        onMouseMove={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          setHover(((e.clientX - box.left) * w) / box.width);
        }}
        onMouseLeave={() => setHover(null)}
        onKeyDown={(e) => {
          if (e.key === "ArrowRight" || e.key === "ArrowLeft") {
            e.preventDefault();
            const i = nearest ? valid.indexOf(nearest) : -1;
            setHover(
              x(
                valid[
                  Math.min(
                    valid.length - 1,
                    Math.max(0, i + (e.key === "ArrowRight" ? 1 : -1)),
                  )
                ].at,
              ),
            );
          }
        }}
        onBlur={() => setHover(null)}
      >
        <defs>
          <linearGradient id={id} x1="0" y1="0" x2="0" y2="1">
            <stop offset="0%" stopColor="#00a998" stopOpacity=".24" />
            <stop offset="100%" stopColor="#00a998" stopOpacity=".02" />
          </linearGradient>
        </defs>
        {[0, 1, 2, 3, 4].map((i) => (
          <g key={i}>
            <line
              x1={left}
              x2={w - right}
              y1={y((ymax * i) / 4)}
              y2={y((ymax * i) / 4)}
              stroke="#dfe7e9"
              strokeDasharray="3 4"
            />
            <text x={left - 8} y={y((ymax * i) / 4) + 4} textAnchor="end">
              {new Intl.NumberFormat(lang, {
                notation: "compact",
                maximumFractionDigits: 1,
              }).format((ymax * i) / 4)}
            </text>
          </g>
        ))}
        {[0, 1, 2, 3, 4].map((i) => (
          <text
            key={i}
            x={left + ((w - left - right) * i) / 4}
            y={h - 5}
            textAnchor="middle"
          >
            {new Date(lo + ((hi - lo) * i) / 4).toISOString().slice(11, 16)}
          </text>
        ))}
        {rows.map((group, i) => {
          const d = group
            .map((p, j) => (j ? "L" : "M") + x(p.at) + " " + y(p.value!))
            .join(" ");
          return (
            <g key={i}>
              <path
                fill={"url(#" + id + ")"}
                d={
                  d +
                  " L" +
                  x(group.at(-1)!.at) +
                  " " +
                  base +
                  " L" +
                  x(group[0].at) +
                  " " +
                  base +
                  " Z"
                }
              />
              <path
                d={d}
                fill="none"
                stroke="#009c88"
                strokeWidth="2.4"
                strokeLinejoin="round"
                vectorEffect="non-scaling-stroke"
              />
              {group.length === 1 && (
                <circle
                  cx={x(group[0].at)}
                  cy={y(group[0].value!)}
                  r="3"
                  fill="#009c88"
                />
              )}
            </g>
          );
        })}
        {nearest && (
          <g>
            <line
              x1={x(nearest.at)}
              x2={x(nearest.at)}
              y1={top}
              y2={base}
              stroke="#456"
              strokeDasharray="3 3"
            />
            <circle
              cx={x(nearest.at)}
              cy={y(nearest.value!)}
              r="4"
              fill="#007a70"
            />
          </g>
        )}
      </svg>
      <div className="plot-foot mono">
        {nearest
          ? nearest.at.slice(11, 19) +
            " UTC · " +
            numeric(nearest.value, 2) +
            " " +
            unit
          : "UTC · " + unit}
      </div>
    </div>
  );
}
