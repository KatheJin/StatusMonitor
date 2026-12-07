import { useEffect, useState } from "react";
import { Cloud, FlaskConical, Laptop } from "lucide-react";
import { numeric } from "./model";

export const referenceWords: Record<string, [string, string, string]> = {
  reference: ["独立节点参考", "別地点からの観測", "Independent reference"],
  remoteNone: ["本次本机检测未执行云端检测。", "今回の端末診断ではクラウド計測を行っていません。", "This local test did not run a cloud check."],
  offlineOnly: ["此页面仅可读取回执，云端调用未启用。", "この画面では記録の読み込みのみ可能です。クラウド実行は無効です。", "This page reads saved receipts. Cloud execution is disabled."],
  selectedTrial: ["所选 Ticket 的检测结果", "選択したチケットの観測結果", "Observations for the selected ticket"],
  ticket_local: ["该票 Windows 端", "このチケットの Windows 側", "Windows on this ticket"],
  ticket_remote: ["该票 EC2 端", "このチケットの EC2 側", "EC2 on this ticket"],
  historyPilot: ["历史 EC2 观测", "過去の EC2 観測", "Historical EC2 observation"],
  noArchive: ["尚未导入历史回执。", "過去の記録は読み込まれていません。", "No historical receipt imported."],
  importFailed: ["参考证据不可用，无法核验记录。", "参照記録を検証できないため表示できません。", "Reference evidence is unavailable or could not be verified."],
  labCompare: ["隔离实验对照", "隔離環境での比較", "Isolated lab comparison"],
  labContext: ["同一宿主机的两个隔离网络。两端结果仅属于所选实验。", "同一ホスト上の別々の隔離ネットワークです。両地点の結果は選択した試験のものです。", "Two isolated networks on one host. Both observations belong to the selected trial."],
  case: ["实验记录", "試験記録", "Trial record"],
  isolated_local: ["实验本地端", "試験のローカル側", "Local lab node"],
  isolated_remote: ["本次实验参考端", "この試験の比較地点", "Reference in this trial"],
  missingLocal: ["缺少同票本地观测", "同じチケットのローカル観測なし", "Local observation missing for this ticket"],
  missingRemote: ["缺少同票参考端观测", "同じチケットの比較地点の観測なし", "Reference observation missing for this ticket"],
  clockUnknown: ["时钟误差未验证", "時計誤差の上限は未検証", "Clock uncertainty unverified"],
  clockBound: ["时钟误差上界", "時計誤差の上限", "Clock error bound"],
  missing_observer: ["缺少一端记录，无法比较这两条路径。", "一方の記録がなく、両経路は比較できません。", "A receipt is missing. These paths cannot be compared."],
  clock_unverified: ["同票回执已齐，时钟误差未知，无法作同步对照。", "両地点の記録はありますが、時計誤差が不明で同時比較はできません。", "Both receipts are present. Unknown clock uncertainty prevents a timed comparison."],
  time_unaligned: ["两端时间超出对齐范围。", "両地点の観測が許容時間差を超えています。", "The observations fall outside the alignment limit."],
  insufficient_evidence: ["有同票回执，但缺少有效测量。", "同じチケットの記録はありますが、有効な計測が不足しています。", "Matched receipts contain insufficient measurements."],
  pair_both_responded: ["两端在对齐时段均收到成功或重定向响应。", "時間の合う両地点で成功またはリダイレクトを確認しました。", "Both paths received success or a redirect within the alignment limit."],
  same_observed_failure: ["两端在对齐时段观察到相同失败，可优先核查共同环节。", "同じ時間帯に両地点で同じ失敗を観測しました。共通部分から確認できます。", "Both paths observed the same failure within the alignment limit. Check shared dependencies."],
  different_observations: ["同一目标在两端的结果不同，可优先核查两条路径的差异。", "同じ接続先でも両地点の結果が異なります。経路の違いを確認してください。", "The same target behaved differently at each node. Investigate where their paths differ."],
  rootUnknown: ["故障原因尚未确定。", "原因は特定できていません。", "The cause remains undetermined."],
  lab_healthy: ["正常响应", "正常応答", "Healthy response"],
  lab_slow: ["慢响应", "応答遅延", "Slow response"],
  lab_unavailable: ["服务错误", "サービスエラー", "Service error"],
  lab_timeout: ["超时", "タイムアウト", "Timeout"],
  lab_split: ["路径差异", "経路差", "Path difference"],
};

