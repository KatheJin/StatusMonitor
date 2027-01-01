// Windows CI only. Drive the WebView2 rendered by the actual unpacked executable.
import assert from "node:assert/strict";
import { processTree } from "./desktop-process-tree.mjs";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import { randomBytes } from "node:crypto";
import { createInterface } from "node:readline";
import fs from "node:fs/promises";
import net from "node:net";
import { inflateSync } from "node:zlib";
import { availableParallelism } from "node:os";
import { DatabaseSync } from "node:sqlite";
import path from "node:path";
import { setTimeout as delay } from "node:timers/promises";
import { chromium, expect } from "@playwright/test";

const [exe, evidence] = process.argv.slice(2);
if (process.platform !== "win32" || process.env.GITHUB_ACTIONS !== "true") throw Error("Disposable Windows runner required");
const base = path.join(process.env.LOCALAPPDATA, "StatusMonitor Desktop Alpha");
await assert.rejects(fs.access(base), {code: "ENOENT"});
await fs.mkdir(evidence, {recursive:true});
const ps = path.join(process.env.SystemRoot, "System32/WindowsPowerShell/v1.0/powershell.exe");
const shell = script => {
  const p = spawnSync(ps, ["-NoProfile", "-NonInteractive", "-Command", script], {encoding:"utf8", windowsHide:true});
  if (p.status !== 0) throw Error("Process inventory or window action failed: " + p.status);
  return p.stdout.trim();
};
const inventory = pid => processTree(pid, JSON.parse(shell(
  "ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Process | Select-Object ProcessId,ParentProcessId,Name," +
  "@{n='Born';e={if ($_.CreationDate) {$_.CreationDate.ToUniversalTime().Ticks.ToString()}}},WorkingSetSize,UserModeTime,KernelModeTime,ReadTransferCount,WriteTransferCount)"
)));
const bytes = rows => rows.reduce((sum,r)=>sum+Number(r.WorkingSetSize),0);
const clock = () => performance.now();
const sentinel = net.createServer(sock=>sock.end("operator-port-fixture"));
await new Promise((resolve,reject)=>sentinel.once("error",reject).listen(8766,"127.0.0.1",resolve));
const clean = {};
for (const k of ["SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","LOCALAPPDATA","APPDATA","ProgramFiles","ProgramFiles(x86)","ProgramW6432","SystemDrive","ComSpec","PSExecutionPolicyPreference","CI","GITHUB_ACTIONS"])
  if (process.env[k]) clean[k] = process.env[k];
