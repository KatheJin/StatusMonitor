// From web/, with an existing local browser and an empty disposable output directory.
// No server, production app, installed profile or network resource is required.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { build } from "vite";
import { chromium } from "playwright";

const [exe, output] = process.argv.slice(2);
const trends=process.argv.includes("--trends");
const fixture = JSON.parse(execFileSync("python", ["-B", "-S", "-m", trends?"demo.offline.trend_fixture":"demo.offline.review_fixture"], {cwd:".."}));
const app = await build({
  configFile:false, logLevel:"error",
  plugins:[{
    name:"offline-history",
    resolveId(id){if(id==="test-entry")return process.cwd()+"/offline-entry.tsx"},
    load(id){if(id.endsWith("/offline-entry.tsx"))return [
      'import React from "react"; import {createRoot} from "react-dom/client";',
      'import {EvidenceReview} from "./src/EvidenceReview";',
      'import {HistoryGrants,ShareSelection} from "./src/HistorySharing";',
      'import "./src/desktop.css";import "./src/review.css";import theme from "../desktop/theme.json";',
      'for(const [k,v] of Object.entries(theme))document.documentElement.style.setProperty("--"+k,v);',
      'const host=window.test;const lang=host.lang;const sessions=host.data.sessions;const last=sessions.at(-1);',
      'createRoot(document.body).render(<section style={{maxWidth:960,margin:"auto"}} className="panel q-panel period">',
      '<ShareSelection lang={lang} id={last.id} start={last.start} end={last.end}/>',
      '<EvidenceReview lang={lang} id={last.id} sessions={sessions} start={last.start} end={last.end}',
      ' zoom={(a,b)=>host.zoom=[a,b]} open={(...args)=>host.open=args}/><HistoryGrants lang={lang}/></section>);'
    ].join("\n")}
  }],
  build:{write:false,cssCodeSplit:false,rollupOptions:{input:"test-entry",output:{format:"iife",codeSplitting:false}}}
});
const files=app.output;
const browser=await chromium.launch({executablePath:exe,headless:true,args:["--disable-background-networking","--disable-sync","--no-first-run"]});
try{
  for(const lang of ["zh-CN","ja-JP","en-US"]){
    const page=await browser.newPage({viewport:{width:1080,height:1050},timezoneId:"UTC",locale:lang,offline:true});
    const failures=[];
    page.on("pageerror",e=>failures.push(e.name));
    page.setDefaultTimeout(5000);
    await page.route("**/*",route=>{failures.push("unexpected request");return route.abort()});
    await page.evaluate(({lang,data})=>{
      const log=[];
      window.test={lang,data,log};
      window.fetch=async url=>{
        const [resource,query]=url.split("?");
        const p=new URLSearchParams(query);
        if(resource==="/api/dashboard/v1/network-evidence")return Response.json(data.review);
        if(resource!=="/api/dashboard/v1/network-history-compare")throw Error("unexpected endpoint");
        const mode=p.get("mode");
        log.push(mode);
        if(mode==="match"){
          const days=Number(p.get("days"));
          const bytes=atob(p.get("keys").replaceAll("-","+").replaceAll("_","/"));
          if(bytes.length!==days*16 || p.get("zone")!=="UTC")throw Error("bad candidate list");
          return Response.json(data.matches[days]);
        }
        if(window.test.busy) return new Response(null,{status:409});
        if(mode==="days"){
          const days=Number(p.get("days"));
          const bytes=atob(p.get("keys").replaceAll("-","+").replaceAll("_","/"));
          if(bytes.length!==days*16||p.get("zone")!=="UTC")throw Error("bad selection");
          return Response.json(days===7?data.week:data.month);
        }
        return Response.json(data[mode]);
      };
      const messages=new EventTarget();
      Object.defineProperty(window.chrome,"webview",{value:Object.assign(messages,{
        postMessage(msg){
          const [,,id,action]=msg.split("|"); log.push(action);
          const result=action==="historyPreview"?{preview:data.preview,ticket:"synthetic"}:
            {enabled:action==="historyEnable",alias:data.preview.alias,shared:[]};
          messages.dispatchEvent(new MessageEvent("message",{data:{id,result}}));
        }
      })});
    },{lang,data:fixture});
    await page.addStyleTag({content:files.find(f=>f.type==="asset"&&f.fileName.endsWith(".css")).source});
    await page.addStyleTag({content:"body{overflow:auto;padding:24px}"});
    await page.addScriptTag({content:files.find(f=>f.type==="chunk").code});
    const q=s=>page.locator(s);
    await q(".ev-review > button").click();
    await q(".ev-review table").first().waitFor();
    await q(".ev-compare>summary").click();
    const selectors=q(".ev-compare .q-row select");
    await selectors.last().selectOption("UTC");
    for(const days of [7,30]){
      if(days===30) await selectors.nth(2).selectOption("30");
      assert.equal(await q(".ev-picker input:checked").count(),0);
      await q(".ev-match").click();
      await q(".ev-picker input:checked").first().waitFor({state:"attached"});
      assert.equal(await q(".ev-picker input:checked").count(),days);
      assert.equal(await page.evaluate(()=>window.test.log.some(t=>t.startsWith("history"))),false);
      await q(".ev-go").click();
      await q(".ev-metrics").waitFor();
      assert.equal(await q(".ev-compare tbody tr").count(),days);
      await page.mouse.move(10,10);
      if(trends){
        await q(".ev-chart-metric").selectOption("unanswered");
        const titles=await q(".ev-chart > div:nth-child(2) > div").evaluateAll(cols=>cols.map(c=>c.title));
        console.log(lang,days,JSON.stringify(titles.slice(-7)));
        const cells=q(".ev-compare tbody tr td:nth-child(2)");
        for(const [i,v] of ["0%","50%","50.06%","90%","100%"].entries()){
          assert.equal(await cells.nth(days-7+i).locator(".ev-rate b").innerText(),v);
        }
        const cols=q(".ev-chart > div:nth-child(2) > div");
        assert.ok((await cols.nth(days-7).locator("i").first().boundingBox()).height>0);
        const colors=icons=>icons.map(i=>getComputedStyle(i).backgroundColor);
        const legend=await q(".ev-chart > div:first-child i").evaluateAll(colors);
        assert.notEqual(legend[0],legend[1]);
        assert.deepEqual(await cols.nth(days-3).locator("i").evaluateAll(colors),legend);
        assert.equal(await cols.nth(days-2).innerText(),"×");
        assert.equal(await cols.last().innerText(),"?");
        assert.match(await cells.last().innerText(),/30\/30/);
        assert.match(await cells.nth(days-2).innerText(),/900 \/ 900/);
        if(days===30){
          assert.equal(await cols.nth(21).innerText(),"—");
          assert.equal(await cells.nth(22).locator(".ev-partial").count(),1);
        }
        await q(".ev-compare .ev-scroll").evaluate(el=>{
          const rows=el.querySelectorAll("tbody tr");
          const index=rows.length===7?4:22;
          el.scrollTop=rows[index].getBoundingClientRect().top-rows[0].getBoundingClientRect().top;
        });
        await q(".ev-compare").screenshot({path:join(output,lang+"-"+days+".png")});
        assert.deepEqual(titles.slice(-7).map(x=>x.split(" · ")[1].split(" / ")[0]),
          ["0%","50%","50.06%","90%","100%","—","—"]);
        await q(".ev-chart-metric").selectOption("median");
        assert.match(await cols.nth(days-6).getAttribute("title"),/10 ms \/ 10 ms/);
        for(const i of [5,4,3,2,1])assert.match(await cols.nth(days-i).getAttribute("title"),/— \/ 10 ms/);
        await cells.last().locator(".ev-link").click();
        const short=fixture.sessions[29];
        assert.deepEqual(await page.evaluate(()=>window.test.open),[short.id,short.start+3600,short.end]);
        await page.evaluate(()=>{window.test.busy=true});
        await q(".ev-go").click();
        await q(".ev-compare [role=alert]").waitFor();
        assert.equal(await q(".ev-compare .ev-metrics,.ev-chart,.ev-compare tbody").count(),0);
        await page.evaluate(()=>{window.test.busy=false});
        continue;
      }
      if(days===30)await page.screenshot({path:join(output,lang+"-month.png"),fullPage:true});
      if(days===7){
        assert.match(await q(".ev-metrics").innerText(),/6\/7/);
        await page.screenshot({path:join(output,lang+".png"),fullPage:true});
        const metric=q(".ev-chart-metric");
        await metric.selectOption("coverage");
        const fourth=q(".ev-chart > div:nth-child(2) > div").nth(3);
        assert.match(await fourth.getAttribute("title"),/100% \/ 0%/);
        await metric.selectOption("time");
        assert.match(await fourth.getAttribute("title"),/1\.67% \/ 1\.67%/);
        assert.equal(await q(".ev-compare tbody tr").nth(3).locator(".ev-limit").count(),2);
        if(lang==="zh-CN"){
          await q(".ev-compare tbody tr").nth(3).evaluate(row=>row.scrollIntoView({block:"center"}));
          await page.screenshot({path:join(output,"time-coverage.png"),fullPage:true});
        }
        await metric.selectOption("unanswered");
        assert.match(await fourth.getAttribute("title"),/— \/ —/);
        const first=q(".ev-chart > div:nth-child(2) > div").first();
        assert.match(await first.getAttribute("title"),/0% \/ 0%/);
        await metric.selectOption("p95");
        assert.match(await fourth.getAttribute("title"),/— \/ —/);
        assert.match(await first.getAttribute("title"),/ms \/ .*ms/);
        await metric.selectOption("median");
        await q(".ev-link").first().click();
        const firstDay=fixture.sessions[23];
        assert.deepEqual(await page.evaluate(()=>window.test.open),[firstDay.id,firstDay.start+2700,firstDay.end]);
      }
    }
    if(trends){
      assert.deepEqual(failures,[]);
      assert.deepEqual(await page.evaluate(()=>window.test.log),["match","days","days","match","days","days"]);
      console.log(lang,"trends passed");
      await page.close();
      continue;
    }
    await selectors.first().selectOption("compare");
    await q(".ev-compare fieldset > select").selectOption(fixture.sessions[0].id);
    await q(".ev-go").click();
    await q(".ev-compare .ev-grant").first().waitFor();
    await q(".ev-compare>summary").click();
    await q(".ev-review>div>details>summary").click();
    await q(".ev-review .q-row button[aria-pressed]").first().click();
    await q(".ev-grant select + button, .ev-grant label + button").first().click();
    await q(".ev-grant .ev-grant").first().waitFor();
    if(lang==="zh-CN")await page.screenshot({path:join(output,"context.png"),fullPage:true});
    await q(".ev-custom > summary").click();
    await q(".ev-share button[type=submit]").click();
    await q(".ev-share .ev-grant").waitFor();
    if(lang==="zh-CN")await page.screenshot({path:join(output,"preview.png"),fullPage:true});
    await q(".ev-share button[type=submit]").click();
    await q("details.ev-review>summary").click();
    await q("details.ev-review button").last().click();
    const log=await page.evaluate(()=>window.test.log);
    assert.deepEqual(log,["match","days","match","days","compare","context","historyPreview","historyEnable","historyRevoke"]);
    assert.deepEqual(failures,[]);
    console.log(lang,"passed",log.join(","));
    await page.close();
  }
}finally{await browser.close()}
