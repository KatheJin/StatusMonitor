// Real controls, isolated bridge, no server or client paths. Run from web/.
import assert from "node:assert/strict";
import { join } from "node:path";
import { build } from "vite";
import { chromium } from "playwright";

const [exe, output] = process.argv.slice(2);
assert(exe);
const app = await build({
  configFile: false, logLevel: "error",
  plugins: [{
    name: "control-approval",
    resolveId(id) { if (id === "fixture") return process.cwd()+"/control-entry.tsx"; },
    load(id) {
      if (id.endsWith("/control-entry.tsx")) return [
        'import React from "react";import {createRoot} from "react-dom/client";',
        'import {ControlPanel,useControl} from "./src/ControlPanel";import {QualityHome} from "./src/Quality";',
        'import {desktopCopy} from "./src/desktopCopy"; import {languages} from "./src/i18n";',
        'import "./src/desktop.css";import "./src/review.css";import theme from "../desktop/theme.json";',
        'for(const [k,v] of Object.entries(theme)) document.documentElement.style.setProperty("--"+k,v);',
        'const w=window.fixture, lang=w.lang, t=k=>desktopCopy[k][languages.indexOf(lang)];',
        'const root=createRoot(document.body); function Screen({settings}) {',
        'const model=useControl(lang,settings?"settings":"overview");',
        'const panel=<ControlPanel lang={lang} model={model} settings={settings} client={w.client} t={t}/>;',
        'return <div className="shell" style={{display:"block"}}><main style={{maxWidth:950,margin:"auto"}}>',
        '{settings?panel:<QualityHome lang={lang} control={panel} external={model.view.external || model.unreadable} history={()=>{}}/>}',
        '</main></div>}',
        'w.show=settings=>root.render(<Screen settings={settings}/>);w.show(true);'
      ].join("\n");
    }
  }],
  build: {write:false,cssCodeSplit:false,rollupOptions:{input:"fixture",output:{format:"iife",codeSplitting:false}}}
});
const browser=await chromium.launch({executablePath:exe,headless:true,
  args:["--disable-background-networking","--disable-sync","--no-first-run"]});
