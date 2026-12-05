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
    await expect.poll(async()=>{try{return (await page.request.get(origin)).status()}catch{return 0}}).toBe(200);
    await page.route("**/*",r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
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
