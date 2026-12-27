import { useState } from "react";
import { languages, type Lang } from "./i18n";
import { request } from "./desktopData";
import "./evidenceReview.css";

export type Selection = { lang: Lang; id: string; start: number; end: number };
type Review = {
  start: number; end: number; reference: string;
  sources: { raw: number; minute: number; missing: number; excluded: number };
  roles: Record<string, { expected: number; valid: number; unavailable: number; missing: number;
    p95: number|null; counts: { timeout: number; unreachable: number } }>;
  pair: null | { rounds: number; gatewayReplies: number; unknown: number; span_s: number; nominal_s: number };
  pairing: boolean; truncated: boolean;
  detail: { role: string; slot: number; observed_ms: number|null; status: string }[];
};
export const textFor = (lang: Lang) => (zh: string, ja: string, en: string) => [zh,ja,en][languages.indexOf(lang)];
export const roleNames = (lang: Lang): Record<string,string> => {
  const t=textFor(lang);
  return {gateway:t("网关","ゲートウェイ","Gateway"),ref1:t("参考 1","参照先 1","Reference 1"),ref2:t("参考 2","参照先 2","Reference 2")};
};

export function EvidenceReview(props: Selection & {zoom: (a:number,b:number)=>void}) {
  const {lang,id,start,end,zoom}=props;
  const [view,set]=useState<Review>();
  const [status,show]=useState("");
  const t=textFor(lang), labels=roleNames(lang);
  const stamp=(n:number)=>new Date(n*1000).toLocaleString(lang,{hour12:false});
  async function load(){
    show(t("正在读取…","読み込み中…","Reading…"));
    set(undefined);
    try{
      const params=new URLSearchParams({key:id,start:String(start),end:String(end)});
      set(await request<Review>("evidence?"+params));
      show("");
    }catch{show(t("当前无法核对，请缩小选区或稍后重试。","範囲を狭めるか、後で再試行してください。","Select a shorter interval or try again later."));}
  }
  return <div className="ev-review">
    <button type="button" onClick={load}>{t("核对选区证据","選択範囲を検証","Check selected evidence")}</button>
    {status && <p role="status">{status}</p>}
    {view && <div>
      <p>{stamp(view.start)} – {stamp(view.end)} · {t("本地时间","現地時刻","Local time")}</p>
      <div className="ev-scroll"><table><thead><tr>
        <th>{t("目标","対象","Target")}</th><th>{t("有效 / 计划","有効 / 予定","Valid / planned")}</th>
        <th>{t("未应答 / 有效","無応答 / 有効","No reply / valid")}</th>
        <th>{t("漏采 · 不可测","欠測 · 測定不可","Missing · unavailable")}</th><th>P95</th>
      </tr></thead><tbody>{Object.entries(view.roles).map(([name,r])=>
        <tr key={name}><td>{labels[name]}</td><td>{r.expected?r.valid+"/"+r.expected:"—"}</td>
          <td>{r.valid?(r.counts.timeout+r.counts.unreachable)+"/"+r.valid:"—"}</td>
          <td>{r.missing} · {r.unavailable}</td><td>{r.p95==null?"—":r.p95+" ms"}</td></tr>)}</tbody></table></div>
      <p>{t("数据块 · 逐样本 / 仅汇总 / 缺失或跨界","ブロック · 生データ / 集計のみ / 欠測・境界","Blocks · samples / summaries / missing or excluded")}　
        {view.sources.raw} / {view.sources.minute} / {view.sources.excluded+view.sources.missing}</p>
      {view.pair && <p>{t("两参考连续未应答时，最长一组中网关回复","両参照先の最長連続無応答時のゲートウェイ応答","Gateway replies in longest joint reference silence")}　
        <b>{view.pair.gatewayReplies}/{view.pair.rounds}</b> · {t("未知","不明","Unknown")} {view.pair.unknown} ·
        {t(" 首尾跨度 / 名义覆盖"," 最初から最後 / 名目時間"," Span / nominal")} {view.pair.span_s}s / {view.pair.nominal_s}s</p>}
      {!view.pairing && <p>{t("部分时段没有同轮依据。","一部の区間に同時刻の根拠がありません。","Some intervals lack same-slot evidence.")}</p>}
      <small>{t("回显结果无法证明应用丢包、断网时长或故障原因。","応答結果だけでアプリの損失、切断時間、原因は断定できません。","Echo results cannot establish application loss, outage duration or cause.")}</small>
      {!!view.detail.length && <details><summary>{t("回看异常","異常を確認","Review incidents")}{view.truncated?" · "+t("部分记录","一部のみ","Partial list"):""}</summary>
        <div className="q-row">{view.detail.map(e=>{
          const at=view.start+e.slot;
          return <button key={e.role+e.slot} onClick={()=>zoom(Math.max(start,at-30),Math.min(end,at+30))}>
            {labels[e.role]} · {stamp(at)} · {e.status==="high_rtt"?"≥150 ms":e.status==="timeout"?t("超时","タイムアウト","Timeout"):t("不可达","到達不可","Unreachable")}
          </button>;
        })}</div></details>}
      <small>{t("证据","証拠","Evidence")} · {view.reference.slice(0,16)}</small>
    </div>}
  </div>;
}
