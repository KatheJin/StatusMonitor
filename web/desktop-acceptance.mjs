// Windows CI only. Drive the WebView2 rendered by the actual unpacked executable.
import assert from "node:assert/strict";
import { spawn, spawnSync } from "node:child_process";
import { once } from "node:events";
import fs from "node:fs/promises";
import net from "node:net";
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
const inventory = pid => JSON.parse(shell(
  "$all=@(Get-CimInstance Win32_Process); $ids=@("+pid+"); do { $more=@($all | Where-Object { $_.ParentProcessId -in $ids -and $_.ProcessId -notin $ids } | ForEach-Object ProcessId); $ids+=$more } while($more.Count); ConvertTo-Json -Compress -InputObject @($all | Where-Object ProcessId -in $ids | Select-Object ProcessId,Name,WorkingSetSize,UserModeTime,KernelModeTime)"
));
const bytes = rows => rows.reduce((sum,r)=>sum+Number(r.WorkingSetSize),0);
const clock = () => performance.now();
const sentinel = net.createServer(sock=>sock.end("operator-port-fixture"));
await new Promise((resolve,reject)=>sentinel.once("error",reject).listen(8766,"127.0.0.1",resolve));
const clean = {};
for (const k of ["SystemRoot","WINDIR","TEMP","TMP","USERPROFILE","LOCALAPPDATA","APPDATA","ProgramFiles","ProgramFiles(x86)","ProgramW6432","SystemDrive","ComSpec","PSExecutionPolicyPreference"])
  if (process.env[k]) clean[k] = process.env[k];
