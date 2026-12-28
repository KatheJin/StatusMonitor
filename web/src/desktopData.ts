import type { NodeConfig } from "./RemoteTests";
import type { Assessment } from "./NetworkAssessment";
import type { Sample } from "./NetworkDiagnostics";
import type { Lang } from "./i18n";

export type Row = { id: string; profile: string; state: string; started: string; outcome?: string | null; website?: string; node?: string };
export type Report = Row & {
  assessment?: Assessment;
  restored?: boolean;
  stages: string[];
  evidence: Record<string, Sample>;
};
export type History = {
  items: Row[];
  shared: string[];
  language: Lang | null;
  available_after: number;
};
export type NativeResult = {
  nodes?: NodeConfig[];
  connected?: boolean;
  installed?: boolean;
  run?: string;
  error?: string;
  cancelled?: boolean;
  state?: string;
  configured?: boolean;
  stagedKey?: boolean;
  simulation?: boolean;
  adapters?: { index: number; up: boolean }[] | null;
  client?: { command: string; args: string[] };
};
type Host = {
  postMessage: (value: string) => void;
  addEventListener: (type: "message", fn: (e: MessageEvent) => void) => void;
  removeEventListener: (type: "message", fn: (e: MessageEvent) => void) => void;
};
const host = (window as Window & { chrome?: { webview?: Host } }).chrome?.webview;
let sequence = 0;
export function native(action: string, lang: Lang, value = "", signal?: AbortSignal): Promise<NativeResult> {
  if (!host) return Promise.reject(Error("native_window_required"));
  const bridge = host,
    id = String(++sequence);
  return new Promise((resolve, reject) => {
    signal?.throwIfAborted();
    const abort = () => {
      bridge.removeEventListener("message", receive);
      reject(Error("cancelled"));
    };
    // A user-controlled picker can stay open; don't replay an unanswered action.
    const receive = (e: MessageEvent) => {
      if (e.data?.id !== id) return;
      signal?.removeEventListener("abort", abort);
      bridge.removeEventListener("message", receive);
      if (e.data.result?.error) reject(Error("unavailable"));
      else resolve(e.data.result);
    };
    bridge.addEventListener("message", receive);
    signal?.addEventListener("abort", abort, {once:true});
    bridge.postMessage(["native", lang, id, action, value].join("|"));
  });
}
export async function request<T>(resource: string, signal?: AbortSignal, mode?: string): Promise<T> {
  const headers: Record<string, string> = { "X-Dashboard-Client": "dashboard-v1" };
  if (mode) {
    headers["X-Network-Action"] = "start-once";
    headers["X-Status-Consent"] = mode;
  }
  const timeout = resource.startsWith("quality?") ? 60000 : 7000;
  const r = await fetch("/api/dashboard/v1/network-" + resource, {
    method: mode ? "POST" : "GET",
    headers,
    cache: "no-store",
    signal: signal ? AbortSignal.any([signal, AbortSignal.timeout(timeout)]) : AbortSignal.timeout(timeout),
  });
  if (!r.ok) throw Error("request");
  return r.json();
}
export const modeKey = (mode: string) =>
  mode === "website" || mode === "paired" ? mode : mode.startsWith("vpn-once")
    ? "vpn"
    : mode.startsWith("path-once/") || mode === "proxy"
      ? "proxy"
      : mode.startsWith("lab/") || mode === "lab-proxy"
        ? "proxyLab"
        : mode === "internet-once"
          ? "internet"
          : mode === "gateway"
            ? "gatewayMode"
            : mode === "lab" ? "loop" : "unknownMode";
