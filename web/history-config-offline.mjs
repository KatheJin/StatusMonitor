// Run from web/ with an existing Chromium executable and a new output directory.
// Real components and parsers. Native messages and clipboard stay inside a fresh, offline page.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { writeFileSync } from "node:fs";
import { join } from "node:path";
import { build } from "vite";
import { chromium } from "playwright";

const [exe, output] = process.argv.slice(2);
const app = await build({
  configFile: false, logLevel: "error",
  plugins: [{
    name: "offline-client-config",
    resolveId(id) { if (id === "fixture") return process.cwd()+"/client-entry.tsx"; },
    load(id) {
      if (id.endsWith("/client-entry.tsx")) return [
        'import React from "react";import {createRoot} from "react-dom/client";',
        'import {HistoryGrants,ShareSelection} from "./src/HistorySharing";',
        'import {McpConfig} from "./src/McpConfig";import {desktopCopy} from "./src/desktopCopy";',
        'import {languages} from "./src/i18n";import "./src/desktop.css";import "./src/evidenceReview.css";',
        'import theme from "../desktop/theme.json";',
        'for(const [k,v] of Object.entries(theme))document.documentElement.style.setProperty("--"+k,v);',
        'const w=window.fixture, lang=w.lang,t=k=>desktopCopy[k][languages.indexOf(lang)];',
        'const root=createRoot(document.body);',
        'window.show=command=>{const client={command,args:["-I","-B","-m","desktop.mcp"]};',
        'root.render(<main style={{display:"block",maxWidth:960,margin:"auto",padding:16}}>',
        '<section className="panel q-panel"><ShareSelection id="example" start={w.start} end={w.start+60} lang={lang}/></section>',
        '<section className="panel"><HistoryGrants lang={lang} client={client}/></section>',
        '<details className="panel report"><summary>{t("mcpTitle")}</summary><McpConfig t={t} client={client}/></details>',
        '</main>)};window.show(w.command);'
      ].join("\n");
    }
  }],
  build: {write:false,cssCodeSplit:false,rollupOptions:{input:"fixture",output:{format:"iife",codeSplitting:false}}}
});
const browser=await chromium.launch({executablePath:exe,headless:true,
  args:["--disable-background-networking","--disable-sync","--no-first-run"]});