clean.PATH = path.join(process.env.SystemRoot,"System32");
// Let the test renderer choose a port atomically. Read the endpoint that the renderer publishes.
clean.WEBVIEW2_ADDITIONAL_BROWSER_ARGUMENTS = "--remote-debugging-port=0";
const measures = {};
let child, browser, page, development;
async function developerHistory() {
  const res = await fetch("http://127.0.0.1:8770/api/dashboard/v1/network-history",
    {headers:{"X-Dashboard-Client":"dashboard-v1"},signal:AbortSignal.timeout(2000)});
  assert.equal(res.status,200);
  return res.json();
}
async function launch() {
  const start = clock();
  child = spawn(exe, [], {cwd:path.dirname(exe),env:clean,stdio:["ignore","ignore","pipe"]});
  child.stderr.on("data", b=>{
    const message=b.toString().match(/(?:ModuleNotFoundError|ImportError|FileNotFoundError|PermissionError|ValueError|DatabaseError|OperationalError):[^\r\n]*/);
    if(message) console.log(message[0].replace(/[A-Z]:\\[^'"]+/gi,"[runner path]"));
    const category=b.toString().match(/Desktop startup status: [a-z_]+/);
    if(category) console.log(category[0]);
  });
  let ws;
  try { await expect.poll(async()=>{
    if(child.exitCode!==null) throw Error("Standalone window exited "+child.exitCode);
    for (const dir of [path.join(base,"WebView","EBWebView"),path.join(base,"WebView")]) {
      try {
        const [port,resource] = (await fs.readFile(path.join(dir,"DevToolsActivePort"),"utf8")).trim().split(/\r?\n/);
        if (!/^[0-9]+$/.test(port) || !resource?.startsWith("/devtools/browser/")) continue;
        for (const host of ["127.0.0.1","[::1]"]) {
          try {
            browser=await chromium.connectOverCDP("ws://"+host+":"+port+resource,{timeout:2000});
            ws=true; break;
          } catch {}
        }
      } catch {}
      if(ws) break;
    }
    return !!ws;
  },{timeout:65000}).toBe(true); }
  catch (error) {
    const title=shell("(Get-Process -Id "+child.pid+").MainWindowTitle");
    console.log("Window status",title.startsWith("Status Monitor") ? title : "no app title",
      "children",inventory(child.pid).map(p=>p.Name));
    const files=await fs.readdir(path.join(base,"History")).catch(()=>[]);
    console.log("Created desktop history:",files.includes("network.db"),"writer lock:",files.includes("network.writer.lock"));
    console.log("Debug flags (runner only)",shell("Get-CimInstance Win32_Process -Filter \"Name='msedgewebview2.exe'\" | ForEach-Object { [regex]::Matches($_.CommandLine,'--remote-debugging-(port=[0-9]+|pipe)') | ForEach-Object Value }"));
    console.log("Renderer discovery files",(await fs.readdir(path.join(base,"WebView"),{recursive:true}).catch(()=>[])).filter(n=>/devtoolsactiveport$/i.test(n)).map(n=>path.basename(n)));
    throw error;
  }
  await expect.poll(()=>{
    page=browser.contexts().flatMap(c=>c.pages()).find(p=>p.url().startsWith("http://127.0.0.1:"));
    return !!page;
  },{timeout:30000}).toBe(true);
  await page.locator(".lang select").selectOption("en-US");
  await expect(page.locator(".net-profile")).toBeVisible({timeout:20000});
  assert.notEqual(new URL(page.url()).port,"8770");
  return Math.round(clock()-start);
}
async function close(abrupt = false) {
  const tracked = inventory(child.pid);
  const done=once(child,"exit");
  if (abrupt) child.kill();
  else assert.equal(shell("(Get-Process -Id "+child.pid+").CloseMainWindow()"),"True");
  await Promise.race([done,delay(10000,undefined,{ref:false}).then(()=>{throw Error("Window did not exit")})]);
  await expect.poll(()=>shell("@(Get-Process -Id "+tracked.map(r=>r.ProcessId).join(",")+" -ErrorAction SilentlyContinue).Count"),{timeout:15000}).toBe("0");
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
  measures.ready_ms=await launch();
  measures.ready_working_set_bytes=bytes(inventory(child.pid));
  await expect(page.getByText("No tests recorded yet.")).toBeVisible();
  await page.screenshot({path:path.join(evidence,"desktop-first-run.png")});
  const second=spawnSync(exe,[],{env:clean,cwd:path.dirname(exe),timeout:5000});
  assert.equal(second.status,0);
  const requests=[];
  page.on("request",r=>requests.push([r.method(),new URL(r.url()).hostname]));
  const select=page.locator(".desktop-mode select");
  await select.selectOption("internet-once");
  await expect(page.locator(".net-primary")).toBeDisabled();
  await expect(page.locator(".net-launch")).toContainText("dns.google");
  await select.selectOption("lab");
  assert.equal(requests.filter(([m])=>m==="POST").length,0);
  const forbidden=await fetch(new URL("/api/dashboard/v1/network-history",page.url()));
  assert.equal(forbidden.status,403);
  await page.locator(".net-primary").click();
  await expect(page.locator(".net-verdict")).toBeVisible({timeout:125000});
  await expect(page.locator(".net-history option")).toHaveCount(1);
  const id=await page.locator(".net-history select").inputValue();
  const record=await page.evaluate(async id=>(await fetch("/api/dashboard/v1/network-run?id="+id,{headers:{"X-Dashboard-Client":"dashboard-v1"}})).json(),id);
  assert.equal(record.state,"completed");
  assert.equal(record.profile,"lab");
  assert.equal(record.assessment.root_cause,"unknown");
  assert.equal(record.evidence.target.status,200); assert.equal(record.evidence.control.status,200);
  await page.locator(".net-advice button").first().click();
  await expect(page.locator(".net-advice h4").first()).toBeVisible();
  const preview=await page.evaluate(async id=>(await fetch("/api/dashboard/v1/network-ai-preview?id="+id,{headers:{"X-Dashboard-Client":"dashboard-v1"}})).json(),id);
  assert.equal(preview.enabled,false); assert.equal(preview.configured,false);
  await page.locator(".net-verdict").screenshot({path:path.join(evidence,"desktop-assessment.png")});
  for(const lang of ["zh-CN","ja-JP","en-US"]){
    await page.locator(".lang select").selectOption(lang);
    await expect(page.locator("html")).toHaveAttribute("lang",lang);
    await expect(page.locator(".net-verdict")).toBeVisible();
  }
  assert.equal(requests.filter(([m])=>m==="POST").length,1);
  assert.ok(requests.every(([,h])=>h==="127.0.0.1"));
  const rows=inventory(child.pid);
  measures.processes_after_test=rows.length;
  measures.after_test_working_set_bytes=bytes(rows);
  measures.after_test_cpu_seconds=rows.reduce((s,r)=>s+(Number(r.UserModeTime)+Number(r.KernelModeTime))/1e7,0);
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
  measures.reopen_ms=await launch();
  await page.locator(".net-history select").selectOption(id);
  await expect(page.locator(".net-history select")).toHaveValue(id);
  await expect(page.locator(".net-verdict")).toBeVisible();
  await page.locator(".net-history select").selectOption(fixtureId);
  await page.getByRole("button",{name:"Review local checks"}).click();
  const advice=page.locator(".net-advice");
  await expect(advice).toContainText("K-HTTP@1#origin");
  await advice.getByLabel("Simulation scenario").selectOption("unavailable");
  await advice.getByRole("button",{name:"Run offline simulation"}).click();
  await expect(advice).toContainText("Model unavailable");
  await expect(advice).toContainText("K-HTTP@1#origin");
  await expect(page.locator(".net-verdict")).toBeVisible();
  await close(true);
  await launch();
  await expect(page.locator(".net-history select")).toHaveValue(fixtureId);
  await close();
  assert.ok(sentinel.listening);
  assert.deepEqual(await developerHistory(),before8770);
  measures.coexisting_lab_port = 8770;
  await fs.writeFile(path.join(evidence,"acceptance.json"),JSON.stringify(measures,null,2));
  console.log("DESKTOP_ACCEPTANCE "+JSON.stringify(measures));
} finally {
  if(child && child.exitCode===null) child.kill();
  if(development && development.exitCode===null) development.kill();
  sentinel.close();
  if(browser?.isConnected()) await browser.close();
}
