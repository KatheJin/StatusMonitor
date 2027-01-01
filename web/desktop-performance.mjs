// Disposable, non-admin Windows job only. Both builds see the same fixed loopback workload.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs/promises";
import path from "node:path";
import { DatabaseSync } from "node:sqlite";
import { inflateSync } from "node:zlib";
import { availableParallelism } from "node:os";
import { setTimeout as delay } from "node:timers/promises";
import { processTree } from "./desktop-process-tree.mjs";

const [before,after,evidence] = process.argv.slice(2);
assert.equal(process.env.RUNNER_ENVIRONMENT,"github-hosted");
assert.equal(process.platform,"win32");
const profile = path.join(process.env.LOCALAPPDATA,"StatusMonitor Desktop Alpha");
const dbPath = path.join(profile,"Monitoring","series.db");
const ps = path.join(process.env.SystemRoot,"System32/WindowsPowerShell/v1.0/powershell.exe");
const script = path.resolve("desktop/acceptance-window.ps1");
const clean={};
for (const k of ["SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","LOCALAPPDATA","APPDATA","ProgramFiles","ProgramFiles(x86)","ProgramW6432","SystemDrive","ComSpec","PSExecutionPolicyPreference","CI","GITHUB_ACTIONS"])
  if(process.env[k]) clean[k]=process.env[k];
clean.PATH=path.join(process.env.SystemRoot,"System32");
await fs.mkdir(evidence,{recursive:true});
const report=[];
const rid = r=>r.ProcessId+"/"+r.Born;
const group = r=>r.Name.toLowerCase()==="msedgewebview2.exe"?"webview":r.Name.toLowerCase()==="python.exe"?"engine":"window";
const common=["-NoProfile","-NonInteractive","-STA"];
const sum=(arr,key)=>arr.reduce((a,r)=>a+Number(r[key]),0);

