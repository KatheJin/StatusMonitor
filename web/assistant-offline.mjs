// UI only. No browser networking, provider, local history or Codex config.
import assert from "node:assert/strict";
import {join} from "node:path";
import {build} from "vite";
import {chromium} from "playwright";

const [exe,out]=process.argv.slice(2);
const app=await build({
  configFile:false,logLevel:"error",
  plugins:[{name:"assistant-ui",
    resolveId(id){if(id==="fixture") return process.cwd()+"/fixture.tsx"},
    load(id){if(id.endsWith("/fixture.tsx")) return [
      'import React from "react";import {createRoot} from "react-dom/client";',
      'import {AssistantPanel} from "./src/AssistantPanel";',
      'import {ShareSelection} from "./src/HistorySharing";',
      'import "./src/desktop.css";import "./src/evidenceReview.css";',
      'import theme from "../desktop/theme.json";',
      'for(const [k,v] of Object.entries(theme))document.documentElement.style.setProperty("--"+k,v);',
      'const {lang,start}=window.lab;',
      'const checking=v=>window.lab.active=v,monitor=()=>window.lab.opened=true;',
      'createRoot(document.body).render(<main><AssistantPanel lang={lang} page="settings" onChecking={checking} monitor={monitor}/>',
      '<div className="panel"><ShareSelection lang={lang} id="demo" start={start} end={start+60}/></div></main>);',
    ].join("\n")}}],
  build:{write:false,cssCodeSplit:false,rollupOptions:{input:"fixture",output:{format:"iife",codeSplitting:false}}}
});
const browser=await chromium.launch({executablePath:exe,headless:true,args:["--disable-background-networking","--disable-sync","--no-first-run"]});
try {
  for(const [lang,connect,ready,online,running,done,approve,cut,stop] of [
    ["zh-CN","连接 AI","已设置 Codex","Codex 已接入","AI 正在分析","分析已完成","检测网络","断开连接","停止共享"],
    ["ja-JP","AI を接続","Codex 設定済み","Codex 接続中","AI が分析中","分析完了","接続を測定","切断","共有を停止"],
    ["en-US","Connect AI","Codex configured","Codex connected","AI analyzing","Analysis complete","Check network","Disconnect","Stop sharing"]
  ]) {
    const page=await browser.newPage({viewport:{width:940,height:680},locale:lang,offline:true});
    page.setDefaultTimeout(5500);
    const errors=[];
    page.on("pageerror",e=>errors.push(e.name));
    await page.route("**/*",r=>{errors.push("unexpected request");return r.abort()});
    await page.evaluate(lang=>{
      const start=Date.parse("2026-01-15T07:49:40Z")/1000;
      const lab=window.lab={lang,start,state:{connection:"off",phase:"idle"},actions:[]};
      const bridge=new EventTarget();
      Object.defineProperty(window.chrome,"webview",{value:Object.assign(bridge,{
        postMessage(message){
          const [,,id,action,raw]=message.split("|"),args=JSON.parse(raw||"{}"),s=lab.state;
          let result=s;
          if(action!=="assistantView") lab.actions.push(action);
          if(action==="assistantConnect") {s.connection="ready";s.control=true;s.available=true;s.shared=0}
          else if(action==="assistantArm") s.permit=300;
          else if(action==="assistantDisarm") s.permit=0;
          else if(action==="assistantDisconnect"){s.connection="off";s.phase="idle"}
          else if(action==="historyPreview"){
            result={ticket:"ticket",preview:{alias:"s12345678",start,end:start+60,grain_s:1,compare:true,
              roles:args.roles,fields:["counts","latency","events","pairs"],expires:Math.floor(Date.now()/1000)+86400}};
          }else if(action==="historyEnable"){ s.shared=1; result={enabled:true,alias:"s12345678"}; }
          else if(action==="assistantAnalyze"&&args.alias==="s12345678"&&args.language===lang) s.phase="analyzing";
          else if(action==="assistantApprove"&&args.revision==="revision"){s.pending=null;s.checking=true}
          else if(action==="historyRevoke"){s.phase="cancelled";s.answer="";s.shared=0;result={enabled:false}}
          else if(action!=="assistantView") throw Error(action);
          bridge.dispatchEvent(new MessageEvent("message",{data:{id,result:{...result}}}));
        }
      })});
    },lang);
    await page.addStyleTag({content:app.output.find(x=>x.type==="asset"&&x.fileName.endsWith(".css")).source});
    await page.addStyleTag({content:"main{max-width:900px;margin:16px auto}body{overflow:auto}"});
    await page.addScriptTag({content:app.output.find(x=>x.type==="chunk").code});
    const panel=page.locator(".ask-bar");
    const button=name=>panel.getByRole("button",{name,exact:true});
    const change=patch=>page.evaluate(patch=>{
      Object.assign(window.lab.state,patch);
      window.dispatchEvent(new Event("assistant-refresh"));
    },patch);
    await button(connect).click();
    await panel.getByText(ready,{exact:true}).waitFor();
    assert.equal(await panel.getByText(online,{exact:true}).count(),0);
    await change({connection:"online"});
    await panel.getByText(online,{exact:true}).waitFor();
    assert.equal(await button(stop).count(),0);
    await panel.getByRole("button",{name:/5/}).click();
    await panel.getByRole("button",{name:/撤销检测授权|測定許可を取り消す|Revoke check permission/}).click();
    await panel.getByRole("button",{name:/5/}).waitFor();
    await page.locator(".ev-quick-share").click();
    await panel.getByText(running).waitFor();
    assert.equal(await panel.getByText(done).count(),0);
    await change({phase:"done",answer:"<b>fixture</b>",count:3});
    await panel.getByText(done).waitFor();
    assert.equal(await panel.locator(".ask-answer b").count(),0);
    assert.equal(await panel.locator(".ask-answer").innerText(),"<b>fixture</b>");
    await button(stop).click();
    await page.locator(".ev-ask").waitFor({state:"detached"});
    await panel.locator(".ask-answer").waitFor({state:"detached"});
    await change({phase:"idle",pending:"revision"});
    await button(approve).waitFor();
    await panel.screenshot({path:join(out,lang+"-approval.png")});
    await page.setViewportSize({width:415,height:850});
    assert(await panel.evaluate(e=>e.scrollWidth<=e.clientWidth));
    await button(approve).click();
    await page.waitForFunction(()=>window.lab.active===true);
    await page.locator(".ask-actions[role=status] button").click();
    assert(await page.evaluate(()=>window.lab.opened));
    await change({checking:false});
    await page.waitForFunction(()=>window.lab.active===false);
    await button(cut).click();
    await button(connect).waitFor();
    assert.deepEqual(await page.evaluate(()=>window.lab.actions),["assistantConnect","assistantArm","assistantDisarm","historyPreview","historyEnable",
      "assistantAnalyze","historyRevoke","assistantApprove","assistantDisconnect"]);
    assert.deepEqual(errors,[]);
    console.log(lang,"registration, session, scoped handoff, answer, revoke, approval, disconnect passed");
    await page.close();
  }
} finally {await browser.close()}