clean.PATH = path.join(process.env.SystemRoot,"System32");
const measures = {};
const historyFile = path.join(base,"History","network.db");
let child, browser, page, development, testEngine, mcpClient;
async function developerHistory() {
  const res = await fetch("http://127.0.0.1:8770/api/dashboard/v1/network-history",
    {headers:{"X-Dashboard-Client":"dashboard-v1"},signal:AbortSignal.timeout(2000)});
  assert.equal(res.status,200);
  return res.json();
}
function nativeAction(action, value) {
  console.log("Native window",action,action==="capture" ? path.basename(value) : value);
  const p = spawnSync(ps, ["-NoProfile","-NonInteractive","-STA","-File",
    path.resolve("desktop/acceptance-window.ps1"),String(child.pid),action,value],
    {encoding:"utf8",windowsHide:true,timeout:115000});
  if (p.status !== 0) throw Error("Native window " + action + " failed: " + (p.stderr || p.error || p.status));
  return p.stdout.trim();
}
async function credential(operation, button) {
  const invoke=spawn(ps,["-NoProfile","-NonInteractive","-STA","-File",path.resolve("desktop/acceptance-window.ps1"),String(child.pid),"invoke",button],
    {stdio:"inherit",windowsHide:true});
  const completed=once(invoke,"exit",{signal:AbortSignal.timeout(40000)});
  const dialog=spawnSync(ps,["-NoProfile","-NonInteractive","-STA","-File",path.resolve("desktop/acceptance-key.ps1"),String(child.pid),operation],
    {encoding:"utf8",windowsHide:true,timeout:30000});
  assert.equal(dialog.status,0,dialog.stderr);
  assert.equal((await completed)[0],0);
  nativeAction("wait",operation==="forget"?"Configure key":"Replace key");
  const keyFile=path.join(base,"Credentials","openai.dpapi");
  if(operation==="forget") await assert.rejects(fs.access(keyFile),{code:"ENOENT"});
  else {
    assert.ok(!(await fs.readFile(keyFile)).includes(Buffer.from("desktop-test-fixture")));
    const check=spawnSync(path.join(path.dirname(exe),"runtime","python.exe"),["-I","-B","-c",
      "from desktop.features import root;from dashboard.network_key import load;import sys;assert load(root()/'Credentials')=='desktop-test-fixture-'+sys.argv[1]",operation],
      {env:clean,windowsHide:true,timeout:30000});
    assert.equal(check.status,0);
  }
}
function launch(simulation = false) {
  child = spawn(exe, simulation ? ["--simulate-ai"] : [], {cwd:path.dirname(exe),env:clean,stdio:["ignore","ignore","inherit"]});
}
async function openBrowserReport() {
  // Separate test client of the real packaged engine, using only the closed, disposable Alpha store.
  const token=randomBytes(32).toString("hex");
  testEngine=spawn(path.join(path.dirname(exe),"runtime","python.exe"),["-I","-B","-m","desktop.engine","--simulate-ai"],
    {env:clean,cwd:path.dirname(exe),stdio:["pipe","pipe","inherit"],windowsHide:true});
  const lines=createInterface({input:testEngine.stdout});
  const ready=once(lines,"line",{signal:AbortSignal.timeout(45000)});
  testEngine.stdin.write(token+"\n[]\n");
  const [port]=await ready;
  lines.close();
  assert.match(port,/^[0-9]+$/);
  assert.notEqual(port,"8770");
  const origin="http://127.0.0.1:"+port;
  browser=await chromium.launch({channel:"msedge"});
  const context=await browser.newContext({viewport:{width:1050,height:760}});
  await context.route("**/*",route=>{
    if(new URL(route.request().url()).origin!==origin) return route.abort();
    return route.continue({headers:{...route.request().headers(),"X-Status-Window":token}});
  });
  page=await context.newPage();
  await page.goto(origin);
  await expect(page.getByRole("heading",{name:"Continuous monitoring",exact:true})).toBeVisible();
  return origin;
}
async function diskBytes(dir) {
  let total=0;
  for (const file of await fs.readdir(dir,{withFileTypes:true})) {
    const target=path.join(dir,file.name);
    try {
      if(file.isDirectory()) total+=await diskBytes(target);
      else if(file.isFile()) total+=(await fs.stat(target)).size;
    } catch(e) { if(!["ENOENT","EBUSY","EPERM"].includes(e.code)) throw e; }
  }
  return total;
}

