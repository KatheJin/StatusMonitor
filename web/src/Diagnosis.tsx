import { useEffect, useRef, useState } from "react";
import { ScanSearch, ArrowRight, CircleStop } from "lucide-react";
import { native } from "./desktopData";
import { textFor, roleNames, type Selection } from "./evidenceText";
import type { Saved } from "./HistoryComparison";
import "./diagnosis.css";

type Question = "when" | "count" | "coverage";
type Lane = {
  reply: number;
  planned: number;
  timeout: number;
  unreachable: number;
  missing: number;
  unavailable: number;
};
type Group = {
  first: number;
  last: number;
  rounds: number;
  span: number;
  nominal: number;
  reply: number;
  unknown: number;
};
type Evidence = {
  id: string;
  query: string;
  start: number;
  end: number;
  cadence: number;
  limit: string;
  roles: Record<string, Lane>;
  source: "saved-icmp" | "synthetic" | "loopback";
  joint: null | { rounds: number; reply: number; timeout: number; unreachable: number; unknown: number };
  groups: Group[];
  gateway_events: { at: number; status: "timeout" | "unreachable" }[];
};
type Reply = {
  state: string;
  step?: string;
  facts: Evidence[];
  calls: number;
  elapsed_ms: number;
  steps: { action: string; ms: number }[];
};
type Props = Selection & { zoom: (a: number, b: number) => void; sessions: Saved[] };
type Text = ReturnType<typeof textFor>;

function limits(t: Text): Record<string, string> {
  return {
    minute: t(
      "仅有分钟汇总，无法核对同轮。",
      "分集計のみで、同じ回の照合はできません。",
      "Only minute totals remain. Same-round checks are unavailable.",
    ),
    mixed: t(
      "逐秒记录与分钟汇总混合，无法核对整段。",
      "秒単位と分集計が混在し、全体の照合はできません。",
      "Mixed sample and minute data cannot establish a whole-window match.",
    ),
    missing_block: t("部分数据块缺失。", "一部のブロックがありません。", "Some blocks are missing."),
    boundary: t(
      "边界只有汇总，无法拆分。",
      "境界の集計を分割できません。",
      "A boundary summary cannot be split.",
    ),
    incomplete: t(
      "缺少有效的参考读数，无法核对全部轮次。",
      "参照先の有効な記録が足りません。",
      "Incomplete reference readings prevent a full comparison.",
    ),
    empty: t("没有有效读数。", "有効な記録がありません。", "No valid samples."),
    roles: t("所选目标不全。", "必要な対象が不足しています。", "Not all roles are available."),
    narrow: t(
      "请缩小到一小时以内核对同轮。",
      "同じ回の照合には 1 時間以内を選択してください。",
      "Select at most one hour for same-round checks.",
    ),
    truncated: t(
      "异常明细超过 32 条，请缩小范围。",
      "異常の詳細が 32 件を超えました。範囲を絞ってください。",
      "More than 32 events. Narrow the interval.",
    ),
  };
}

function stepText(t: Text): Record<string, string> {
  return {
    selection: t("核对选区", "選択範囲の確認", "Check selection"),
    summary: t("读取摘要", "集計の確認", "Read summary"),
    events: t("核对异常时刻", "異常時刻の照合", "Check events"),
    window: t("复核子时段", "区間の再確認", "Verify subwindow"),
  };
}

