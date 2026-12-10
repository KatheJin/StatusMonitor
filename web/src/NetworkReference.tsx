import { useEffect, useState } from "react";
import { Cloud, FlaskConical, Laptop } from "lucide-react";
import { numeric } from "./model";

export const referenceWords: Record<string, [string, string, string]> = {
  reference: ["独立节点参考", "別地点からの観測", "Independent reference"],
  remoteNone: ["本次本机检测未执行云端检测。", "今回の端末診断ではクラウド計測を行っていません。", "This local test did not run a cloud check."],
  offlineOnly: ["此页面仅可读取回执，云端调用未启用。", "この画面では記録の読み込みのみ可能です。クラウド実行は無効です。", "This page reads saved receipts. Cloud execution is disabled."],
  reviewScope: ["本机报告只记录这台电脑的结果。要判断其他地点是否也遇到同一问题，需要同一张票据、同一目标和时间可对齐的两端观测。", "この端末の結果だけでは、別の地点でも同じ症状が出たかは分かりません。比較には、同じチケット・接続先で時刻を照合できる両地点の記録が必要です。", "This report covers one computer. To tell whether another location saw the same symptom, both observations must share a ticket and target and meet the time alignment limit."],
  addReference: ["加入该票据的参考端观测", "同じチケットの比較地点の観測を加える", "Include the reference for this ticket"],
  localResponded: ["只看本地，这条路径当时收到了响应。其他地点的可达性未知。", "端末側ではこの経路で応答がありました。他の地点から到達できたかは不明です。", "Locally, this path received a response. Reachability from elsewhere is unknown."],
  localHttpError: ["只看本地，HTTP 请求收到了错误响应。其他地点是否也收到此错误仍未知。", "端末側では HTTP エラー応答がありました。他の地点でも同じエラーが出たかは不明です。", "Locally, the HTTP request received an error response. Whether another location saw it is unknown."],
  localNoResponse: ["只看本地，未取得 HTTP 状态码。目标是否仍能从其他路径访问尚不清楚。", "端末側では HTTP ステータスを取得できませんでした。他の経路で接続できたかは不明です。", "Locally, no HTTP status was obtained. Reachability over another path is unknown."],
  localUnmeasured: ["这张票据没有有效的本地测量，无法判断本地是否可达。", "このチケットには有効な端末側の計測がなく、到達性は不明です。", "This ticket has no usable local measurement. Local reachability is unknown."],
  splitTcp: ["本地 TCP 连接失败时，参考端获得了 HTTP 响应。可先核对本地的目标地址和路由，具体在哪一跳失败仍未知。", "端末側の TCP 接続が失敗した時間帯に、比較地点では HTTP 応答がありました。端末側の宛先アドレスと経路を確認してください。障害箇所は未特定です。", "The reference received an HTTP response during the local TCP failure. Check the local destination address and route. The failing hop is unknown."],
  sharedHttp: ["两条路径都收到了相同的 HTTP 错误。请核对同一时段的服务和中间节点日志，确认是谁返回了该状态码。", "両経路で同じ HTTP エラーが返りました。その時刻のサービスと中継機器のログで、どこが応答したかを確認してください。", "Both paths received the same HTTP error. Check service and intermediary logs for that interval to identify which component returned it."],
  twoResponses: ["这段时间内，两条路径均可达。持续可用性和其他时段的间歇故障仍需更多观测。", "この時間帯は両経路で到達できました。継続的な稼働状況や他の時間帯の断続的な障害を判断するには、追加の記録が必要です。", "Both paths were reachable in this interval. Assessing continuous availability or intermittent failures at other times needs more observations."],
  ticketWindow: ["票据有效期（UTC）", "チケットの有効期間（UTC）", "Ticket validity (UTC)"],
  expiredReadOnly: ["票据到期后仍可阅读原始记录。缺少回执时，须核对原派发记录。", "期限後も元の記録は閲覧できます。記録が欠けている場合は、元の実行記録を確認してください。", "Saved observations remain readable after expiry. For a missing receipt, check the original dispatch record."],
  historicOnly: ["这条记录仅描述当时的 EC2。当前 Windows 报告有独立的观测时间。", "この記録が示すのは当時の EC2 の状態です。表示中の Windows 診断は別の観測です。", "This receipt describes EC2 at the recorded time. The Windows report is a separate observation."],
  selectedTrial: ["所选 Ticket 的检测结果", "選択したチケットの観測結果", "Observations for the selected ticket"],
  ticket_local: ["该票 Windows 端", "このチケットの Windows 側", "Windows on this ticket"],
  ticket_remote: ["该票 EC2 端", "このチケットの EC2 側", "EC2 on this ticket"],
  archiveScope: ["已核对所选文件中的回执、请求和时间。AWS 实例身份未经独立核实。", "選択したファイルの記録・要求・時刻を照合しました。AWS インスタンスの身元は独立に確認していません。", "The saved receipt, request and times agree. The AWS instance identity has no independent verification."],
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
type Observation = {utc: string; status: number | null; outcome: string; quality: "observed" | "skipped" | "missing"; elapsed_ms: number | null; clock_error_ms: number | null};
type Case = {target: string; comparison: string; local: Observation | null; remote: Observation | null};
type References = {
  pilot: {state: "history"; remote: Observation} | {state: "not_configured" | "unavailable"};
  study: {state: "lab"; cases: Case[]} | {state: "not_configured" | "unavailable"};
  pair?: ({state: "selected"; issued: string; expires?: string} & Case) | {state:"not_configured" | "unavailable"};
};

function Seen({row, t}: {row: Observation; t: T}) {
  return <div className="ref-observation">
    <strong>HEAD · {t(row.outcome)} {row.status}</strong>
    <time dateTime={row.utc}>{row.utc.replace("T", " ").replace(/(?:Z|\+00:00)$/, "")} UTC</time>
    <small>{t("elapsed_ms")} {numeric(row.elapsed_ms)} ms · {row.clock_error_ms == null
      ? t("clockUnknown") : t("clockBound") + " " + numeric(row.clock_error_ms) + " ms"}</small>
  </div>;
}

function localReading(row: Observation | null) {
  if (row?.quality !== "observed") return "localUnmeasured";
  if (row.outcome === "http_status_error") return "localHttpError";
  return row.status === null ? "localNoResponse" : "localResponded";
}

function pairedReading(trial: Case) {
  // Only refine conclusions already admitted by the receipt and clock comparator.
  if (trial.comparison === "both_responded") return "twoResponses";
  if (trial.comparison === "same_observed_failure" && trial.local?.outcome === "http_status_error") return "sharedHttp";
  if (trial.comparison === "different_observations" && trial.local?.outcome === "tcp_failure" &&
      trial.remote?.status != null) return "splitTcp";
  return trial.comparison;
}

function Compared({trial, lab, t}: {trial: Case; lab: boolean; t: T}) {
  const [includeRemote, setIncludeRemote] = useState(false);
  return <>
    <label className="ref-include"><input type="checkbox" checked={includeRemote} onChange={e => setIncludeRemote(e.target.checked)}/>
      {" "}{t("addReference")}</label>
    <div className="ref-pair">
      <div>
        <h4><Laptop size={16}/> {t(lab ? "isolated_local" : "ticket_local")}</h4>
        {trial.local ? <Seen row={trial.local} t={t}/> : t("missingLocal")}
        <p>{t(localReading(trial.local))}</p>
      </div>
      {includeRemote && <div>
        <h4><Cloud size={16}/> {t(lab ? "isolated_remote" : "ticket_remote")}</h4>
        {trial.remote ? <Seen row={trial.remote} t={t}/> : t("missingRemote")}
        <p><strong>{t(pairedReading(trial))}</strong> {t("rootUnknown")}</p>
      </div>}
    </div>
  </>;
}

export function NetworkReference({t, tick, expanded}: {t: T; tick: number; expanded?: boolean}) {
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
  return <details open={expanded} className="net-reference"><summary><Cloud size={19}/> {t("reference")}</summary>
    <p>{t("remoteNone")} {t("reviewScope")} {t("offlineOnly")}</p>
    {failed ? <p role="alert">{t("importFailed")}</p> : !data ? <p>{t("loading")}</p> : <>
      {data.pair?.state === "selected" && <section>
        <h3>{t("selectedTrial")} · {data.pair.target}</h3>
        <p>{t("ticketWindow")} <time>{data.pair.issued}</time>{data.pair.expires && <> – <time>{data.pair.expires}</time></>}</p>
        <p>{t("expiredReadOnly")}</p>
        <Compared trial={data.pair} lab={false} t={t}/>
      </section>}
      {data.pair?.state === "unavailable" && <p>{t("selectedTrial")} · {t("importFailed")}</p>}
      <h3>{t("historyPilot")}</h3>
      {data.pilot.state === "history" ? <>
        <Seen row={data.pilot.remote} t={t}/>
        <p>{t("archiveScope")}</p>
        <p>{t("missingLocal")} · {t("historicOnly")} {t("rootUnknown")}</p>
      </> : <p>{t(data.pilot.state === "unavailable" ? "importFailed" : "noArchive")}</p>}
      {data.study.state === "unavailable" && <p>{t("labCompare")} · {t("importFailed")}</p>}
      {data.study.state === "lab" && trial && <section className="ref-study">
        <h3><FlaskConical size={16}/> {t("labCompare")}</h3>
        <p>{t("labContext")}</p>
        <label>{t("case")} <select value={index} onChange={e => setIndex(Number(e.target.value))}>
          {data.study.cases.map((c,i) => <option key={i} value={i}>{t("lab_"+c.target)}{!c.remote ? " · "+t("missingRemote") : !c.local ? " · "+t("missingLocal") : ""}</option>)}
        </select></label>
        <Compared key={index} trial={trial} lab t={t}/>
      </section>}
    </>}
  </details>;
}