const command="C:\\通信テスト\\网络监测 Status Monitor\\runtime\\python.exe";
try {
  for (const lang of ["zh-CN","ja-JP","en-US"]) {
    const page=await browser.newPage({viewport:{width:1020,height:1050},timezoneId:"Asia/Tokyo",locale:lang,offline:true});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.name));
    page.setDefaultTimeout(4500);
    await page.route("**/*",r=>{errors.push("unexpected request");return r.abort()});
    await page.evaluate(({lang,command})=>{
      const start=Date.parse("2026-01-15T07:49:40Z")/1000;
      const w=window.fixture={lang,start,command,actions:[],copies:[],shared:[]};
      Object.defineProperty(navigator,"clipboard",{value:{writeText:async value=>{
        if(w.fail)throw Error("copy refused");
        w.copies.push(value);
      }}});
      const host=new EventTarget();
      Object.defineProperty(window.chrome,"webview",{value:Object.assign(host,{
        postMessage(msg) {
          const [,,id,action,body]=msg.split("|");
          const args=JSON.parse(body);
          w.actions.push(action);
          let result={};
          if(action==="historyPreview") {
            w.preview={alias:"s12345678",start,end:start+60,grain_s:args.grain,roles:args.roles,
              fields:["counts",...(args.latency?["latency"]:[]),...(args.grain===1?["events"]:[]),
                ...(args.grain===1&&args.roles.length===3?["pairs"]:[])],
              compare:args.compare,expires:Date.parse("2026-01-15T08:00:00Z")/1000};
            result={preview:w.preview,ticket:"fixture"};
          } else if(action==="historyCancel") { w.preview=null; result={cancelled:true}; }
          else if(action==="historyEnable"&&args.ticket==="fixture"&&w.preview) {
            w.shared=[w.preview];result={enabled:true};
          } else if(action==="historyRevoke") {w.shared=[];result={enabled:false};}
          else if(action==="historyStatus")result=w.unreadable?{error:"unavailable"}:{shared:w.shared};
          else throw Error("unexpected owner action");
          host.dispatchEvent(new MessageEvent("message",{data:{id,result}}));
        }
      })});
    },{lang,command});
    await page.addStyleTag({content:app.output.find(f=>f.type==="asset"&&f.fileName.endsWith(".css")).source});
    await page.addStyleTag({content:"body{overflow:auto}main{height:auto!important;overflow:visible!important}"});
    await page.addScriptTag({content:app.output.find(f=>f.type==="chunk").code});
    const q=s=>page.locator(s);
    const actions=()=>page.evaluate(()=>window.fixture.actions);
    const toggle=q(".history-access > summary");
    await toggle.click();
    await toggle.click();
    await toggle.click();
    const snippets=q(".history-config textarea"), buttons=q(".history-config button");
    assert.equal(await snippets.count(),2);
    for (const i of [0,1]) {
      await buttons.nth(i).click();
      assert.equal(await snippets.nth(i).inputValue(),await page.evaluate(i=>window.fixture.copies[i],i));
    }
    const [toml,json]=await page.evaluate(()=>window.fixture.copies);
    const copied={command,toml,json};
    execFileSync("python",["-I","-B","-X","utf8","-c",[
      "import sys,json,tomllib",
      "data=json.load(sys.stdin)",
      "spec=dict(command=data['command'], args=['-I','-B','-m','desktop.mcp','--history'])",
      "assert tomllib.loads(data['toml'])=={'mcp_servers':{'status-monitor-history':spec}}",
      "assert json.loads(data['json'])=={'mcpServers':{'status-monitor-history':spec}}",
    ].join("\n")],{input:JSON.stringify(copied)});
    writeFileSync(join(output,lang+".json"),JSON.stringify(copied,null,2));
    await page.evaluate(()=>window.fixture.fail=true);
    for(const i of [0,1]) {
      await buttons.nth(i).click();
      await q(".history-config small").nth(i).getByText(/Ctrl\+C/).waitFor();
      assert(await snippets.nth(i).evaluate(el=>document.activeElement===el&&
        el.selectionStart===0&&el.selectionEnd===el.value.length));
    }
    await page.evaluate(()=>window.show("C:\\bad\nname\\runtime\\python.exe"));
    await snippets.first().waitFor({state:"detached"});
    await page.evaluate(()=>window.show(window.fixture.command));
    await snippets.first().waitFor();
    assert.deepEqual(await actions(),[]);
    await q(".report summary").click();
    const report=await q(".report textarea").allTextContents();
    assert.equal(report.length,3);
    assert(report[0].includes("[mcp_servers.status-monitor]")&&report[2].includes("--check"));
    assert(!report.join("").includes("--history"));
    await q(".report summary").click();
    await q(".ev-share summary").click();
    assert.deepEqual(await q(".ev-share input:checked").evaluateAll(x=>x.map(i=>i.value)),["gateway"]);
    assert.equal(await q("select[name=grain]").inputValue(),"60");
    assert.equal(await q("select[name=minutes]").inputValue(),"5");
    await q("input[value=ref1]").check();
    await q("input[value=ref2]").check();
    await q("select[name=grain]").selectOption("1");
    await q("input[name=latency]").check();
    const preview=q(".ev-share button[type=submit]");
    await preview.click();
    const info=q(".ev-share .ev-grant");
    await info.waitFor();
    assert.match(await info.innerText(),/UTC.*07:49:40/);
    assert.match(await info.innerText(),/16:49:40/);
    assert.deepEqual(await actions(),["historyPreview"]);
    await q(".ev-share button[type=button]").click();
    await info.waitFor({state:"hidden"});
    await preview.click();
    await info.waitFor();
    await q(".ev-share").screenshot({path:join(output,lang+"-preview.png")});
    await preview.click();
    await info.waitFor({state:"hidden"});
    await q(".history-controls button").first().click();
    await q(".history-access .ev-grant").waitFor();
    await q(".history-help summary").click();
    for (const code of ["sharing_disabled · 2","history_unavailable · 5"]) {
      await q(".history-help").getByText(code).waitFor();
    }
    await q(".history-access").screenshot({path:join(output,lang+"-settings.png")});
    await page.setViewportSize({width:470,height:900});
    assert(await q(".history-access").evaluate(el=>el.scrollWidth<=el.clientWidth));
    await page.evaluate(()=>window.fixture.unreadable=true);
    await q(".history-controls button").first().click();
    await q(".history-access [role=alert]").waitFor();
    assert.equal(await q(".history-access .ev-grant").count(),0);
    await q(".history-controls button").last().click();
    await q(".history-access p[role=status]").waitFor();
    assert.deepEqual(await actions(),["historyPreview","historyCancel","historyPreview","historyEnable",
      "historyStatus","historyStatus","historyRevoke"]);
    assert.deepEqual(errors,[]);
    console.log(lang,"copy, parse, manual fallback, report isolation, preview, cancel, grant, failure, revoke passed");
    await page.close();
  }
} finally {await browser.close()}
