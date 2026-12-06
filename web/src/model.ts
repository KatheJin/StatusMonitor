// Date arithmetic is millisecond-based, but the API's UTC bounds can carry microseconds.
export function shiftUtc(value: string, milliseconds: number): string {
  const tail = value.match(/\.\d{3}(\d+)(?:Z|[+-])/i)?.[1] ?? "";
  return new Date(Date.parse(value) + milliseconds).toISOString().replace(/Z$/, tail + "Z");
}

export type Monitor = {
  id: number;
  name: string;
  current_revision: number;
  active: boolean;
  revisions: number[];
};
export type Meta = {
  active_network?: boolean;
  diagnostic_journal?: boolean;
  monitors: Monitor[];
  start: string | null;
  end: string | null;
  host_enabled: boolean;
  read_only: boolean;
  bridge?: {
    freshness: "fresh" | "stale" | "unavailable";
    refresh_result: string;
    interval_seconds: number;
    attempted_at: string | null;
  };
};
export type Box<T> = {
  version: "dashboard-v1";
  source: "demo" | "lab" | "production";
  as_of: string | null;
  data: T;
};
export type Check = {
  id: number;
  at: string;
  up: boolean;
  status: number | null;
  ms: number | null;
  prediction: string | null;
  score: number | null;
  threshold: number | null;
};
export type Point = {
  at: string;
  value: number | null;
  quality?: string;
  reason?: string;
};
export type HostSeries = {
  metric: string;
  scope: string;
  unit: string;
  points: Point[];
};
export type EventRow = {
  at: string;
  anchor: string;
  boundary?: "left" | "right" | "both";
  kind: string;
  candidates: { code: string; supporting: string[]; contradictory: string[] }[];
};
export type Timeline = {
  items: EventRow[];
  next: string | null;
  omitted: number;
  evidence: Record<
    string,
    {
      metric: string;
      value: number | string | null;
      unit: string;
      event_at: string;
      source: string;
    }
  >;
};
export type View = {
  title: string;
  origin: string;
  introduction: string[];
  sections: { key: string; title: string; lines: string[] }[];
};
export type Diagnosis = {
  report: {
    diagnostic_run: {
      fallback: boolean;
      mode: string;
      real_llm_report: boolean;
    };
    [key: string]: unknown;
  };
  view: View;
  markdown: string;
};
export type Book = {
  id: string;
  document: string;
  scope: string;
  review: string;
  guidance: string;
  requirements: string;
  limitations: string;
  sources: string[];
};
export type Attempt = {
  ended: string;
  outcome: string | null;
  evidence_id: string;
  status: number | null;
  timings: Record<string, number | null>;
};
export type Summary = {
  scope: {
    start: string;
    end: string;
    monitor: number;
    revision: number;
    snapshot_at: string;
  };
  checks: {
    automatic: number;
    up: number;
    down: number;
    availability: number | null;
  };
  sampling: {
    occupied_slots: number;
    expected_slots: number;
    coverage: number;
  };
  latency: {
    p50_ms: number | null;
    p95_ms: number | null;
    p99_ms: number | null;
    valid_successes: number;
  };
  shadow: { eligible: number; scored: number; coverage: number | null };
  series: Check[];
  runtime: {
    prometheus: {
      samples: Record<string, { value: number; observed_at: string }>;
    };
  };
  incidents: {
    overlapping: number;
    first_20: {
      id: number;
      opened: string;
      closed_in_or_before_period_end: string | null;
    }[];
  };
  recent: EventRow[];
  omitted: number;
  host: Record<string, HostSeries>;
  host_archive: { status: string; cadence_seconds?: number | null };
  paths: {
    status: string;
    vantage?: string;
    endpoints?: Record<string, { zone: string; latest: Attempt | null }>;
  }[];
  comparisons: { code: string; evidence: string[] }[];
};
export async function read<T>(
  path: string,
  signal: AbortSignal,
): Promise<Box<T>> {
  const res = await fetch("/api/dashboard/v1/" + path, {
    headers: { "X-Dashboard-Client": "dashboard-v1" },
    signal,
    cache: "no-store",
  });
  if (!res.ok) throw new Error(String(res.status));
  const data = await res.json();
  if (data.version !== "dashboard-v1") throw new Error("contract");
  return data;
}
export function numeric(value: number | null | undefined, digits = 1) {
  return value == null || !Number.isFinite(value)
    ? "—"
    : Number(value.toFixed(digits)).toString();
}
export const pct = (n: number | null) =>
  n == null ? "—" : numeric(n * 100, 1) + "%";
export const clock = (t: string) => t.slice(11, 19);
export function staleSnapshot(
  freshness: string | undefined,
  asOf: string | null | undefined,
  now: number,
) {
  if (!asOf) return false;
  const age = now - Date.parse(asOf);
  return freshness === "stale" || !Number.isFinite(age) || age >= 360000;
}
export function segments(points: Point[], maxGap: number) {
  const groups: Point[][] = [];
  let group: Point[] = [];
  for (const point of points) {
    if (point.value == null || (point.quality && point.quality !== "ok")) {
      group = [];
      continue;
    }
    if (
      !group.length ||
      Date.parse(point.at) - Date.parse(group[group.length - 1].at) > maxGap
    ) {
      group = [];
      groups.push(group);
    }
    group.push(point);
  }
  return groups;
}
export function saveFile(name: string, content: string, mime: string) {
  const url = URL.createObjectURL(
    new Blob([content], { type: mime + ";charset=utf-8" }),
  );
  const a = document.createElement("a");
  a.href = url;
  a.download = name;
  a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

// Display-only projection. Journal reports and downloads retain the signed evidence and source text.
export function displaySections(view: View): View["sections"] {
  const handbook = view.sections.find(s=>s.key==="knowledge");
  const checks = view.sections.find(s=>s.key==="checks");
  if (!handbook || !checks) return view.sections;
  const descriptions = new Map<string,string>();
  const duplicateDetails = new Set<string>();
  let inCard = false;
  for (const line of handbook.lines) {
    const card = line.match(/^\[(K-[^\]]+)\] (.+)$/);
    if (card) {
      inCard = true;
      if (checks.lines.includes(card[2]+" ["+card[1]+"]")) descriptions.set(line,card[1]);
    } else if (inCard && line.includes(" · ")) {
      duplicateDetails.add(line);
      duplicateDetails.add(line.slice(line.indexOf(" · ")+3));
    }
  }
  return view.sections.map(section=>{
    if (section.key==="checks") return {...section,lines:section.lines.filter(line=>!duplicateDetails.has(line))};
    if (section.key==="knowledge") return {...section,lines:section.lines.map(line=>descriptions.get(line) ?? line)};
    return section;
  });
}
