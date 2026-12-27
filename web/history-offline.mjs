// From web/, with an existing local browser and an empty disposable output directory.
// No server, production app, installed profile or network resource is required.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { build } from "vite";
import { chromium } from "playwright";

const [exe, output] = process.argv.slice(2);
const fixture = JSON.parse(execFileSync("python", ["-B", "-S", "-m", "demo.offline.review_fixture"], {cwd:".."}));
const app = await build({
  configFile:false, logLevel:"error",
  plugins:[{
    name:"offline-history",
    resolveId(id){if(id==="test-entry")return process.cwd()+"/offline-entry.tsx"},
    load(id){if(id.endsWith("/offline-entry.tsx"))return [
      'import React from "react"; import {createRoot} from "react-dom/client";',
      'import {EvidenceReview} from "./src/EvidenceReview";',
      'import {HistoryGrants} from "./src/HistorySharing";',
      'import "./src/desktop.css";import "./src/review.css";import theme from "../desktop/theme.json";',
      'for(const [k,v] of Object.entries(theme))document.documentElement.style.setProperty("--"+k,v);',
      'const host=window.test;const lang=host.lang;const sessions=host.data.sessions;const last=sessions.at(-1);',
      'createRoot(document.body).render(<section style={{maxWidth:960,margin:"auto"}} className="panel q-panel period">',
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
    const page=await browser.newPage({viewport:{width:1080,height:1050},timezoneId:"UTC",locale:lang});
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
          const result=action==="historyPreview"?{preview:data.preview,ticket:"synthetic"}:{shared:[]};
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
        assert.equal(await page.evaluate(()=>window.test.open[0]),fixture.sessions[23].id);
      }
    }
    await selectors.first().selectOption("compare");
    await q(".ev-compare fieldset > select").selectOption(fixture.sessions[0].id);
    await q(".ev-go").click();
    await q(".ev-compare .ev-grant").first().waitFor();
    await q(".ev-compare>summary").click();
    await q(".ev-review>div>details>summary").click();
    await q(".ev-review button[aria-pressed]").first().click();
    await q(".ev-grant select + button, .ev-grant label + button").first().click();
    await q(".ev-grant .ev-grant").first().waitFor();
    if(lang==="zh-CN")await page.screenshot({path:join(output,"context.png"),fullPage:true});
    await q(".ev-share summary").click();
    await q(".ev-share button").click();
    await q(".ev-share .ev-grant").waitFor();
    if(lang==="zh-CN")await page.screenshot({path:join(output,"preview.png"),fullPage:true});
    await q(".ev-share button").click();
    await q("details.ev-review>summary").click();
    await q("details.ev-review button").last().click();
    const log=await page.evaluate(()=>window.test.log);
    assert.deepEqual(log,["match","days","match","days","compare","context","historyPreview","historyEnable","historyRevoke"]);
    assert.deepEqual(failures,[]);
    console.log(lang,"passed",log.join(","));
    await page.close();
  }
}finally{await browser.close()}