try {
  for (const [lang, started] of [["zh-CN","外部启动"],["ja-JP","外部から開始"],["en-US","Started externally"]]) {
    const page=await browser.newPage({viewport:{width:1000,height:815},locale:lang,offline:true});
    const errors=[];
    page.on("pageerror",e=>errors.push(e.name));
    page.setDefaultTimeout(6500);
    await page.route("**/*",r=>{errors.push("unexpected request");return r.abort()});
    await page.evaluate(lang=>{
      const w=window.fixture={lang, calls:[], polls:0, view:{enabled:false,external:false}, client:{
        command:"C:\\Fixture\\runtime\\python.exe",args:["-I","-B","-m","desktop.mcp"]}};
      Object.defineProperty(navigator,"clipboard",{value:{writeText:async v=>{
        if(w.denyCopy)throw Error("unfocused");
        w.copy=v;
      }}});
      const bridge=new EventTarget();
      Object.defineProperty(window.chrome,"webview",{value:Object.assign(bridge,{
        postMessage(msg) {
          const [,,id,action,body]=msg.split("|");
          const args=JSON.parse(body||"{}");
          let v=w.view;
          const reply=result=>bridge.dispatchEvent(new MessageEvent("message",{data:{id,result}}));
          if(action==="controlView") {
            w.polls++;
            if(w.lost) return reply({error:"unavailable"});
          }
          else if(action==="controlEnable") v.enabled=true;
          else if(action==="controlDisable") v=w.view={enabled:false,external:false};
          else if(action==="monitorStop") {v.external=false;v.state="stopped";w.failed=false;}
          else if(action==="qualityTiming") return reply({});
          else if(args.pair!==v.pair || args.revision!==v.revision) throw Error("Stale pair");
          else if(action==="controlCancel") v=w.view={enabled:true,external:false,notice:"cancelled"};
          else if(action==="controlApprove") {
            if(w.reject) return reply({error:"unavailable"});
            v.phase="approved";
          } else if(action==="controlSelect") Object.assign(v,{preset:args.preset,revision:"second",
            gateway:"192.168.1.1",refs:["1.1.1.1","8.8.8.8"]});
          else throw Error("Unexpected command");
          w.calls.push(action);
          const snapshot=structuredClone(v);
          if(action==="controlSelect") window.setTimeout(()=>reply(snapshot),250);
          else reply(snapshot);
        }
      })});
      window.fetch=async url=>{
        if(url!=="/api/dashboard/v1/network-live") return new Response(null,{status:503});
        if(w.failed) return new Response(null,{status:503});
        if(!w.view.external) return Response.json({running:false});
        return Response.json({running:true,scope:"quality",rehearsal:true,incidents:0,duration:60,
          samples:{gateway:[Date.now()/1000,"reply",1,0,false]},start:Date.now()/1000-1});
      };
    },lang);
    await page.addStyleTag({content:app.output.find(f=>f.type==="asset"&&f.fileName.endsWith(".css")).source});
    await page.addScriptTag({content:app.output.find(f=>f.type==="chunk").code});
    const q=s=>page.locator(s);
    const panel=q(".control-panel");
    const shot=async name=>{if(output)await page.screenshot({path:join(output,lang+"-"+name+".png")});};
    const show=settings=>page.evaluate(settings=>window.fixture.show(settings),settings);
    const update=view=>page.evaluate(view=>Object.assign(window.fixture.view,view),view);
    const pair={phase:"pending",pair:"001122334455",pid:4321,revision:"first",preset:"loopback",ttl:90,network:true,notice:""};
    await panel.locator("summary").click();
    await panel.locator("details button").first().click();
    const toml=await page.evaluate(()=>window.fixture.copy);
    assert(toml.includes("[mcp_servers.status-monitor-control]")&&toml.includes("--control")&&!toml.includes("--history"));
    await page.evaluate(()=>window.fixture.denyCopy=true);
    await panel.locator("details button").first().press("Enter");
    await panel.getByText(/Ctrl\+C/).waitFor();
    assert(await panel.locator("textarea").first().evaluate((el,toml)=>
      el.readOnly && el.value===toml && el===document.activeElement &&
      el.selectionStart===0 && el.selectionEnd===el.value.length,toml));
    const toggle=q(".control-head button");
    await toggle.click();
    await show(false);
    await q(".welcome").waitFor();
    await page.evaluate(()=>window.fixture.lost=true);
    await panel.locator("[role=alert]").waitFor();
    await q(".home-header .stop").waitFor();
    await page.evaluate(()=>window.fixture.lost=false);
    await panel.locator("[role=alert]").waitFor({state:"detached"});
    await update(pair);
    assert.equal(await panel.locator("input[type=checkbox]").count(),0);
    const approve=panel.locator(".primary");
    await approve.waitFor();
    assert(await approve.isEnabled());
    await panel.locator("select").selectOption("network900");
    assert(await approve.isDisabled());
    // The bridge and the React commit can both finish after the select event.
    const limits=panel.locator("ul li");
    await panel.locator(".control-plan details > summary").click();
    await limits.nth(2).waitFor();
    assert.equal(await panel.locator("select").inputValue(),"network900");
    assert(await approve.isEnabled());
    assert.equal(await page.evaluate(()=>window.fixture.calls.includes("controlApprove")),false);
    assert.match(await limits.nth(0).innerText(),/1\/s.*900/);
    assert.match(await limits.nth(1).innerText(),/1\/2 s.*450 × 2/);
    assert.match(await limits.nth(2).innerText(),/1800/);
    assert.match(await limits.nth(2).innerText(),/7,200/);
    await panel.locator(".actions button").last().click();
    await approve.waitFor({state:"detached"});
    await update({...pair,revision:"third"});
    await approve.waitFor();
    await shot("approve");
    await page.evaluate(()=>window.fixture.reject=true);
    await approve.click();
    await panel.locator("[role=alert]").waitFor();
    await page.evaluate(()=>window.fixture.reject=false);
    await approve.click();
    await approve.waitFor({state:"detached"});
    await update({phase:"used",external:true,state:"running"});
    await q(".live-readings").waitFor();
    assert.equal(await panel.locator("strong").innerText(),started);
    await shot("running");
    await show(true);
    await panel.locator("summary").waitFor();
    await page.evaluate(()=>window.fixture.failed=true);
    await show(false);
    await q(".home-body [role=alert]").waitFor();
    await q(".home-header .stop").click();
    await q(".welcome").waitFor();
    await update({phase:"used",external:true,state:"running"});
    await q(".live-readings").waitFor();
    await toggle.click();
    await panel.waitFor({state:"detached"});
    await q(".welcome").waitFor();
    await q(".home-header button.primary").waitFor();
    const polls=()=>page.evaluate(()=>window.fixture.polls);
    const before=await polls();
    await page.waitForTimeout(1450);
    assert.equal(await polls(),before);
    assert.equal(await page.evaluate(()=>window.fixture.calls.filter(x=>x==="monitorStop").length),1);
    assert.deepEqual(errors,[]);
    console.log(lang,"copy, plan, cancel, approval failure, idle refresh, remount, manual stop and no disabled polling");
    await page.close();
  }
} finally {await browser.close();}