function Answer({ answer, question, lang, zoom, sessions, id }: Props & { answer: Reply; question: Question }) {
  const t = textFor(lang),
    names = roleNames(lang),
    steps = stepText(t);
  const [summary, detail, context] = answer.facts;
  const joint = summary.joint;
  const source = {
    "saved-icmp": t("保存的 ICMP 记录", "保存済み ICMP 記録", "Saved ICMP"),
    synthetic: t("合成样例", "合成サンプル", "Synthetic example"),
    loopback: t("试用演示（不联网）", "端末内テスト", "Loopback rehearsal"),
  }[summary.source];
  const session = sessions.find((s) => s.id === id);
  const zone = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const stamp = (n: number) => new Date(n * 1000).toLocaleString(lang, { hour12: false });
  const label = (row: Evidence) => "[" + row.id.slice(0, 8) + "]";
  const limit = answer.facts.find((row) => row.limit)?.limit;
  const channels = Object.entries(summary.roles);
  const total = (field: keyof Lane) => channels.reduce((n, [, lane]) => n + lane[field], 0);
  const complete = channels.every(([, r]) => r.planned > 0 && !r.missing && !r.unavailable);
  const heading = useRef<HTMLDivElement>(null);
  useEffect(() => {
    heading.current?.scrollIntoView({ block: "nearest" });
  }, []);
  return (
    <div className="diag-answer">
      <div ref={heading}>
        <div className="diag-line">
          <b>{t("观测事实", "観測結果", "Observations")}</b>
          <small>
            {source} · {label(summary)}
          </small>
        </div>
        <small>
          {stamp(summary.start)} – {stamp(summary.end)} · {zone} ·{" "}
          {t("不含终点", "終了時刻を除く", "End excluded")}
        </small>
        {question === "coverage" && (
          <strong>
            {complete && !limit
              ? t(
                  "各路计划读数齐全。",
                  "各対象の予定記録が揃っています。",
                  "All scheduled readings are accounted for.",
                )
              : t(
                  "部分证据不足以逐轮核对。",
                  "一部の記録を回ごとに照合できません。",
                  "Evidence is insufficient for a complete round-by-round check.",
                )}
          </strong>
        )}
        {joint && question !== "coverage" && (
          <div className="diag-result" role="status">
            {joint.rounds > 0 ? (
              <>
                <strong>
                  {t("两参考同轮未应答", "両参照先が同時に無応答", "Both references silent")} · {joint.rounds}{" "}
                  {t("轮", "回", "rounds")}
                </strong>
                <span>
                  {t("网关同轮回复", "同じ回のゲートウェイ応答", "Gateway replies in those rounds") +
                    " " +
                    joint.reply +
                    "/" +
                    joint.rounds}
                </span>
                <span>
                  {t("未应答", "無応答", "No reply") +
                    " " +
                    (joint.timeout + joint.unreachable) +
                    " · " +
                    t("未知", "不明", "Unknown") +
                    " " +
                    joint.unknown}
                </span>
              </>
            ) : (
              <strong>
                {t(
                  "所选时段没有两参考同轮未应答的记录。",
                  "選択範囲で両参照先の同時無応答はありません。",
                  "No joint reference silence in the selected interval.",
                )}
              </strong>
            )}
          </div>
        )}
      </div>
      {detail && !limit && (
        <div className="diag-periods">
          <small>
            {t("计划时刻", "予定時刻", "Scheduled times")} · {summary.cadence} s · {label(detail)}
          </small>
          {detail.groups.map((g) => (
            <div className="diag-period" key={g.first}>
              <b>
                {stamp(g.first)} – {stamp(g.last)}
              </b>
              <span>
                {g.rounds} {t("轮", "回", "rounds")} · {t("网关回复", "ゲートウェイ応答", "Gateway replies")}{" "}
                {g.reply}/{g.rounds}
                {" · "}
                {t("未知", "不明", "Unknown")} {g.unknown}
              </span>
              <span>
                {t("首尾跨度", "最初から最後", "Span")} {g.span} s ·{" "}
                {t("估算覆盖", "推定範囲", "Nominal coverage")} {g.nominal} s
              </span>
              <button type="button" onClick={() => zoom(g.first, Math.min(summary.end, g.last + 1))}>
                {t("核对原始时段", "元の区間を確認", "Inspect interval")} <ArrowRight size={14} />
              </button>
            </div>
          ))}
          {detail.gateway_events.map((e) => (
            <div key={e.at}>
              {names.gateway} · {stamp(e.at)} ·{" "}
              {e.status === "timeout"
                ? t("超时", "タイムアウト", "Timeout")
                : t("不可达", "到達不可", "Unreachable")}
            </div>
          ))}
        </div>
      )}
      {context && (
        <small>
          {steps.window} · {stamp(context.start)} – {stamp(context.end)} · {label(context)}
          {" · "}
          {names.gateway} {t("漏采 / 不可测", "欠測 / 測定不可", "Missing / unavailable")}{" "}
          {context.roles.gateway.missing} / {context.roles.gateway.unavailable}
        </small>
      )}
      <div className="ev-scroll">
        <table>
          <thead>
            <tr>
              <th>{t("目标", "対象", "Target")}</th>
              <th>{t("回复 / 计划", "応答 / 予定", "Replies / planned")}</th>
              <th>{t("超时", "タイムアウト", "Timeout")}</th>
              <th>{t("不可达", "到達不可", "Unreachable")}</th>
              <th>{t("漏采", "欠測", "Missing")}</th>
              <th>{t("不可测", "測定不可", "Unavailable")}</th>
            </tr>
          </thead>
          <tbody>
            {channels.map(([role, r]) => (
              <tr key={role}>
                <td>{names[role]}</td>
                <td>{r.reply + "/" + r.planned}</td>
                <td>{r.timeout}</td>
                <td>{r.unreachable}</td>
                <td>{r.missing}</td>
                <td>{r.unavailable}</td>
              </tr>
            ))}
          </tbody>
          <tfoot>
            <tr>
              <th scope="row">{t("合计", "合計", "Total")}</th>
              <td>{total("reply") + "/" + total("planned")}</td>
              <td>{total("timeout")}</td>
              <td>{total("unreachable")}</td>
              <td>{total("missing")}</td>
              <td>{total("unavailable")}</td>
            </tr>
          </tfoot>
        </table>
      </div>
      <h4>{t("无法确定", "判断できないこと", "What remains unknown")}</h4>
      {limit && (
        <p className="diag-limit" role="status">
          {limits(t)[limit]}
        </p>
      )}
      <p>
        {t(
          "回显结果无法证明会议丢包、运营商责任或实际断网时长。",
          "応答結果から会議の損失、通信事業者の責任、実際の切断時間は特定できません。",
          "Echo results cannot establish call packet loss, carrier responsibility or outage duration.",
        )}
      </p>
      <h4>{t("建议验证", "次の確認", "Suggested check")}</h4>
      <p>
        {t(
          "对照同一时段会议软件的音频统计。",
          "同じ時間帯の会議アプリの音声統計と比較してください。",
          "Compare audio statistics in the meeting app for the same interval.",
        )}
      </p>
      <details>
        <summary>
          {t("查询与出处", "照会と出典", "Queries and sources")} · {answer.calls} · {answer.elapsed_ms} ms
        </summary>
        {answer.facts.map((row, i) => (
          <small key={row.id}>
            {steps[row.query]} · {answer.steps[i].ms} ms · {source} · {label(row)}
            <br />
            {new Date(row.start * 1000).toISOString()} – {new Date(row.end * 1000).toISOString()} · UTC
            <br />
            <code>{row.id}</code>
          </small>
        ))}
      </details>
      {session?.end != null && (
        <button type="button" onClick={() => zoom(session.start, session.end!)}>
          {t("返回完整会话", "セッション全体に戻る", "Return to full session")}
        </button>
      )}
    </div>
  );
}

