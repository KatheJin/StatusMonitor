import { useState } from "react";
import { request } from "./desktopData";
import { roleNames, textFor, type Selection } from "./evidenceText";

export type Saved = {id:string;start:number;end:number|null;scope:string;target:string};
type Lane = {valid:number;expected:number;median:number|null;p95:number|null;counts:{reply:number}};
type Snapshot = {start:number;end:number;roles:Record<string,Lane>;reference:string;
  sameSlotHigh:number|null;eventsShown:number;truncated:boolean};
type Segment = {median:number|null;p95:number|null;planned:number;valid:number;active:number;
  timeRatio:number;validRatio:number|null;quality:"ok"|"short"|"sparse"|"few_replies";
  start:number;replies:number;missing:number;unavailable:number;sources:string[]};
type Daily = {days:number;validDays:number;higher:number;selected:number;zone:string;role:string;
  typical:number|null;medianDelta:number|null;referenceDays:number;samples:number;
  rows:[string,Segment|null,Segment|null,number|null][];reference:string};
type Contrast = {selected:Snapshot;referenceWindow:Snapshot;matched:boolean;prior:boolean;
  medianDelta:number|null;descriptive:boolean;reference:string};
type Around = {before:Snapshot|null;during:Snapshot;after:Snapshot|null;clipped:boolean[]};
type Open = (id:string,start:number,end:number)=>void;

const ms=(n:number|null)=>n==null?"—":n+" ms";
const ratio=(n:number,total:number)=>total?n+"/"+total:"—";
const labelPercent=(n:number|null)=>n==null?"—":Math.round(n*10000)/100+"%";
const percent=(n:number,d:number)=>d>0 ? Math.round(n*10000/d)/100 : null;
// Only these two classifications passed both unrounded coverage checks on the server.
function unanswered(part:Segment){
  if(part.quality!=="ok" && part.quality!=="few_replies") return null;
  return percent(part.valid-part.replies,part.valid);
}
const pad=(h:number)=>String(h).padStart(2,"0")+":00";

function keys(ids:string[]){
  const bytes=ids.flatMap(id=>(id.match(/../g)??[]).map(x=>parseInt(x,16)));
  return btoa(String.fromCharCode(...bytes)).replaceAll("+","-").replaceAll("/","_");
}

function endpoint(props:Selection, options:Record<string,string|number>){
  const args=new URLSearchParams({key:props.id,start:String(props.start),end:String(props.end)});
  for(const [key,value] of Object.entries(options)) args.set(key,String(value));
  return "history-compare?"+args;
}

