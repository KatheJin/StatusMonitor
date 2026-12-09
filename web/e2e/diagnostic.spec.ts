import {test,expect} from "@playwright/test";
import { mkdtemp, writeFile, rm, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawn } from "node:child_process";
import {createHash} from "node:crypto";

test("selected production-shaped event requires exact consent; saved mock report renders offline",async({page})=>{
  test.setTimeout(65000);
  const root=await mkdtemp(path.join(tmpdir(),"sm-dashboard-browser-"));
  const cwd=path.resolve(".."), python=process.env.DASHBOARD_TEST_PYTHON||"python";
  const args=["-m","scripts.dashboard_live_fixture",root];
  const proc=spawn(python,[...args,"serve-ai"],{cwd,stdio:"ignore",windowsHide:true});
  const exit=new Promise(resolve=>proc.once("exit",resolve));
  try {
    const origin="http://127.0.0.1:18767";
    // The private Windows fixture verifies filesystem ACLs before binding its listener.
    await expect.poll(async()=>{try{return (await page.request.get(origin)).status()}catch{return 0}},{timeout:20000}).toBe(200);
    await page.route("**/*",r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
    await page.clock.install();
    await page.goto(origin+"/#diagnostics");
    await page.locator(".lang select").selectOption("en-US");
    const choice=page.getByLabel("Observed event",{exact:true});
    await expect(choice.locator("option[value='slow_success-3']")).toHaveCount(1);
    await choice.selectOption("slow_success-3");
    await page.getByRole("button",{name:"Preview transfer"}).click();
    const box=page.locator(".ai-preview");
    const digest=(await box.getByText(/Approval digest ·/).innerText()).split(" · ")[1];
    await expect(box.getByRole("button",{name:"Approve one request"})).toBeDisabled();
    await box.locator("summary").click();
    const wire=await box.locator("pre").innerText();
    expect(JSON.parse(wire).store).toBe(false);
    await expect(box).toContainText(createHash("sha256").update(wire).digest("hex"));
    await box.locator("summary").click();
    await box.getByRole("checkbox").check();
    if(process.env.DIAGNOSTIC_SCREENSHOT==="1"){
      await box.screenshot({path:path.join(cwd,"docs/images/dashboard/on-demand-approval.png"),
        style:".ai-preview h3::after { content: ' · Synthetic fixture'; }"});
    }
    const invoker=spawn(python,[...args,"mock-once","--ticket",digest],{cwd,stdio:"ignore",windowsHide:true});
    const completed=new Promise(resolve=>invoker.once("exit",resolve));
    await box.getByRole("button",{name:"Approve one request"}).click();
    expect(await completed).toBe(0);
    await page.locator(".ai-history button").click();
    const result=page.locator(".ai-history + section");
    await expect(result).toContainText("Simulated transport");
    await expect(result).toContainText("100 / 10");
    for(const lang of ["zh-CN","ja-JP","en-US"]){
      await page.locator(".lang select").selectOption(lang);
      await expect(result.locator(".report-text")).toContainText("K-HOST@1");
    }
    const download=page.waitForEvent("download");
    await result.getByRole("button",{name:"Export JSON"}).click();
    const report=JSON.parse(await readFile((await (await download).path())!,"utf8"));
    expect(report.result.requests).toBe(0);
    expect(report.result.run.real_llm_report).toBe(false);
    expect(report.result.diagnosis.differential.rows[0].first.status).toBe("untested");
    const handbook=result.locator("details").filter({has:page.locator("summary",{hasText:/runbook|knowledge/i})});
    await expect(handbook.first()).not.toHaveAttribute("open","");
    // Rotate the real synthetic snapshot, then trigger the same refresh used by the minute timer.
    await choice.selectOption("http_error-4");
    await page.getByRole("button",{name:"Preview transfer"}).click();
    await expect(box.getByRole("checkbox")).toBeVisible();
    const rotate=spawn(python,[...args,"fresh"],{cwd,stdio:"ignore",windowsHide:true});
    expect(await new Promise(resolve=>rotate.once("exit",resolve))).toBe(0);
    await page.clock.fastForward(61000);
    await expect(page.getByText("Snapshot or knowledge changed.",{exact:false})).toBeVisible();
    await expect(box).toHaveCount(0);
    await expect(result).toContainText(digest);
    // The independent journal also remains readable when the current generation is unavailable.
    await page.route("**/workspace",route=>route.fulfill({json:{version:"dashboard-v1",source:"production",
      as_of:null,data:{monitors:[],start:null,end:null,diagnostic_journal:true,bridge:{freshness:"unavailable"}}}}));
    await page.locator(".heading button.refresh").click();
    await expect(result).toContainText("Simulated transport");
    await expect(page.locator(".ai-history select")).toHaveValue(digest);
    // A simulated expired local receipt requires a fresh preview and cannot trigger dispatch.
    await page.route("**/ai-result?*",async route=>{
      const stored=await (await route.fetch()).json();
      await route.fulfill({json:{...stored,status:"expired",result:null}});
    });
    await page.locator(".ai-history button").click();
    await expect(result.getByRole("alert")).toContainText("review a fresh preview");
    await page.unroute("**/ai-result?*");
    await page.locator(".ai-history button").click();
    await expect(result.locator(".report-text")).toBeVisible();
    if(process.env.DIAGNOSTIC_SCREENSHOT==="1"){
      await page.setViewportSize({width:1440,height:1080});
      await result.locator(".report-text").evaluate(el=>el.scrollIntoView({block:"start"}));
      await page.screenshot({path:path.join(cwd,"docs/images/dashboard/on-demand-report.png"),
        style:".source-badge::after { content: ' · Synthetic fixture'; }"});
    }
  }finally{
    await writeFile(path.join(root,"stop"),"");
    await exit;
    await rm(root,{recursive:true,force:true});
  }
});
