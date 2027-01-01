import { Activity } from "lucide-react";

export const assessmentWords: Record<string,[string,string,string]> = {
  evidence_conflict:["同一请求的证据相互冲突，暂时无法确认结果。","同じ要求の観測に矛盾があり、結果は確定できません。","Evidence for the same request conflicts. Its result is uncertain."],
  inspect_records:["核对同一目标的解析、套接字及 HTTP 记录的时间和身份。","同じ宛先の名前解決、ソケット、HTTP 記録の時刻と識別子を照合してください。","Check the identity and timing of the DNS, socket and HTTP records for that target."],
  separateReference:["独立节点回执使用自己的检测时间和身份，可在下方参考区查看。","別地点の記録は固有の観測時刻と識別子を持ちます。下の参照欄で確認できます。","Independent receipts have their own observation time and identity. See the reference panel below."],
  layer_host:["电脑资源","端末の資源","Host resources"],
  layer_interface:["网卡","ネットワーク アダプター","Adapter"],
  layer_gateway:["网关","ゲートウェイ","Gateway"],
  layer_dns:["名称解析","名前解決","Name resolution"],
  layer_http:["应用连接","アプリ接続","Application path"],
  gateway_answered:["网关已应答","ゲートウェイ応答あり","Gateway replied"],
  partial_host:["部分 CPU、内存或磁盘延迟读数缺失。","CPU・メモリ・ディスク遅延の一部は未観測です。","Some CPU, memory or disk latency readings are unavailable."],
  adapter_path_unlinked:["有网卡提示，但缺少它参与被测路径的证据。","アダプターの所見はありますが、測定経路との関連は未確認です。","An adapter signal could not be attributed to the measured path."],
  resource_signal:["达到检查阈值","確認の目安に到達","Inspection threshold crossed"],
  sampled_resources:["已采样项目未达提示阈值","測定した項目は注意の目安未満","No threshold crossed in available readings"],
  interface_sampled:["有接口样本","アダプターの測定あり","Adapter samples available"],
  dns_unconfirmed:["未独立确认系统解析","OS の名前解決は未確認","System resolution unconfirmed"],
  partial_response:["部分连接已响应","一部の接続が応答","Some connections responded"],
  unmeasured:["未取得有效传输证据","有効な通信観測なし","No verified transfer"],
  resourceRule:["CPU ≥85%、磁盘 ≥20 ms/op 或可用内存 ≤512 MiB","CPU ≥85%、ディスク ≥20 ms/op、または空きメモリ ≤512 MiB","CPU ≥85%, disk ≥20 ms/op or available memory ≤512 MiB"],
  assessment: ["综合诊断","総合診断","Diagnostic assessment"],
  scoped_failure: ["本次检测记录到特定目标或路径失败，原因尚待核实。","今回の特定の宛先または経路で失敗を観測しました。原因は未確定です。","A measured target or path failed. Its cause remains open."],
  multiple_failures: ["多个目标出现失败，需进一步区分共同路径和各目标的问题。","複数の宛先で失敗しました。共通経路と個別の障害を切り分けてください。","Several targets failed. Compare the shared path with each destination."],
  signals_observed: ["检测发现需要核对的资源或性能变化，详情见下方证据。","資源または性能に確認すべき兆候があります。下の観測を確認してください。","Resource or performance observations warrant a closer look."],
  measured_success: ["本次被测连接已响应。","今回測定した接続は応答しました。","The measured connection responded."],
  local_observation: ["本机公网观测","端末からの外部観測","Local public-path observation"],
  gateway_and_loopback: ["路由器与本机网页","ゲートウェイ実測・HTTP は端末内","Gateway and loopback HTTP"],
  local_fixture: ["本机演示","端末内の試験","Loopback experiment"],
  configuration: ["只读配置","読み取り専用の設定確認","Configuration inspection"],
  synthetic_fixture: ["合成验收样本","合成検証データ","Synthetic acceptance fixture"],
  diagnosticFacts: ["主要发现","主な所見","Findings"],
  diagnosticDetails: ["判断依据与证据","判断根拠と観測","Reasoning and evidence"],
  limits: ["仍无法确定","判断できない点","Still unknown"],
  baselineTitle: ["历史延迟基准","過去の遅延との比較","Latency against history"],
  baseline_insufficient: ["可比较的历史样本不足，尚不能判断是否比平时慢。","比較できる過去の測定が不足し、通常より遅いかは判断できません。","Comparable history is insufficient to judge a slowdown."],
  within_reference: ["在参考范围内","参考範囲内","Within reference range"],
  baselineN: ["可比样本","比較対象","Comparable samples"],
  medianLabel: ["历史中位数","過去の中央値","Historical median"],
  limitLabel: ["提示阈值","注意の目安","Alert threshold"],
  currentLatency: ["本次耗时","今回の所要時間","Current duration"],
  path_evidence: ["部分连接缺少可验证的路径或传输证据。","一部の接続で経路または通信の確認ができません。","Some paths lack verified transport evidence."],
  gateway_evidence: ["缺少实际网关的完整 Echo 观测。","実ゲートウェイの Echo 観測が不十分です。","Complete gateway Echo evidence is unavailable."],
  host_evidence: ["缺少同期可用的宿主机读数。","同時刻に利用できるホスト測定がありません。","Contemporaneous host readings are unavailable."],
  public_unmeasured: ["该范围没有实测公网可达性。","この範囲ではインターネット到達性を測定していません。","Public reachability was outside this observation."],
  incomplete_run: ["本轮检测未完整结束。","この診断は完了していません。","This run did not finish."],
  dns_issue: ["系统名称解析失败或超时","システムの名前解決に失敗、またはタイムアウト","System name resolution failed or timed out"],
  tcp_issue: ["TCP 连接未建立","TCP 接続を確立できず","TCP connection failed"],
  tls_issue: ["TLS 握手或证书校验失败","TLS ハンドシェイクまたは証明書検証に失敗","TLS handshake or verification failed"],
  http_issue: ["对端返回 HTTP 错误状态","接続先が HTTP エラーを応答","HTTP responder returned an error"],
  timeout_issue: ["请求超过时限","要求がタイムアウト","Request timed out"],
  protocol_issue: ["传输未取得完整响应","完全な応答を受信できず","Incomplete transport response"],
  proxy_issue: ["代理连接或协商失败","プロキシへの接続または交渉に失敗","Proxy connection or negotiation failed"],
  path_unverified: ["未能核实授权路径","許可された経路を確認できず","Authorized path unverified"],
  latency_rise: ["本次请求超过同条件历史延迟阈值","今回の遅延は同条件の過去の目安を超過","Duration exceeded its comparable historical threshold"],
  echo_incomplete: ["网关 Echo 应答不全","ゲートウェイの Echo 応答が不足","Some gateway Echo replies were absent"],
  gateway_unreachable: ["网关探测返回不可达","ゲートウェイ試験で到達不能を観測","Gateway probe returned unreachable"],
  host_pressure: ["本机资源达到检查阈值","端末の資源が確認の目安に到達","Local resource crossed its inspection threshold"],
  interface_signal: ["物理网卡记录链路或计数器异常信号","物理 NIC のリンクまたはカウンターに兆候あり","Physical adapter reported a link or counter signal"],
  candidate: ["候选解释","考えられる説明","Candidate explanation"],
  unknownCause: ["原因仍未知","原因は未確定","Cause unknown"],
  resolver_or_name: ["名称或解析器可能有问题","名前またはリゾルバーの問題の可能性","Name or resolver issue"],
  path_or_listener: ["连接路径或目标监听可能有问题","経路または待ち受け側の問題の可能性","Path or listener issue"],
  tls_peer_or_trust: ["对端 TLS 配置或本机信任链需要核对","接続先 TLS 設定または端末の信頼チェーンを要確認","Peer TLS configuration or local trust chain"],
  http_responder: ["目标应用或中间服务可能返回了错误","対象アプリまたは中継サービスのエラーの可能性","Application or intermediary may have returned the error"],
  proxy_path: ["本机代理或隧道协商需要核对","ローカルプロキシまたはトンネル交渉を要確認","Local proxy or tunnel negotiation"],
  changed_latency: ["同条件请求耗时上升，变化位置未知","同条件での遅延が増加し、発生箇所は未確定","Longer transfer with an unresolved bottleneck"],
  gateway_or_icmp: ["请检查路由器连接，它也可能限制检测回复","ルーターへの接続を確認してください。応答が制限されている可能性もあります","Check the router connection. It may also limit replies."],
  local_contention: ["本机资源可能受限，尚未确认影响网络请求","端末の資源逼迫の可能性。通信への影響は未確認","Possible local pressure. Impact on the request is unverified."],
  local_interface: ["某个网卡状态需要核对，尚未确认用于本次连接","対象 NIC を要確認。今回の通信で使用したかは未確認","An adapter needs inspection. Its use by this transfer is unverified."],
  compare_connect: ["对照同一路径下两个端点的连接与超时阶段。","同じ経路で両宛先の接続段階とタイムアウトを比較してください。","Compare the connection and timeout stages of both targets on this path."],
  check_tls: ["核对本机时间、证书有效期与目标 TLS 配置。","端末時刻、証明書の有効期間、接続先 TLS 設定を確認してください。","Check the host clock, certificate validity and target TLS configuration."],
  check_http: ["检查该状态码和同时间的目标或中间服务日志。","同時刻の HTTP ステータスと接続先・中継サービスのログを確認してください。","Compare the status with target or intermediary logs at the same time."],
  check_proxy: ["核对此次选择的代理端点与代理本机日志。","選択したプロキシとそのローカルログを確認してください。","Inspect the selected proxy endpoint and its local logs."],
  check_route: ["核实目的路由、指定接口和路径保护状态。","宛先経路、指定インターフェイス、経路保護の状態を確認してください。","Verify the destination route, selected interface and path protection."],
  compare_history: ["比较历史记录中的 TCP、TLS 和首字节阶段。","過去の TCP、TLS、最初のバイトまでの各段階を比較してください。","Compare TCP, TLS and first-byte stages with the cited runs."],
  check_gateway: ["结合当前网关路由与同路径的应用响应核对。","ゲートウェイ経路と同じ経路でのアプリ応答を突き合わせてください。","Check the gateway route alongside application responses on that path."],
  check_host: ["核对同期资源变化，并对照同路径请求时延。","同時刻の資源変動と同経路の遅延を比較してください。","Compare contemporaneous resource readings and request latency."],
  check_interface: ["核对该网卡是否承担本次连接及其链路计数。","その NIC が今回の経路かを確認しリンクカウンターを照合してください。","Check whether this adapter served the path and inspect its link counters."],
  supportRefs: ["支持证据","支持する観測","Supporting observations"],
  contraryRefs: ["限制此解释的对照观测","説明の範囲を限定する対照観測","Counterevidence to a broader failure"],
  ruleBasis: ["触发条件","判断条件","Decision rule"],
  evidenceTime: ["观测时间","観測時刻","Observed at"],
  healthyObserved: ["本次测得的端点未见明确连接故障。","今回測定した宛先に明確な接続障害は見当たりません。","No definite connection failure appeared at the measured endpoints."],
};