export function HistoryComparison(props:Selection & {sessions:Saved[];open:Open}){
  const {lang,sessions,open,start,end}=props;
  const t=textFor(lang),names=roleNames(lang);
  const [mode,setMode]=useState("days"),[days,setDays]=useState(7);
  const [role,setRole]=useState("ref1"),[zone,setZone]=useState("local");
  const [hour,setHour]=useState(19),[control,setControl]=useState(18);
  const [chart,setChart]=useState("median");
  const [ids,choose]=useState<string[]>([]);
  const [reasons,explain]=useState<Record<string,string>>({});
  const [descriptive,allow]=useState(false);
  const [result,set]=useState<Daily|Contrast>();
  const [busy,wait]=useState(false),[error,fail]=useState(false);
  const stamp=(v:number)=>new Date(v*1000).toLocaleString(lang,{
    hour12:false,timeZone:mode==="days" && zone==="UTC"?"UTC":undefined
  })+(mode==="days" && zone==="UTC"?" UTC":"");
  const midnight=new Date(start*1000);
  if(zone==="UTC") midnight.setUTCHours(0,0,0,0);
  else midnight.setHours(0,0,0,0);
  const boundary=midnight.getTime()/1000;
  if(zone==="UTC") midnight.setUTCDate(midnight.getUTCDate()-days);
  else midnight.setDate(midnight.getDate()-days);
  const options=sessions.filter(s=>s.scope==="quality" && s.end!=null &&
    (mode==="compare"?s.id!==props.id:s.start<boundary && s.end>midnight.getTime()/1000));
  const labels:Record<string,string>={
    path:t("路径或设置不同","経路・設定が異なる","Different path or settings"),
    outside:t("不在目标时段","対象時間外","Outside chosen hours"),
    overlap:t("时段重叠","時間が重複","Overlapping time"),
    short:t("监测不足 30 分钟","監視が30分未満","Under 30 minutes"),
    sparse:t("有效率不足 80%","有効率80%未満","Under 80% valid"),
    few_replies:t("应答不足","応答不足","Too few replies")
  };
  async function match(){
    wait(true);fail(false);set(undefined);explain({});choose([]);
    try{
      const candidates=options.slice().sort((a,b)=>b.start-a.start).slice(0,32);
      const url=endpoint(props,{mode:"match",days,hour,control,zone,keys:keys(candidates.map(s=>s.id))});
      const data=await request<{reasons:string[]}>(url);
      if(data.reasons.length!==candidates.length) throw Error("selection changed");
      const map=Object.fromEntries(candidates.map((s,i)=>[s.id,data.reasons[i]]));
      explain(map);
      choose(options.filter(s=>map[s.id]==="match").map(s=>s.id));
    }catch{fail(true)}finally{wait(false)}
  }
  const title=(s:Saved)=>stamp(s.start)+" · "+s.target;
  const hours=Array.from({length:24},(_,i)=><option value={i} key={i}>{pad(i)}</option>);
  async function calculate(){
    wait(true);fail(false);set(undefined);
    try{
      const url=endpoint(props,{mode,days,hour,control,role,zone,descriptive:String(descriptive),keys:keys(ids)});
      set(await request<Daily|Contrast>(url));
    }catch{fail(true)}finally{wait(false)}
  }
  const openSegment=(part:Segment,alias:string)=>{
    const id=ids[Number(alias.slice(1))-1],s=sessions.find(s=>s.id===id);
    if(s?.end) open(id,Math.max(s.start,part.start),Math.min(s.end,part.start+3600));
  };
  const chartValue=(part:Segment|null)=>{
    if(!part) return null;
    if(chart==="coverage") return percent(part.valid,part.planned);
    if(chart==="time") return percent(part.active,3600);
    if(chart==="unanswered") return unanswered(part);
    if(part.quality!=="ok") return null;
    return chart==="p95" ? part.p95 : part.median;
  };
  const noRecord=t("无记录","記録なし","No record");
  const noValid=t("无有效观测","有効な観測なし","No valid observations");
  const limited=t("覆盖不足","観測不足","Insufficient coverage");
  const partial=t("仅覆盖部分时段","時間帯の一部のみ","Partial coverage");
  const reason=(p:Segment|null)=>!p ? noRecord : !p.valid ? noValid :
    p.quality==="few_replies" ? labels.few_replies : limited;
  const series=result && "rows" in result
    ? result.rows.map(([day,a,b])=>({day,parts:[a,b],values:[chartValue(a),chartValue(b)]})) : [];
  const percentChart=["coverage","time","unanswered"].includes(chart);
  const peak=percentChart ? 100 : Math.max(1,...series.flatMap(row=>row.values.map(v=>v??0)));
  const label=(value:number|null)=>value==null?"—":value+(percentChart?"%":" ms");
  const note=(p:Segment|null,v:number|null)=>v==null?reason(p):p && p.active<3600?partial:"";
  const duration=(seconds:number)=>seconds%60===0
    ? seconds/60+t(" 分钟","分"," min") : Math.round(seconds*1000)/1000+t(" 秒","秒"," s");
  const segment=(part:Segment|null)=>part?<td>
    <b>{ms(part.median)}</b> · {ms(part.p95)}
    <small>{t("监测","監視","Monitored")} {duration(part.active)} ({labelPercent(part.timeRatio)}) · {t("缺口","空白","Gap")} {duration(3600-part.active)}</small>
    {part.active<3600 && <small className="ev-partial">{partial}</small>}
    <small>{t("有效","有効","Valid")} {ratio(part.valid,part.planned)} ({labelPercent(part.validRatio)})</small>
    <small className="ev-rate">{t("未答","無応答","No reply")} {part.valid
      ? <>{ratio(part.valid-part.replies,part.valid)} · <b>{unanswered(part)==null?limited:unanswered(part)+"%"}</b></>
      : noValid}</small>
    {part.quality!=="ok"&&<small className="ev-limit">{part.quality==="few_replies"?"RTT · ":""}{labels[part.quality]}</small>}
    {(part.missing>0 || part.unavailable>0) && <small>{t("漏采 / 不可测","欠測 / 測定不可","Missing / unavailable")} {part.missing} / {part.unavailable}</small>}
    {part.sources.map((alias,i)=><button className="ev-link" key={alias} onClick={()=>openSegment(part,alias)}>
      {t("回看","表示","Review")}{part.sources.length>1?" "+(i+1):""}</button>)}
  </td>:<td>{noRecord}</td>;
  return <details className="ev-compare">
    <summary>{t("与平常相比","普段との比較","Compare with previous days")}</summary>
    <p>{stamp(start)} – {stamp(end)} · {t("选区时间","選択期間","Selected interval")}</p>
    <fieldset disabled={busy} onChange={()=>{set(undefined);fail(false)}}>
      <div className="q-row" onChange={()=>{explain({});choose([])}}>
        <select aria-label={t("比较方式","比較方法","Comparison")} value={mode} onChange={e=>{setMode(e.target.value);choose([])}}>
          <option value="days">{t("每日时段","日別の時間帯","Daily hours")}</option>
          <option value="compare">{t("另一个会话","別のセッション","Another session")}</option>
        </select>
        <select aria-label={t("目标","対象","Target")} value={role} onChange={e=>setRole(e.target.value)}>
          {Object.entries(names).map(([k,v])=><option value={k} key={k}>{v}</option>)}
        </select>
        {mode==="days" && <>
          <select aria-label={t("天数","日数","Days")} value={days} onChange={e=>{setDays(+e.target.value);choose([])}}>
            {[7,30].map(n=><option key={n} value={n}>{n} {t("天","日","days")}</option>)}
          </select>
          <label>{t("观察","対象","Target hour")} <select value={hour} onChange={e=>setHour(+e.target.value)}>{hours}</select></label>
          <label>{t("对照","比較","Control hour")} <select value={control} onChange={e=>setControl(+e.target.value)}>{hours}</select></label>
          <select aria-label={t("时区","時間帯","Time zone")} value={zone} onChange={e=>setZone(e.target.value)}>
            <option value="local">{t("本机时区","端末の時間帯","Local time")}</option><option>UTC</option>
          </select>
        </>}
      </div>
      {mode==="days"?<>
        <p>{t("选择参照会话。只比较选区开始日前的完整日期，每个时段为一小时。","参照セッションを選択します。選択開始日より前の各日を1時間ずつ比較します。","Select reference sessions. Compare one-hour intervals on complete dates before the selection starts.")}</p>
        <div className="ev-actions">
          <button type="button" className="ev-match" disabled={!options.length||hour===control} onClick={match}>
            {t("选中可比会话","比較可能な記録を選択","Select matching sessions")}</button>
          <button type="button" disabled={!ids.length} onClick={()=>{choose([]);set(undefined);explain({})}}>
            {t("清空选择","選択解除","Clear selection")}</button>
        </div>
        <small>{t("检查最近 32 个候选，优先选择较新的非重叠会话。仅用于本页，不改变 MCP 授权。","最新32件から重複しない新しい記録を優先します。MCP の許可は変わりません。","Checks the latest 32 candidates, preferring newer non-overlapping sessions. MCP access stays unchanged.")}</small>
        {Object.keys(reasons).length>0&&<small role="status">{["path","outside","overlap"].map(k=>{
          const n=Object.values(reasons).filter(v=>v===k).length;
          return n ? labels[k]+" × "+n : "";
        }).filter(Boolean).join(" · ")}</small>}
        <details className="ev-picker"><summary>{t("选择参照会话","参照セッションを選択","Select reference sessions")} · {ids.length}/32</summary>
          {options.map(s=><label key={s.id}><input type="checkbox" checked={ids.includes(s.id)}
            disabled={(ids.length>=32&&!ids.includes(s.id))||!!labels[reasons[s.id]]}
            onChange={e=>choose(e.target.checked?[...ids,s.id]:ids.filter(x=>x!==s.id))}/>{title(s)} {labels[reasons[s.id]]}</label>)}
        </details>
      </>:<>
        <select aria-label={t("参照会话","参照セッション","Reference session")} value={ids[0]??""} onChange={e=>choose(e.target.value?[e.target.value]:[])}>
          <option value="">{t("选择参照会话","参照セッションを選択","Select a reference session")}</option>
          {options.map(s=><option key={s.id} value={s.id}>{title(s)}</option>)}
        </select>
        <label><input type="checkbox" checked={descriptive} onChange={e=>allow(e.target.checked)}/>
          {t("仅并排显示，允许不同路径或较晚的会话","並べて表示のみ。異なる経路や後の記録も可","Side by side only, including other paths or later sessions")}</label>
      </>}
      {!options.length && <p>{t("没有可选的已结束会话。","選べる終了済みセッションがありません。","No eligible closed sessions.")}</p>}
      <button className="ev-go" disabled={!ids.length||(mode==="days"&&hour===control)} onClick={calculate}>
        {busy?t("计算中…","計算中…","Calculating…"):t("计算对照","比較する","Calculate comparison")}</button>
    </fieldset>
    {error&&<p role="alert">{t("本次未取得结果。请确认档案可读、设置可比且时段不重叠，或稍后重试。","今回は結果を取得できません。記録へのアクセス・設定・時間帯の重複を確認するか、後で再試行してください。","No result returned. Check archive access, settings and overlapping hours, or try again later.")}</p>}
    {result && "rows" in result && <>
      <p>{names[role]} · {result.rows[0][0]} – {result.rows.at(-1)?.[0]} · {zone==="UTC"?"UTC":t("本机时区","端末の時間帯","Local time")}</p>
      <strong>{t("延迟对照 · 仅依据已覆盖样本","遅延比較 · 観測できた範囲のみ","Latency comparison · observed samples only")}</strong>
      <div className="ev-metrics">
        <div>{t("可比天数","比較可能な日","Comparable days")}<b>{result.validDays}/{days}</b></div>
        <div>{t("不可比天数","比較できない日","Unpaired days")}<b>{days-result.validDays}</b></div>
        <div>{t("升高 ≥20 ms","上昇 ≥20 ms","Higher by ≥20 ms")}<b>{ratio(result.higher,result.validDays)}</b></div>
        <div>{t("日差中位数","日別差の中央値","Median daily change")}<b>{ms(result.medianDelta)}</b></div>
      </div>
      <p>{t("观察时段的日常中位数","対象時間の通常の中央値","Typical target-hour median")} <b>{ms(result.typical)}</b>
        {" · "}{result.referenceDays} {t("天","日","days")} · {result.samples} {t("个应答","応答","replies")}</p>
      <label>{t("每日趋势","日別推移","Daily trend")} <select className="ev-chart-metric" value={chart} onChange={e=>setChart(e.target.value)}>
        <option value="median">{t("中位数","中央値","Median")}</option>
        <option value="p95">P95</option>
        <option value="coverage">{t("计划采样有效率","予定に対する有効率","Valid / planned")}</option>
        <option value="time">{t("监测时长占比","監視時間の割合","Monitored time / hour")}</option>
        <option value="unanswered">{t("未应答率","無応答率","No reply rate")}</option>
      </select></label>
      <div className="ev-chart" data-labels={days===7 && chart==="unanswered"}>
        <div><span>{names[role]}</span>
          <span><i/>{pad(hour)}</span><span><i/>{pad(control)}</span><span>{label(peak)}</span>
        </div>
        <div>{series.map(({day,parts,values})=>{
          const notes=values.map((v,i)=>note(parts[i],v));
          const title=day+" · "+values.map(label).join(" / ")+
            notes.map((n,i)=>n?" · "+pad(i?control:hour)+" "+n:"").join("");
          return <div key={day} title={title} role="img" aria-label={title}>
            {days===7 && chart==="unanswered" && values[0]!=null &&
              <b className="ev-target-value">{label(values[0])}</b>}
            {values.map((v,i)=>v==null
              ? <span key={i}>{!parts[i]?"—":!parts[i].valid?"×":"?"}</span>
              : <i key={i} style={{height:v/peak*100+"%"}}/>)}
          </div>;
        })}</div>
        <div>{result.rows.map(([day],i)=><span key={day}>{days===7?day.slice(5):i%5===0?day.slice(8):""}</span>)}</div>
      </div>
      <small>— {noRecord} · × {noValid} · ? {t("依据不足","根拠不足","Insufficient evidence")}</small>
      <small>{t("未应答率 =（超时 + 不可达）/ 有效观测。未应答和延迟趋势都要求监测至少 30 分钟、计划有效率至少 80%。延迟另需至少 3 次应答且不少于有效数的一半，日常水平至少需 3 天。","無応答率 =（タイムアウト + 到達不能）/ 有効観測数。両推移とも監視30分以上、有効率80%以上が必要です。遅延には応答3件以上かつ有効数の半分以上、通常値には3日以上が必要です。","No reply = (timeouts + unreachable) / valid observations. Both trends need ≥30 min monitored and ≥80% valid slots. Latency also needs ≥3 replies covering at least half the valid observations. Typical latency needs ≥3 days.")}</small>
      <small>{t("升高仅指已观测样本，不能证明整小时、周期或原因。ICMP 未应答不能确定应用丢包或中断时长。","上昇は観測範囲のみで、時間帯全体・周期性・原因を示しません。ICMP 無応答からアプリの損失や停止時間は判断できません。","Rises concern observed samples only. They cannot establish a whole-hour pattern, periodicity or cause. ICMP silence cannot determine application loss or outage duration.")}</small>
      <small>{t("表中显示实测片段的中位数和 P95。依据不足时仅供回看，不计入时段结论。","表は観測部分の中央値と P95 です。根拠不足の区間は確認用のみです。","The table shows median and P95 for observed segments. Insufficient segments are available for review only.")}</small>
      <div className="ev-scroll"><table><thead><tr>
        <th>{t("日期","日付","Date")}</th><th>{pad(hour)} – {pad((hour+1)%24)}</th>
        <th>{pad(control)} – {pad((control+1)%24)}</th><th>Δ</th>
      </tr></thead><tbody>{result.rows.map(([day,a,b,d])=><tr key={day}>
        <td>{day}</td>{segment(a)}{segment(b)}<td>{ms(d)}</td>
      </tr>)}</tbody></table></div>
    </>}
    {result && "selected" in result && !("rows" in result) && <>
      <p>{names[role]} · {result.descriptive?t("仅描述，不作为历史基准","記述のみ、基準外","Descriptive only"):
        t("中位数差","中央値の差","Median change")+" "+ms(result.medianDelta)}</p>
      {!result.matched&&<p>{t("路径或采样设置不同","経路または設定が異なります","Different path or settings")}</p>}
      {!result.prior&&<p>{t("参照会话并非完全早于选区","参照先は過去のみではありません","Reference does not entirely precede selection")}</p>}
      {[result.selected,result.referenceWindow].map((s,i)=>{
        const r=s.roles[role];
        return <div className="ev-grant" key={i}>
          {i?t("参照","参照","Reference"):t("选区","選択範囲","Selection")} · {stamp(s.start)} – {stamp(s.end)}
          <p>{t("有效 / 计划","有効 / 予定","Valid / planned")} {ratio(r.valid,r.expected)} ·
            {t(" 未应答 / 有效"," 無応答 / 有効"," No reply / valid")} {ratio(r.valid-r.counts.reply,r.valid)} ·
            {t(" 中位数"," 中央値"," Median")} {ms(r.median)} · P95 {ms(r.p95)}</p>
          {i===1&&<button onClick={()=>open(ids[0],s.start,s.end)}>{t("回看","表示","Review")}</button>}
        </div>
      })}
    </>}
    {result && <small>{t("证据","証拠","Evidence")} · {result.reference.slice(0,16)}</small>}
  </details>
}