type T = (key: string) => string;
type Observation = {utc: string; status: number | null; outcome: string; elapsed_ms: number | null; clock_error_ms: number | null};
type Case = {target: string; comparison: string; local: Observation | null; remote: Observation | null};
type References = {
  pilot: {state: "history"; remote: Observation} | {state: "not_configured" | "unavailable"};
  study: {state: "lab"; cases: Case[]} | {state: "not_configured" | "unavailable"};
  pair?: ({state: "selected"; issued: string} & Case) | {state:"not_configured" | "unavailable"};
};

function Seen({row, t}: {row: Observation; t: T}) {
  return <div className="ref-observation">
    <strong>{t(row.outcome)} {row.status}</strong>
    <time dateTime={row.utc}>{row.utc.slice(0, 19).replace("T", " ")} UTC</time>
    <small>{t("elapsed_ms")} {numeric(row.elapsed_ms)} ms · {row.clock_error_ms == null
      ? t("clockUnknown") : t("clockBound") + " " + numeric(row.clock_error_ms) + " ms"}</small>
  </div>;
}

function Compared({trial, lab, t}: {trial: Case; lab: boolean; t: T}) {
  return <>
    <div className="ref-pair">{(["local","remote"] as const).map(side=><div key={side}>
      <h4>{side==="local"?<Laptop size={16}/>:<Cloud size={16}/>} {t((lab?"isolated_":"ticket_")+side)}</h4>
      {trial[side] ? <Seen row={trial[side]} t={t}/> : t(side==="local"?"missingLocal":"missingRemote")}
    </div>)}</div>
    <p><strong>{t(trial.comparison==="both_responded" ? "pair_both_responded" : trial.comparison)}</strong> {t("rootUnknown")}</p>
  </>;
}

export function NetworkReference({t, tick}: {t: T; tick: number}) {
  const [data, setData] = useState<References>();
  const [failed, setFailed] = useState(false);
  const [index, setIndex] = useState(0);
  useEffect(() => {
    const abort = new AbortController();
    const timer = setTimeout(() => abort.abort(), 5000);
    let live = true;
    fetch("/api/dashboard/v1/network-reference", {headers: {"X-Dashboard-Client":"dashboard-v1"},
      cache:"no-store", signal:abort.signal}).then(r => {
      if (!r.ok) throw Error();
      return r.json();
    }).then(value => { if (live) { setData(value); setFailed(false); } })
      .catch(() => { if (live) { setFailed(true); setData(undefined); } });
    return () => { live = false; clearTimeout(timer); abort.abort(); };
  }, [tick]);
  const trial = data?.study.state === "lab" ? data.study.cases[index] : undefined;
  return <details className="net-reference"><summary><Cloud size={19}/> {t("reference")}</summary>
    <p>{t("remoteNone")} {t("offlineOnly")}</p>
    {failed ? <p role="alert">{t("importFailed")}</p> : !data ? <p>{t("loading")}</p> : <>
      {data.pair?.state === "selected" && <section>
        <h3>{t("selectedTrial")}</h3><time>{data.pair.issued}</time>
        <Compared trial={data.pair} lab={false} t={t}/>
      </section>}
      {data.pair?.state === "unavailable" && <p>{t("selectedTrial")} · {t("importFailed")}</p>}
      <h3>{t("historyPilot")}</h3>
      {data.pilot.state === "history" ? <>
        <Seen row={data.pilot.remote} t={t}/>
        <p>{t("missingLocal")} · {t("rootUnknown")}</p>
      </> : <p>{t(data.pilot.state === "unavailable" ? "importFailed" : "noArchive")}</p>}
      {data.study.state === "unavailable" && <p>{t("labCompare")} · {t("importFailed")}</p>}
      {data.study.state === "lab" && trial && <section className="ref-study">
        <h3><FlaskConical size={16}/> {t("labCompare")}</h3>
        <p>{t("labContext")}</p>
        <label>{t("case")} <select value={index} onChange={e => setIndex(Number(e.target.value))}>
          {data.study.cases.map((c,i) => <option key={i} value={i}>{t("lab_"+c.target)}{!c.remote ? " · "+t("missingRemote") : !c.local ? " · "+t("missingLocal") : ""}</option>)}
        </select></label>
        <Compared trial={trial} lab t={t}/>
      </section>}
    </>}
  </details>;
}
