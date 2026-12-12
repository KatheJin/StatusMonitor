import { languages, type Lang } from "./i18n";

type Local = Record<Lang, string>;
export type ReportText = {
  text: string;
  language: Lang;
  supporting: string[];
  contrary: string[];
  knowledge: string[];
};
type Fact = { metric: string; source: string; unit: string; scope: string; quality: string; value: number | string | null };
export type Sources = {
  facts: Record<string, Fact>;
  references: Record<string, string>;
  times: Record<string, string | null>;
  missing: string[];
  cards: Record<string, { guidance: Local; limitations: Local; sources: string[] }>;
  included: string[];
};

const labels: Record<string, [string, string, string]> = {
  output: ["AI 诊断报告", "AI 診断レポート", "AI diagnostic report"],
  simulated: ["模拟报告", "模擬レポート", "Simulated report"],
  facts: ["检测证据", "測定結果", "Measurement evidence"],
  retrieved: ["本地检索", "ローカル検索", "Retrieved locally"],
  preview: ["将随请求发送", "送信予定", "In the proposed request"],
  included: ["请求中包含", "リクエストに含む", "Included in the request"],
  local: ["仅供本地参考", "端末内のみ", "Local only"],
  technical: ["查看证据、限制与知识来源", "観測の詳細・制約・出典", "Evidence, limitations and sources"],
  used: ["报告引用", "レポートの参照先", "Cited by the report"],
  empty: ["无", "なし", "None"],
  cpu: ["CPU 占用率", "CPU 使用率", "CPU usage"],
  available_memory: ["可用内存", "空きメモリ", "Available memory"],
  elapsed_ms: ["请求耗时", "所要時間", "Request duration"],
  echo_replies: ["回显回复", "エコー応答", "Echo replies"],
  read_latency: ["读取延迟", "読み取り遅延", "Read latency"],
  write_latency: ["写入延迟", "書き込み遅延", "Write latency"],
  interface: ["网卡", "アダプター", "Adapter"],
  destination_route: ["目标路由", "宛先経路", "Destination route"],
  outcome: ["连接结果", "接続結果", "Connection result"],
};

export function ReportSources({ data, lang, report, translate, received, simulated }: {
  data: Sources;
  lang: Lang;
  report?: ReportText;
  translate: (key: string) => string;
  received: boolean;
  simulated: boolean;
}) {
  const t = (key: string) => labels[key]?.[languages.indexOf(lang)] ?? translate(key);
  function fact(f: Fact) {
    if (f.unit === "HTTP") return "HTTP " + (f.value ?? "—");
    const metric = f.metric === "transfer" ? "outcome" : f.metric;
    return [t(metric), f.value ?? "—", typeof f.value === "number" ? f.unit : ""].join(" ").trim();
  }
  const cards = Object.entries(data.cards);
  return <div className="report-sources">
    {report && <article lang={report.language}>
      <h3>{t(simulated ? "simulated" : "output")}</h3>
      <p>{report.text}</p>
      <small>{t("supportRefs")} · {report.supporting.join(", ")}
        {report.contrary.length > 0 && <> · {t("contraryRefs")} · {report.contrary.join(", ")}</>}</small>
      <p>{t("used")} · {report.knowledge.join(", ") || t("empty")}</p>
    </article>}
    <p><b>{t("facts")}</b> · {Object.entries(data.facts).map(([id, f]) => id + " " + fact(f)).join(" · ") || "—"}</p>
    <p><b>{t("retrieved")}</b> · {cards.map(([id]) => id).join(", ") || t("empty")}</p>
    <p><b>{t(received ? "included" : "preview")}</b> · {data.included.join(", ") || t("empty")}</p>
    <details>
      <summary>{t("technical")}</summary>
      {Object.entries(data.facts).map(([id, f]) => <p key={id}>
        <b>{id}</b> · {fact(f)} · {f.source} · {f.scope} · {f.quality}<br />
        {t("evidenceTime")} · {data.times[id] ?? "—"}<br /><code>{data.references[id]}</code>
      </p>)}
      {data.missing.map(key => <p key={key}>{translate(key)}</p>)}
      {cards.map(([id, card]) => <section key={id}>
        <h4>{id} · {t(data.included.includes(id) ? (received ? "included" : "preview") : "local")}</h4>
        <p>{card.guidance[lang]}</p>
        <p>{card.limitations[lang]}</p>
        {card.sources.map(source => <p key={source}><code>{source}</code></p>)}
      </section>)}
    </details>
  </div>;
}