export function Diagnosis(props: Props) {
  const { lang, id, start, end } = props,
    t = textFor(lang);
  const questions: Record<Question, string> = {
    when: t(
      "两参考同时未应答时，网关有回复吗？发生在何时？",
      "両参照先が無応答のとき、ゲートウェイは応答した？ いつ？",
      "When both references were silent, did the gateway reply? When?",
    ),
    count: t("同轮未应答有多少次？", "同時無応答は何回？", "How many shared misses?"),
    coverage: t("证据是否完整？", "記録は揃っている？", "Is the evidence complete?"),
  };
  const [question, pick] = useState<Question>("when");
  const [answer, show] = useState<Reply>();
  const [step, setStep] = useState("");
  const [notice, say] = useState("");
  const token = useRef("");
  const timer = useRef<number | undefined>(undefined);
  const deadline = useRef<number | undefined>(undefined);
  const request = useRef<AbortController | undefined>(undefined);
  function release() {
    const run = token.current;
    token.current = "";
    request.current?.abort();
    window.clearTimeout(timer.current);
    window.clearTimeout(deadline.current);
    if (run)
      void native("diagnosisCancel", lang, JSON.stringify({ run }), AbortSignal.timeout(3000)).catch(() => {});
  }
  useEffect(() => release, [id, start, end, lang]);
  function clear(message = "") {
    release();
    setStep("");
    show(undefined);
    say(message);
  }
  function startAnalysis() {
    if (token.current) return;
    clear();
    const run = Array.from(crypto.getRandomValues(new Uint8Array(16)), (n) =>
      n.toString(16).padStart(2, "0"),
    ).join("");
    token.current = run;
    request.current = new AbortController();
    setStep("selection");
    const failure = t(
      "分析未完成。请核对时段后重试。",
      "分析未完了。区間を確認して再試行してください。",
      "Analysis incomplete. Check the interval and try again.",
    );
    deadline.current = window.setTimeout(() => {
      if (token.current === run) clear(failure);
    }, 15000);
    async function read(initial = false) {
      try {
        const value = (await native(
          initial ? "diagnosisStart" : "diagnosisPoll",
          lang,
          JSON.stringify(initial ? { run, key: id, start, end, question } : { run }),
          request.current?.signal,
        )) as Reply;
        if (token.current !== run) return;
        if (value.state === "running") {
          setStep(value.step || "selection");
          timer.current = window.setTimeout(() => void read(), 90);
          return;
        }
        if (
          !["success", "insufficient"].includes(value.state) ||
          !value.facts.length ||
          value.steps.length !== value.facts.length ||
          value.facts.some((f) => f.start < start || f.end > end || f.start >= f.end)
        )
          throw Error();
        window.clearTimeout(deadline.current);
        token.current = "";
        setStep("");
        show(value);
      } catch {
        if (token.current === run) clear(failure);
      }
    }
    void read(true);
  }
  return (
    <section className="diag" aria-label={t("本地规则分析", "ローカルルール分析", "Local rule analysis")}>
      <div className="diag-line">
        <b>
          <ScanSearch size={17} />
          {t("本地规则分析", "ローカルルール分析", "Local rule analysis")}
        </b>
        <small>{t("仅此选区 · 不上传", "選択範囲のみ · 送信なし", "This selection only · No upload")}</small>
      </div>
      <div className="diag-choices">
        {(Object.keys(questions) as Question[]).map((q) => (
          <button
            type="button"
            key={q}
            aria-pressed={question === q}
            disabled={!!step}
            onClick={() => {
              clear();
              pick(q);
            }}
          >
            {questions[q]}
          </button>
        ))}
      </div>
      <div className="diag-controls">
        <button type="button" className="primary" disabled={!!step} onClick={startAnalysis}>
          {t("分析这段记录", "この記録を分析", "Analyze this selection")}
        </button>
        {(step || answer) && (
          <button
            type="button"
            onClick={() =>
              clear(t("已停止并清除分析。", "分析を停止し消去しました。", "Analysis stopped and cleared."))
            }
          >
            <CircleStop size={15} />
            {t("停止并清除分析", "分析を停止して消去", "Stop and clear analysis")}
          </button>
        )}
        <span role="status">{step ? stepText(t)[step] + "…" : notice}</span>
      </div>
      {answer && <Answer {...props} question={question} answer={answer} />}
    </section>
  );
}