async function measureTree(){
  const dbPath=path.join(base,"Monitoring","series.db");
  const diskBefore=await diskBytes(base),fileBefore=(await fs.stat(dbPath)).size;
  nativeAction("invoke","Try an offline demo");
  nativeAction("wait","Stop monitoring");
  const snapshots=[];
  for(let i=0;i<=6;i++){
    if(i) await delay(4000);
    const rows=inventory(child.pid);
    snapshots.push({rows,at:clock()});
  }
  nativeAction("invoke","Stop monitoring");
  nativeAction("wait","Try an offline demo");
  const key=r=>r.ProcessId+"/"+r.Born;
  let cpu=0,writes=0,reads=0;
  for(let i=1;i<snapshots.length;i++){
    const prev=new Map(snapshots[i-1].rows.map(r=>[key(r),r]));
    for(const r of snapshots[i].rows){
      const old=prev.get(key(r));
      if(!old)continue;
      cpu+=(Number(r.UserModeTime)-Number(old.UserModeTime)+Number(r.KernelModeTime)-Number(old.KernelModeTime))/1e7;
      writes+=Number(r.WriteTransferCount)-Number(old.WriteTransferCount);
      reads+=Number(r.ReadTransferCount)-Number(old.ReadTransferCount);
    }
  }
  const seconds=(snapshots.at(-1).at-snapshots[0].at)/1000;
  const db=new DatabaseSync(dbPath,{readOnly:true});
  try{
    const run=db.prepare("SELECT * FROM sessions WHERE scope='quality' ORDER BY rowid DESC LIMIT 1").get();
    assert.equal(run.state,"stopped");
    const rows=db.prepare("SELECT data FROM q_raw WHERE id=?").all(run.id).flatMap(r=>JSON.parse(inflateSync(r.data)));
    const refresh=db.prepare("SELECT ms,bytes FROM q_refresh WHERE id=?").all(run.id);
    const sort=a=>a.sort((x,y)=>x-y);
    const p95=a=>sort(a)[Math.ceil(a.length*.95)-1];
    const echo=rows.filter(r=>r.role!=="host");
    const replies=echo.filter(r=>r.status==="reply").length;
    const skew=echo.map(r=>Math.abs(r.at-run.start-r.slot)*1000);
    const timing=db.prepare("SELECT setup_ms,active,drain_ms FROM q_timing WHERE id=?").get(run.id);
    assert.ok(timing.active>0 && Math.abs(run.end-run.start-timing.active)<.001);
    const expected=Math.ceil(timing.active);
    const lanes={};
    for(const role of ["gateway","ref1","ref2"]){
      const lane=echo.filter(r=>r.role===role).sort((a,b)=>a.slot-b.slot);
      const seen=new Set(lane.map(r=>r.slot));
      assert.equal(seen.size,lane.length);
      assert.ok(lane.every(r=>r.slot>=0 && r.slot<timing.active));
      const holes=Array.from({length:expected},(_,i)=>i).filter(i=>!seen.has(i));
      lanes[role]={
        first:lane[0]?.slot,last:lane.at(-1)?.slot,observed:lane.length,
        first_lag_ms:lane[0]?.lag_ms,max_lag_ms:Math.max(...lane.map(r=>r.lag_ms)),
        missing:holes.map(i=>[i,
          lane.some(r=>r.spacing_skip===i)?"spacing":
          lane.some(r=>r.late_from<=i && i<r.slot)?"late wake":
          lane.some(r=>r.slot<i && i<r.overrun_until)?"overrun":
          i>lane.at(-1)?.slot?"stop boundary":"unexplained"]),
        no_reply:lane.filter(r=>["timeout","unreachable"].includes(r.status)).length,
      };
    }
    const names=new Set(snapshots.flatMap(s=>s.rows.map(r=>r.Name.toLowerCase())));
    const result={
      seconds,logical_processors:availableParallelism(),cpu_seconds:cpu,cpu_percent:100*cpu/seconds/availableParallelism(),
      processes:snapshots.map(s=>s.rows.length),working_set:snapshots.map(s=>bytes(s.rows)),
      webview:names.has("msedgewebview2.exe"),engine:names.has("python.exe"),
      disk_growth:(await diskBytes(base))-diskBefore,db_growth:(await fs.stat(dbPath)).size-fileBefore,
      tree_io_write:writes,tree_io_read:reads,refreshes:refresh.length,
      refresh_p95_ms:p95(refresh.map(r=>r.ms)),live_http_transfer_bytes:refresh.reduce((s,r)=>s+r.bytes,0),
      echo_sent:run.spent,echo_replies:replies,icmp_payload_bytes:(run.spent+replies)*32,
      duration:timing.active,setup_ms:timing.setup_ms,drain_ms:timing.drain_ms,
      echo_observed:echo.length,due:expected*3,lanes,monotonic_p95_ms:p95(echo.map(r=>r.lag_ms)),
      start_error_p95_ms:p95(skew),host_samples:rows.length-echo.length
    };
    console.log("QUALITY_TREE "+JSON.stringify(result));
    const gaps=Object.values(lanes).flatMap(v=>v.missing);
    assert.equal(echo.length+gaps.length,result.due);
    assert.ok(!gaps.some(([,cause])=>cause==="unexplained"));
    assert.equal(echo.length,run.spent);
    assert.equal(replies,echo.length);
    measures.quality=result;
    assert.ok(result.webview && result.engine && result.host_samples>=3);
    assert.ok(refresh.length>=3 && replies>=30 && run.spent<=180);
    for(const k of ["ref1","ref2","gateway"])assert.ok(echo.filter(r=>r.role===k).length>=15);
  } finally {db.close();}
}