export function IncidentContext(props:Selection & {slot:number;duration:number}){
  const t=textFor(props.lang), names=roleNames(props.lang);
  const [margin,change]=useState(60),[data,set]=useState<Around>(),[failed,fail]=useState(false);
  const [busy,wait]=useState(false);
  async function load(){
    wait(true);fail(false);set(undefined);
    try{
      set(await request<Around>(endpoint(props,{mode:"context",offset:props.slot,duration:props.duration,margin})));
    }catch{fail(true)}finally{wait(false)}
  }
  return <div>
    <label>{t("前后各","前後","Either side")} <select disabled={busy} value={margin} onChange={e=>{change(+e.target.value);set(undefined)}}>
      {[15,30,60,120,300].map(v=><option key={v} value={v}>{v} s</option>)}</select></label>
    <button onClick={load} disabled={busy}>{t("核对事件前后","前後を確認","Compare before and after")}</button>
    {failed&&<p role="alert">{t("证据不可用","記録を利用できません","Evidence unavailable")}</p>}
    {data && <>
      {data.clipped.some(Boolean)&&<p>{t("已按选区边界截短。","選択範囲内に制限しました。","Clipped to the selected window.")}</p>}
      {[data.before,data.during,data.after].map((x,i)=><div key={i} className="ev-grant">
        <b>{[t("之前","前","Before"),t("期间","該当区間","During"),t("之后","後","After")][i]}</b> ·
        {x?<>{new Date(x.start*1000).toLocaleTimeString(props.lang)} – {new Date(x.end*1000).toLocaleTimeString(props.lang)}
          <p>{t("未应答 / 有效","無応答 / 有効","No reply / valid")} · {Object.entries(x.roles).map(([k,v])=>names[k]+" "+ratio(v.valid-v.counts.reply,v.valid)).join(" · ")}</p>
          <small>{t("三路同轮 ≥150 ms","3経路同時 ≥150 ms","All three ≥150 ms in same slot")} {x.sameSlotHigh??"—"} ·
            {t(" 异常记录"," 異常記録"," Incident records")} {x.eventsShown}{x.truncated?"+":""}</small></>:t("无记录","記録なし","No record")}
      </div>)}
    </>}
  </div>
}