async function compare(build,exe){
  await assert.rejects(fs.access(profile),{code:"ENOENT"});
  const app=spawn(exe,[],{cwd:path.dirname(exe),env:clean,stdio:["ignore","ignore","inherit"]});
  const end=once(app,"exit");
  const command=(op,arg="")=>[...common,"-File",script,String(app.pid),op,arg];
  const ui=(op,arg="")=>{
    const p=spawnSync(ps,command(op,arg),{windowsHide:true,encoding:"utf8",timeout:115000});
    assert.equal(p.status,0,"Window action "+op+" "+p.stderr);
  };
  const snap=async()=>{
    const data=spawnSync(ps,[...common,"-Command",
      "ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name,"+
      "@{n='Born';e={if ($_.CreationDate) {$_.CreationDate.ToUniversalTime().Ticks.ToString()}}},WorkingSetSize,PrivatePageCount,UserModeTime,KernelModeTime,ReadTransferCount,WriteTransferCount)"],
      {windowsHide:true,encoding:"utf8"});
    assert.equal(data.status,0);
    const rows=processTree(app.pid,JSON.parse(data.stdout));
    return {time:performance.now(),utc:Date.now()/1000,rows,size:(await fs.stat(dbPath)).size};
  };
  const samples=[];
  async function phase(mode,action){
    const a=await snap();
    if(action) await action();
    else await delay(7500);
    const b=await snap(), seconds=(b.time-a.time)/1000;
    const prev=new Map(a.rows.map(r=>[rid(r),r]));
    let cpu=0,read=0,write=0;
    const parts={};
    for(const r of b.rows){
      const old=prev.get(rid(r));
      const component=parts[group(r)]??={ws:0,priv:0,cpu:0};
      component.ws+=Number(r.WorkingSetSize);
      component.priv+=Number(r.PrivatePageCount);
      if(!old)continue;
      const used=(Number(r.UserModeTime)-Number(old.UserModeTime)+Number(r.KernelModeTime)-Number(old.KernelModeTime))/1e7;
      component.cpu+=used;
      cpu+=used;
      read+=Number(r.ReadTransferCount)-Number(old.ReadTransferCount);
      write+=Number(r.WriteTransferCount)-Number(old.WriteTransferCount);
    }
    samples.push({build,mode,seconds,processes:b.rows.length,cores:availableParallelism(),
      cpu:100*cpu/seconds/availableParallelism(),ws:sum(b.rows,"WorkingSetSize"),priv:sum(b.rows,"PrivatePageCount"),
      read,write,db:b.size-a.size,parts,from:a.utc,to:b.utc});
  }
  try {
    ui("wait",build==="before"?"Run offline rehearsal":"Try an offline demo");
    await phase("idle");
    ui("capture",path.join(evidence,build+"-home.png"));
    await phase("display",()=>{ui("invoke",build==="before"?"Review targets":"Customize monitoring");ui("wait","Advanced settings");});
    // Do not opt in. Navigate away to discard the unsent form.
    if(build==="before"){ui("invoke","Monitoring");ui("wait","Monitoring off");ui("invoke","Overview");}
    else {ui("invoke","Quick checks");ui("wait","Choppy meeting audio");ui("invoke","Continuous monitoring");}
    ui("wait",build==="before"?"Run offline rehearsal":"Try an offline demo");ui("invoke",build==="before"?"Run offline rehearsal":"Try an offline demo");ui("wait","Stop monitoring");
    await phase("sampling");
    ui("park");
    await delay(1500);
    await phase("minimized");
    // Keep the first short window for comparability. Observe the same active
    // rehearsal after the initial WebView working-set transition as well.
    await phase("background",()=>delay(18000));
    ui("unpark");
    ui("wait","Stop monitoring");
    ui("invoke","Stop monitoring");ui("wait",build==="before"?"Run offline rehearsal":"Try an offline demo");
    await phase("history",()=>{
      ui("invoke","Full report and history");
      ui("wait","Report with charts");
    });
    ui("capture",path.join(evidence,build+"-report.png"));
    await phase("export",async()=>{
      const picker=spawn(ps,command("invoke","Report with charts"),{windowsHide:true,stdio:"inherit"});
      const done=once(picker,"exit");
      ui("save-quality",build);
      assert.equal((await done)[0],0);
      ui("wait","Saved");
      const html=await fs.readFile(path.join(process.env.RUNNER_TEMP,"quality-"+build+".html"),"utf8");
      assert.ok(html.includes("LOOPBACK") && html.includes("<svg"));
    });
    const db=new DatabaseSync(dbPath,{readOnly:true});
    try{
      const run=db.prepare("SELECT * FROM sessions WHERE scope='quality'").get();
      assert.equal(run.state,"stopped");
      const rows=db.prepare("SELECT data FROM q_raw").all().flatMap(r=>JSON.parse(inflateSync(r.data))).filter(r=>r.role!=="host");
      const ref=db.prepare("SELECT count(*) n, sum(bytes) bytes FROM q_refresh").get();
      for(const item of samples){
        const measured=rows.filter(r=>r.at>=item.from&&r.at<item.to);
        const due=Math.max(0,Math.ceil(Math.min(run.end,item.to)-run.start)-Math.ceil(Math.max(item.from,run.start)-run.start))*3;
        const planned=rows.filter(r=>run.start+r.slot>=item.from&&run.start+r.slot<item.to);
        const errors=planned.map(r=>Math.abs((r.at-run.start-r.slot)*1000)).sort((a,b)=>a-b);
        Object.assign(item,{due,observed:planned.length,replies:measured.filter(r=>r.status==="reply").length,
          lag95:errors[Math.ceil(errors.length*.95)-1]??null,
          payload:measured.reduce((s,r)=>s+(r.status==="reply"?64:32),0)});
        delete item.from; delete item.to;
        if(["sampling","minimized","background"].includes(item.mode)){
          assert.ok(item.replies>=15);
          assert.equal(item.observed,item.due,"Missing scheduled echo in "+item.mode);
          // Attribute replies to scheduled slots. A reply may cross the phase boundary.
          assert.ok(planned.every(r=>r.status==="reply"),"Missing loopback reply in "+item.mode);
        }
        console.log("TREE_PHASE "+JSON.stringify(item));
      }
      console.log("TREE_TOTAL "+JSON.stringify({build,refreshes:ref.n,liveBytes:ref.bytes,echoes:rows.length,replies:rows.filter(r=>r.status==="reply").length}));
      report.push(...samples);
    }finally{db.close()}
    const stopped=spawnSync(ps,[...common,"-Command","(Get-Process -Id "+app.pid+").CloseMainWindow()"],{encoding:"utf8",windowsHide:true});
    assert.equal(stopped.stdout.trim(),"True");
    assert.equal((await end)[0],0);
  }finally{if(app.exitCode===null) app.kill()}
}
await compare("before",before);
// Only the profile created above can exist on this fresh job. Keep both until runner disposal.
await fs.rename(profile,profile+" 025 fixture");
await compare("after",after);
await fs.writeFile(path.join(evidence,"paired.json"),JSON.stringify(report));