async function close(abrupt = false) {
  const tracked = inventory(child.pid);
  const done=once(child,"exit");
  if (abrupt) child.kill();
  else assert.equal(shell("(Get-Process -Id "+child.pid+").CloseMainWindow()"),"True");
  await Promise.race([done,delay(10000,undefined,{ref:false}).then(()=>{throw Error("Window did not exit")})]);
  const identities = new Set(tracked.map(row => row.ProcessId + "/" + row.Born));
  const filter = tracked.map(row => "ProcessId=" + Number(row.ProcessId)).join(" OR ");
  await expect.poll(() => {
    const live = JSON.parse(shell("ConvertTo-Json -Compress -InputObject @(Get-CimInstance Win32_Process -Filter '" + filter +
      "' | Select-Object ProcessId,Name,@{n='Born';e={$_.CreationDate.ToUniversalTime().Ticks.ToString()}})"));
    return live.filter(row => identities.has(row.ProcessId + "/" + row.Born)).map(row => row.Name);
  }, {timeout:15000, message:"Every tracked application process must exit"}).toEqual([]);
  child=undefined;
}
try {
  // Allocate a fresh private acceptance fixture with the actual user SID as owner.
  // The 8770 launcher independently checks its ordinary owner/DACL; no flag or mock bypasses it.
  shell("$ErrorActionPreference='Stop'; $p=Join-Path $env:RUNNER_TEMP 'coexist-8770'; if(Test-Path -LiteralPath $p){throw 'Fixture exists'}; "
    +"$sid=[Security.Principal.WindowsIdentity]::GetCurrent().User; $acl=New-Object Security.AccessControl.DirectorySecurity; "
    +"$acl.SetOwner($sid); $acl.SetAccessRuleProtection($true,$false); "
    +"$acl.AddAccessRule([Security.AccessControl.FileSystemAccessRule]::new($sid,'FullControl','ContainerInherit,ObjectInherit','None','Allow')); "
    +"[IO.Directory]::CreateDirectory($p,$acl) | Out-Null");
  development = spawn(path.join(process.env.pythonLocation, "python.exe"),
    ["-B", "-m","dashboard","--port","8770","--network-mode","lab","--network-state",path.join(process.env.RUNNER_TEMP,"coexist-8770")],
    {cwd:process.cwd(),windowsHide:true,stdio:["ignore","ignore","inherit"]});
  await expect.poll(async()=>{
    if (development.exitCode !== null) throw Error("Isolated 8770 exited");
    try { return (await developerHistory()).profile; } catch { return ""; }
  },{timeout:55000}).toBe("lab");
  const before8770 = await developerHistory();
  assert.deepEqual(before8770.items,[]);
  const start=clock();
  launch();
  nativeAction("wait","Start continuous monitoring");
  nativeAction("wait","Try an offline demo");
  nativeAction("wait","Choose a test");
  measures.ready_ms=Math.round(clock()-start);
  measures.ready_working_set_bytes=bytes(inventory(child.pid));
  measures.window_dpi=Number(nativeAction("dpi","")); assert.ok(measures.window_dpi>=96);
  nativeAction("capture",path.join(evidence,"desktop-first-run.png"));
  nativeAction("frame","");
  nativeAction("wait","Try an offline demo");
  const second=spawnSync(exe,[],{env:clean,cwd:path.dirname(exe),timeout:5000});
  assert.equal(second.status,0);
  const duplicateGrant=spawnSync(exe,["--background-once"],{env:clean,cwd:path.dirname(exe),timeout:5000});
  assert.equal(duplicateGrant.status,32);
  assert.equal(child.exitCode,null);
  nativeAction("wait","Start continuous monitoring");
  nativeAction("invoke","Choose a test");
  nativeAction("invoke","Start test");
  try {
    nativeAction("wait","Review guidance");
  } catch (error) {
    const db = new DatabaseSync(historyFile,{readOnly:true});
    try {
      console.error("Isolated run states:",db.prepare("SELECT profile,state,(SELECT count(*) FROM json_each(evidence)) AS stages FROM runs").all());
    } finally { db.close(); }
    nativeAction("capture",path.join(evidence,"diagnostic-failure.png"));
    throw error;
  }
  nativeAction("focus","Test result");
  nativeAction("capture",path.join(evidence,"desktop-assessment.png"));
  for(const [name,file,content] of [
    ["Report history","history","Saved reports"],
    ["Continuous monitoring","overview","One-time test history"],
    ["Advanced tools","tools","Remote tests"],
    ["Remote tests","reference","Manage nodes"],
    ["Settings","settings","Configure key"],
  ]) {
    nativeAction("invoke",name);
    nativeAction("wait",content);
    nativeAction("capture",path.join(evidence,"desktop-"+file+".png"));
  }
  nativeAction("invoke","Continuous monitoring");
  const originalBounds = nativeAction("size","");
  assert.match(originalBounds,/^[1-9][0-9]{2,3}x[1-9][0-9]{2,3}$/);
  nativeAction("narrow","");
  nativeAction("wait","One-time test history");
  nativeAction("capture",path.join(evidence,"desktop-compact.png"));
  nativeAction("restore",originalBounds);
  measures.window_bounds = originalBounds;
  measures.compact_bounds = "680x590";
  const rows=inventory(child.pid);
  measures.processes_after_test=rows.length;
  measures.after_test_working_set_bytes=bytes(rows);
  measures.after_test_cpu_seconds=rows.reduce((s,r)=>s+(Number(r.UserModeTime)+Number(r.KernelModeTime))/1e7,0);
  // Sample an idle window after a completed test. Record counters without a hardware-specific threshold.
  await delay(30000);
  const idleRows = inventory(child.pid);
  measures.idle_sample_seconds = 30;
  measures.idle_processes = idleRows.length;
  measures.idle_working_set_bytes = bytes(idleRows);
  measures.idle_tree_cpu_seconds = idleRows.reduce((s,r)=>s+(Number(r.UserModeTime)+Number(r.KernelModeTime))/1e7,0);
  await close();
  const saved=new DatabaseSync(historyFile,{readOnly:true});
  let id;
  try {
    const records=saved.prepare("SELECT id,state,profile,evidence FROM runs").all();
    assert.equal(records.length,1);
    assert.equal(records[0].state,"completed");
    assert.equal(records[0].profile,"lab");
    id=records[0].id;
    const observed=JSON.parse(records[0].evidence);
    assert.equal(observed.target.status,200);
    assert.equal(observed.control.status,200);
  } finally { saved.close(); }
  const reopen=clock();
  launch();
  nativeAction("wait","One-time test history");
  measures.reopen_ms=Math.round(clock()-reopen);
  nativeAction("invoke","Advanced tools");
  nativeAction("invoke","Single target and local checks");
  nativeAction("wait","Monitoring off");
  nativeAction("wait","Other modes and local checks");
  nativeAction("invoke","60-second checkup");
  nativeAction("wait","Stop monitoring");
  nativeAction("wait","Trends");
  await delay(11000);
  nativeAction("focus","Trends");
  nativeAction("capture",path.join(evidence,"desktop-monitoring.png"));
  await close(true);
  // Initialize the separate simulation journal through the same native private-store setup.
  launch(true);
  nativeAction("wait","One-time test history");
  await close();
  const series = new DatabaseSync(path.join(base,"Monitoring","series.db"),{readOnly:true});
  try {
    const state = series.prepare("SELECT scope,state,budget,spent FROM sessions").get();
    assert.equal(state.scope,"loopback");
    assert.ok(["stopped","interrupted"].includes(state.state),state.state);
    assert.ok(state.spent>=4 && state.spent<=state.budget);
    assert.ok(series.prepare("SELECT count(*) AS n FROM points WHERE json_extract(data,'$.network.status')=200").get().n>=2);
  } finally { series.close(); }
  launch();
  nativeAction("wait","Try an offline demo");
  await measureTree();
  nativeAction("invoke","Full report and history");
  nativeAction("wait","Report with charts");
  await close();
  // Add a distinct, explicitly synthetic failure only to this runner's closed Alpha store.
  const fixtureId = "00000000000000000000000000000052";
  const at = "2026-01-01T00:00:00+00:00";
  const sample = {method:"HEAD",zone:"loopback",started:at,ended:at,observed_utc:at,quality:"observed"};
  const evidenceRow = {target:{...sample,target:"fixture-A",outcome:"http_status_error",status:503},
    control:{...sample,target:"fixture-B",outcome:"http_ok",status:200}};
  const archive = new DatabaseSync(path.join(base,"History","network.db"));
  try {
    archive.prepare("INSERT INTO runs VALUES (?,?,?,?,?,?,?)").run(fixtureId,"lab","synthetic",at,0,"completed",JSON.stringify(evidenceRow));
  } finally { archive.close(); }
  const origin=await openBrowserReport();
  await page.getByText("One-time test history",{exact:true}).click();
  const readings = page.locator(".readings");
  await expect(readings).toContainText("503");
  await expect(readings).toContainText("200");
  await expect(page.locator(".status-line")).toBeVisible();
  const requests=[];
  page.on("request",r=>requests.push([r.method(),new URL(r.url()).hostname,new URL(r.url()).pathname]));
  await page.getByRole("button",{name:"Choose a test",exact:true}).click();
  await expect(page.getByRole("heading",{name:"Previous test result",exact:true})).toBeVisible();
  const select=page.getByLabel("Test mode");
  for (const mode of ["gateway","internet-once"]) {
    await select.selectOption(mode);
    await expect(page.getByRole("button",{name:"Allow this connection and start"})).toBeEnabled();
    await expect(page.getByRole("checkbox")).toHaveCount(0);
  }
  await select.selectOption("website");
  await expect(page.getByRole("button",{name:"Allow this connection and start"})).toBeDisabled();
  await page.getByLabel("Website address (HTTPS)").fill("https://example.invalid/");
  await expect(page.getByRole("button",{name:"Allow this connection and start"})).toBeEnabled();
  assert.equal(requests.filter(([m])=>m==="POST").length,0);
  for (const mode of ["vpn-once","proxy","lab-proxy"]) {
    await select.selectOption(mode);
    const start=page.getByRole("button",{name:"Allow this connection and start"});
    if(mode==="lab-proxy") await expect(start).toBeEnabled();
    else await expect(start).toBeDisabled();
    await expect(page.getByRole("checkbox")).toHaveCount(0);
  }
  await select.selectOption("internet-once");
  await expect(page.locator(".scope")).toContainText("dns.google");
  await select.selectOption("lab");
  const forbidden=await fetch(new URL("/api/dashboard/v1/network-history",origin));
  assert.equal(forbidden.status,403);
  await page.getByRole("button",{name:"Report history",exact:true}).click();
  await expect(page.locator("button.record")).toHaveCount(2);
  await page.locator("button.record").last().click();
  await expect(page.locator(".result")).toBeVisible();
  const record=await page.evaluate(async id=>(await fetch("/api/dashboard/v1/network-run?id="+id,{headers:{"X-Dashboard-Client":"dashboard-v1"}})).json(),id);
  assert.equal(record.assessment.root_cause,"unknown");
  const preview=await page.evaluate(async id=>(await fetch("/api/dashboard/v1/network-ai-preview?model=gpt-5.4-mini-2026-03-17&id="+id,{headers:{"X-Dashboard-Client":"dashboard-v1"}})).json(),id);
  assert.equal(preview.enabled,true); assert.equal(preview.configured,true);
  await page.getByRole("button",{name:"Settings",exact:true}).click();
  for(const lang of ["zh-CN","ja-JP","en-US"]){
    await page.getByLabel("Language").selectOption(lang);
    await expect(page.locator("html")).toHaveAttribute("lang",lang);
    for(const width of [600,820,1120]){
      await page.setViewportSize({width,height:680});
      assert.ok(await page.evaluate(()=>document.querySelector("main").scrollWidth <= document.querySelector("main").clientWidth+1));
    }
  }
  await page.getByRole("button",{name:"Report history",exact:true}).focus();
  await page.keyboard.press("Enter");
  await expect(page.getByRole("heading",{name:"Report history",exact:true})).toBeVisible();
  await page.keyboard.press("Tab");
  assert.ok(await page.evaluate(()=>document.activeElement!==document.body));
  await page.getByRole("button",{name:"Advanced tools",exact:true}).click();
  await page.getByRole("button",{name:"Troubleshooting",exact:true}).click();
  await page.getByLabel("Selected report").selectOption(fixtureId);
  await expect(page.getByLabel("Selected report")).toHaveValue(fixtureId);
  await page.getByRole("button",{name:"Review local checks"}).click();
  const advice=page.locator(".net-advice");
  await expect(advice).toContainText("K-HTTP@1#origin");
  await advice.locator("summary").click();
  await advice.getByLabel("Simulation scenario").selectOption("unavailable");
  await advice.getByRole("button",{name:"Run offline simulation"}).click();
  await expect(advice.getByRole("heading",{name:"Simulated AI analysis · Model unavailable"})).toBeVisible();
  await expect(advice).toContainText("K-HTTP@1#origin");
  await expect(advice).toBeVisible();
  assert.deepEqual(requests.filter(([m])=>m==="POST").map(r=>r[2]),["/api/dashboard/v1/network-simulate"]);
  assert.ok(requests.every(([,h])=>h==="127.0.0.1"));
  const product=page.locator(".net-product");
  await product.getByRole("button",{name:"Preview one request"}).click();
  await product.getByRole("checkbox").check();
  await product.getByRole("button",{name:"Authorize and send once"}).click();
  await expect(product).toContainText("Simulated transport",{timeout:60000});
  await expect(product).toContainText("Validated selections");
  await expect(product.getByRole("heading",{name:"Simulated report"})).toBeVisible();
  await expect(product.locator(".report-sources")).toContainText("the recorded response was HTTP 503");
  await expect(product.locator(".report-sources")).toContainText("Included in the request · K-HTTP@1#origin");
  await expect(product.locator(".report-sources")).toContainText("K-NETLOCAL@1#history");
  await expect(product.getByRole("button",{name:"Authorize and send once"})).toHaveCount(0);
  await browser.close(); browser=undefined;
  const ended=once(testEngine,"exit",{signal:AbortSignal.timeout(10000)});
  testEngine.stdin.end();
  assert.equal((await ended)[0],0); testEngine=undefined;
  launch(true);
  nativeAction("wait","One-time test history");
  nativeAction("invoke","Advanced tools");
  nativeAction("invoke","Troubleshooting");
  nativeAction("invoke","Preview one request");
  nativeAction("wait","Usage below comes from a test receipt. External requests and actual charges are zero.");
  nativeAction("focus","Usage below comes from a test receipt. External requests and actual charges are zero.");
  nativeAction("capture",path.join(evidence,"desktop-ai-analysis.png"));
  nativeAction("invoke","Settings");
  nativeAction("wait","Configure key");
  nativeAction("capture",path.join(evidence,"desktop-ai-settings.png"));
  await credential("save","Configure key");
  await credential("replace","Replace key");
  // A crash between encryption and replacement can leave two encrypted copies of the dummy key.
  const stagedKey = path.join(base, "Credentials", "openai.new");
  await fs.copyFile(path.join(base, "Credentials", "openai.dpapi"), stagedKey);
  await credential("forget","Remove key");
  await assert.rejects(fs.access(stagedKey), {code:"ENOENT"});
  nativeAction("invoke","Advanced settings and MCP");
  nativeAction("share-first","two");
  nativeAction("invoke","Save sharing scope");
  nativeAction("wait","Stop sharing");
  const interpreter=path.join(path.dirname(exe),"runtime","python.exe");
  mcpClient=spawn(interpreter,["-I","-B",path.resolve("desktop/acceptance-mcp.py")],
    {env:{...clean,GITHUB_ACTIONS:"true"},windowsHide:true,stdio:["pipe","pipe","inherit"]});
  const channel=createInterface({input:mcpClient.stdout})[Symbol.asyncIterator]();
  const exited=once(mcpClient,"exit",{signal:AbortSignal.timeout(50000)});
  assert.equal((await channel.next()).value,"SHARED");
  nativeAction("invoke","Stop sharing");
  await expect.poll(()=>{
    const reader=new DatabaseSync(historyFile,{readOnly:true});
    try {
      reader.exec("PRAGMA busy_timeout=750");
      return reader.prepare("SELECT count(*) AS n FROM desktop_shares").get().n;
    } catch (error) {
      if ([5,6].includes(error.errcode & 255)) return "write in progress";
      throw error;
    } finally { reader.close(); }
  }).toBe(0);
  mcpClient.stdin.end("revoked\n");
  assert.equal((await channel.next()).value,"REVOKED");
  assert.equal((await exited)[0],0);mcpClient=undefined;
  const off=spawnSync(interpreter,["-I","-B","-m","desktop.mcp"],{env:clean,windowsHide:true,timeout:10000});
  assert.equal(off.status,2);
  assert.equal(off.stdout.length,0);
  assert.equal(off.stderr.toString().trim(),"status-monitor-mcp sharing_disabled");
  nativeAction("invoke","Continuous monitoring");
  nativeAction("wait","One-time test history");
  await close();
  const liveLedger = new DatabaseSync(path.join(base,"AI","runs.db"),{readOnly:true});
  try { assert.equal(liveLedger.prepare("SELECT count(*) AS n FROM runs").get().n,0); }
  finally { liveLedger.close(); }
  assert.ok(sentinel.listening);
  assert.deepEqual(await developerHistory(),before8770);
  measures.coexisting_lab_port = 8770;
  await fs.writeFile(path.join(evidence,"acceptance.json"),JSON.stringify(measures,null,2));
  console.log("DESKTOP_ACCEPTANCE "+JSON.stringify(measures));
} finally {
  if(child && child.exitCode===null) child.kill();
  if(development && development.exitCode===null) development.kill();
  sentinel.close();
  if(mcpClient && mcpClient.exitCode===null) mcpClient.kill();
  if(testEngine && testEngine.exitCode===null) testEngine.kill();
  if(browser?.isConnected()) await browser.close();
}