type Evidence = {source:string; scope:string; utc:string|null; quality:string; metric:string; value:string|boolean|number|null; unit:string};
type Finding = {rule:string; hypothesis:string; next_check:string; supporting:string[]; contrary:string[]};
type Baseline = {target:string; path:string; state:string; n:number; minimum:number; current_ms:number|null; median_ms:number|null; limit_ms:number|null; mad_ms:number|null; first:string|null; last:string|null; refs:string[]};
export type Assessment = {version:string; origin:string; summary:string; next_check:string; layers:Record<string,string>; findings:Finding[]; missing:string[]; baselines:Baseline[]; evidence:Record<string,Evidence>; independent_reference?:Record<string,string>};
const display = (v:number|null) => v == null ? "—" : String(Number(v.toFixed(2)));
export function NetworkAssessment({a,t}:{a:Assessment;t:(key:string)=>string}) {
  return <section className="net-assessment" aria-label={t("assessment")}>
    <div className="net-verdict" role="status">
      <h3><Activity size={18}/>{t("assessment")} <small>{t(a.origin)}</small></h3>
      <p className="assessment-headline">{t(a.summary)}</p>
      {a.findings.length>0 && <ul>{a.findings.map((f,i)=>{
        const e=a.evidence[f.supporting[0]];
        return <li key={i}>{e && <b>{t(e.scope)} · </b>}{t(f.rule)} {e && typeof e.value==="number" && <strong>{display(e.value)} {e.unit}</strong>}</li>;
      })}</ul>}
      <p><b>{t("next")}</b> · {t(a.next_check)}</p>
    </div>
    <div className="assessment-layers">{Object.entries(a.layers).map(([layer,state])=>
      <div key={layer}><b>{t("layer_"+layer)}</b><span>{t(state)}</span></div>)}</div>
    {a.baselines.length>0 && <div className="net-baselines"><h3>{t("baselineTitle")}</h3>
      {a.baselines.map((b,i)=><div className="net-series" key={i}><div><b>{t(b.target)}</b> <small>{t(b.path)}</small></div>
        <span>{t("currentLatency")} <strong>{display(b.current_ms)} ms</strong></span>
        <span>{t("medianLabel")} <strong>{b.median_ms===null?"—":display(b.median_ms)+" ms"}</strong></span>
        <span>{t("baselineN")} <strong>{b.n} / {b.minimum}</strong></span></div>)}</div>}
    {a.missing.length>0 && <div className="net-limits"><b>{t("limits")}</b><ul>{a.missing.map(m=><li key={m}>{t(m)}</li>)}</ul></div>}
    <details className="assessment-evidence"><summary>{t("diagnosticDetails")}</summary>
      {Object.values(a.independent_reference??{}).some(s=>["history","selected","lab"].includes(s)) && <p>{t("separateReference")}</p>}
      {a.findings.map((f,i)=><article key={i}><h4>{t(f.rule)}</h4><p>{t("candidate")} · {t(f.hypothesis==="unknown"?"unknownCause":f.hypothesis)}</p>
        <p>{t("next")} · {t(f.next_check)}</p><p>{t("supportRefs")} · <code>{f.supporting.join(", ")}</code></p>
        {f.contrary.length>0 && <p>{t("contraryRefs")} · <code>{f.contrary.join(", ")}</code></p>}
        <small>{t("ruleBasis")} · {a.version}/{f.rule} {f.rule==="host_pressure"?t("resourceRule"):""}</small></article>)}
      {a.baselines.map((b,i)=><p key={i}><b>{t(b.target)} · {t(b.state)}</b><br/>{t("limitLabel")} {display(b.limit_ms)} ms · MAD {display(b.mad_ms)} ms<br/>{b.first} {b.last && " → "+b.last}<br/><code>{b.refs.join(", ")}</code></p>)}
      <dl>{Object.entries(a.evidence).map(([id,e])=><div key={id}><dt><code>{id}</code></dt>
        <dd>{t(e.metric)} · {e.value===null?"—":String(e.value)} {e.unit} · {e.scope} · {e.source} · {e.quality} · {e.utc??"—"}</dd></div>)}</dl>
    </details></section>;
}
