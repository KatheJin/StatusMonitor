import {expect,test} from "@playwright/test";
import {execFileSync,spawn} from "node:child_process";
import {mkdtemp,rm,writeFile} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";
import {createHash} from "node:crypto";

test("approve one exact network plan and read its simulated receipt in three languages",async({page})=>{
  test.setTimeout(65000);
  const root=await mkdtemp(path.join(tmpdir(),"sm-network-byok-"));
  const cwd=path.resolve(".."), origin="http://127.0.0.1:18772";
  const assets=process.env.NETWORK_PRODUCT_TEST_ASSETS||path.resolve("dist-network");
  const python=process.env.DASHBOARD_TEST_PYTHON||"python";
  const proc=spawn(python,["-c","import runpy,sys;sys.path.insert(0,'tests');runpy.run_path('tests/network_product_browser.py',run_name='__main__')",root,assets],{cwd,windowsHide:true});
  const done=new Promise(resolve=>proc.once("exit",resolve));
  let writes=0;
  try{
    await expect.poll(async()=>{try{return (await page.request.get(origin)).status()}catch{return 0}},{timeout:30000}).toBe(200);
    await page.route("**/*",r=>new URL(r.request().url()).origin===origin?r.continue():r.abort());
    page.on("request",r=>{if(r.method()==="POST")writes++;});
    await page.goto(origin);
    await page.locator(".lang select").selectOption("en-US");
    const panel=page.locator(".net-product");
    await panel.getByRole("button",{name:"Preview one request"}).click();
    await expect(panel).toContainText("dashboard.network_sender configure");
    await expect(panel.getByRole("checkbox")).toHaveCount(0);
    await writeFile(path.join(root,"fixture-configured"),"synthetic");
    await panel.getByRole("button",{name:"Preview one request"}).click();
    const review=panel.getByText(/Inspect exact request body/);
    await review.click();
    const wire=await panel.locator("pre").innerText();
    expect(JSON.parse(wire).store).toBe(false);
    await expect(panel).toContainText(createHash("sha256").update(wire).digest("hex"));
    expect(wire).not.toContain("dns.google");
    await review.click();
    const send=panel.getByRole("button",{name:"Authorize and send once"});
    await expect(send).toBeDisabled();
    await panel.getByRole("checkbox").check();
    await panel.getByLabel("Model",{exact:true}).selectOption({index:1});
    await expect(send).toHaveCount(0);
    await panel.getByLabel("Model",{exact:true}).selectOption({index:0});
    await panel.getByRole("button",{name:"Preview one request"}).click();
    await expect(send).toBeDisabled();
    expect(writes).toBe(0);
    await panel.getByRole("checkbox").check();
    await send.click();
    await expect(panel).toContainText("Simulated transport",{timeout:15000});
    await expect(panel).toContainText("Partially accepted");
    await expect(panel).toContainText("150 / 18");
    await expect(send).toHaveCount(0);
    await page.locator(".lang select").selectOption("ja-JP");
    await expect(panel).toContainText("一部の提案を採用");
    await page.locator(".lang select").selectOption("zh-CN");
    await expect(panel).toContainText("根因仍未知");
    if(process.env.NETWORK_PRODUCT_SCREENSHOT)await panel.screenshot({path:process.env.NETWORK_PRODUCT_SCREENSHOT});
    await page.reload();
    await panel.getByRole("button",{name:"预览单次请求"}).click();
    await expect(panel).toContainText("模拟传输");
    expect(writes).toBe(1);
  }finally{
    if(proc.exitCode===null && proc.pid){
      if(process.platform==="win32")execFileSync("taskkill",["/PID",String(proc.pid),"/T","/F"],{stdio:"ignore"});
      else proc.kill();
    }
    await done;
    await rm(root,{recursive:true,force:true,maxRetries:4,retryDelay:300});
  }
});
