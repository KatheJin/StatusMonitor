import {test, expect} from "@playwright/test";
import {spawn,execFileSync} from "node:child_process";
import {mkdtemp,rm} from "node:fs/promises";
import {tmpdir} from "node:os";
import path from "node:path";

test("a saved synthetic event explains the failed endpoint and compares the healthy control to prior history", async ({page})=>{
  test.setTimeout(75000);
  const root = await mkdtemp(path.join(tmpdir(),"sm-network-assessment-"));
  const state = path.join(root,"synthetic");
  const python = process.env.DASHBOARD_TEST_PYTHON || "python";
  const repo = path.resolve("..");
  const url = "http://127.0.0.1:18771/";
  const study = process.env.DASHBOARD_TEST_REFERENCE_STUDY;
  execFileSync(python,["-c","import runpy,sys; runpy.run_path('tests/test_network_assessment.py')['seed'](sys.argv[1])",state],
    {cwd:repo,windowsHide:true});
  const proc = spawn(python,["-m","dashboard","--port","18771","--network-mode","lab","--network-state",state,
    ...(study ? ["--network-study", study] : [])],
    {cwd:process.env.DASHBOARD_TEST_ISOLATED_ROOT || repo,windowsHide:true,stdio:"ignore"});
  const finished = new Promise<void>(resolve=>proc.once("exit",()=>resolve()));
  let submissions = 0;
  const offOrigin: string[] = [];
  await page.route("**/*", route => {
    const origin = new URL(route.request().url()).origin;
    if (origin === new URL(url).origin) return route.continue();
    offOrigin.push(origin);
    return route.abort();
  });
  page.on("request",r=>{if(r.method()==="POST")submissions++;});
  try {
    await expect.poll(async()=>{try{return (await page.request.get(url)).status();} catch{return 0;}},{timeout:25000}).toBe(200);
    await page.goto(url);
    await page.locator(".lang select").selectOption("zh-CN");
    const panel = page.locator(".net-assessment");
    await expect(panel).toContainText("合成验收样本");
    await expect(panel).toContainText("对端返回 HTTP 错误状态");
    await expect(panel).toContainText("本次请求超过同条件历史延迟阈值");
    await expect(panel.locator(".net-series")).toContainText("115 ms");
    await panel.scrollIntoViewIfNeeded();
    if(process.env.ASSESSMENT_SCREENSHOT) {
      await page.evaluate(()=>document.fonts.ready);
      await panel.screenshot({path:process.env.ASSESSMENT_SCREENSHOT});
    }
    await panel.locator("summary").click();
    await expect(panel).toContainText("限制此解释的对照观测");
    await expect(panel).toContainText("503 HTTP");
    await page.locator(".lang select").selectOption("ja-JP");
    await expect(panel).toContainText("接続先が HTTP エラーを応答");
    await page.locator(".lang select").selectOption("en-US");
    await expect(panel).toContainText("HTTP responder returned an error");
    await page.reload();
    await expect(panel).toContainText("Comparable samples");
    if (study) await test.step("review the same local receipt with and without its measured reference", async () => {
      const verdict = panel.locator(".net-verdict");
      const originalVerdict = await verdict.innerText();
      const reference = page.locator(".net-reference");
      await reference.locator("summary").click();
      const record = reference.getByLabel("Trial record");
      const include = reference.getByRole("checkbox", {name:"Include the reference for this ticket"});
      const sides = reference.locator(".ref-pair > div");
      for (const [index, local, paired] of [
        ["0", "200", "Both paths were reachable in this interval"],
        ["2", "503", "Both paths received the same HTTP error"],
        ["4", "no HTTP status was obtained", "The reference received an HTTP response during the local TCP failure"],
        ["5", "200", "A receipt is missing"],
      ]) {
        await record.selectOption(index);
        await expect(include).not.toBeChecked();
        await expect(sides).toHaveCount(1);
        await expect(sides.first()).toContainText(local);
        const localEvidence = await sides.first().innerText();
        await include.check();
        await expect(sides.nth(1)).toContainText(paired);
        await expect(sides.first()).toHaveText(localEvidence, {useInnerText:true});
        await expect(sides.nth(1)).toContainText("The cause remains undetermined.");
        await expect(verdict).toHaveText(originalVerdict, {useInnerText:true});
      }
      await record.selectOption("4");
      await include.check();
      await page.locator(".lang select").selectOption("ja-JP");
      await expect(sides.nth(1)).toContainText("障害箇所は未特定");
      await page.locator(".lang select").selectOption("zh-CN");
      await expect(sides.nth(1)).toContainText("具体在哪一跳失败仍未知");
      const history = page.locator(".net-history select");
      const newest = await history.inputValue();
      await history.selectOption({index:1});
      await expect(panel).not.toContainText("对端返回 HTTP 错误状态");
      await expect(sides.nth(1)).toContainText("具体在哪一跳失败仍未知");
      await history.selectOption(newest);
      await page.locator(".lang select").selectOption("en-US");
      await page.reload();
      await expect(verdict).toHaveText(originalVerdict, {useInnerText:true});
    });
    expect(submissions).toBe(0);
    const product=page.locator(".net-product");
    await product.getByRole("button",{name:"Preview one request"}).click();
    await expect(product).toContainText("Preview only in this workspace");
    await expect(product.getByRole("checkbox")).toHaveCount(0);
    expect(submissions).toBe(0);
    const advice=page.locator(".net-advice");
    await advice.getByRole("button",{name:"Review local checks"}).click();
    await expect(advice).toContainText("K-HTTP@1#origin");
    await advice.getByText(/Inspect redacted request body/).click();
    await expect(advice.locator("pre")).toContainText("network-advice-v1");
    await expect(advice.locator("pre")).not.toContainText("dns.google");
    await advice.getByText(/Inspect redacted request body/).click();
    await advice.getByLabel("Simulation scenario").selectOption("mixed");
    await advice.getByRole("button",{name:"Run offline simulation"}).click();
    await expect(advice).toContainText("Some suggestions accepted");
    await expect(advice).toContainText("Supporting evidence cited as counterevidence");
    expect(submissions).toBe(1);
    await page.locator(".lang select").selectOption("ja-JP");
    await expect(advice).toContainText("一部を採用");
    await page.locator(".lang select").selectOption("zh-CN");
    await expect(advice).toContainText("部分建议通过");
    if(process.env.NETWORK_ADVICE_SCREENSHOT){
      await page.evaluate(()=>document.fonts.ready);
      await advice.screenshot({path:process.env.NETWORK_ADVICE_SCREENSHOT});
    }
    expect(submissions).toBe(1);
    await advice.getByLabel("模拟情形").selectOption("unavailable");
    await advice.getByRole("button",{name:"运行离线模拟"}).click();
    await expect(advice.getByRole("heading",{name:"模拟 AI 分析 · 模型不可用"})).toBeVisible();
    await expect(panel).toContainText("对端返回 HTTP 错误状态");
    await advice.getByLabel("预览配置").selectOption("ollama");
    await expect(advice).toContainText("operator-local");
    await page.reload();
    await expect(advice.getByRole("button",{name:"查看本地排障建议"})).toBeVisible();
    expect(submissions).toBe(2);
  } finally {
    if (proc.exitCode===null && proc.pid) {
      if(process.platform==="win32")execFileSync("taskkill",["/PID",String(proc.pid),"/T","/F"],{stdio:"ignore"});
      else proc.kill();
    }
    await finished;
    await rm(root,{recursive:true,force:true,maxRetries:4,retryDelay:300});
  }
  expect(offOrigin).toEqual([]);
});
