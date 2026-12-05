import { test, expect } from "@playwright/test";
import { mkdtemp, writeFile, rm, readFile } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";
import { spawn, execFileSync } from "node:child_process";

test("isolated production reader: initial outage, stale, publish, investigation and refresh failure", async ({
  page,
}) => {
  test.setTimeout(65000);
  const root = await mkdtemp(path.join(tmpdir(), "sm-dashboard-browser-"));
  const python = process.env.DASHBOARD_TEST_PYTHON || "python";
  const cwd = path.resolve("..");
  const args = ["-m", "scripts.dashboard_live_fixture", root];
  const proc = spawn(python, [...args, "serve"], {
    cwd,
    stdio: "ignore",
    windowsHide: true,
  });
  const exited = new Promise<void>((resolve, reject) => {
    proc.once("exit", () => resolve());
    proc.once("error", reject);
  });
  const publish = (action: string) =>
    execFileSync(python, [...args, action], {
      cwd,
      timeout: 10000,
      windowsHide: true,
    });
  try {
    await expect
      .poll(async () => {
        try {
          return (await page.request.get("http://127.0.0.1:18766/")).status();
        } catch {
          return 0;
        }
      })
      .toBe(200);
    await page.clock.install();
    await page.goto("http://127.0.0.1:18766/");
    await page.locator(".lang select").selectOption("en-US");
    await expect(page.locator(".source-badge")).toHaveText("Production data");
    await expect(page.locator(".live-banner")).toContainText("unavailable");
    await expect(page.locator(".kpis")).toHaveCount(0);
    publish("old");
    await page.getByRole("button", { name: "Refresh", exact: true }).click();
    await expect(page.locator(".live-banner")).toContainText("Stale snapshot");
    await expect(page.locator(".kpis")).toContainText("4 / 5");
    const full = page.waitForResponse((res) => res.url().includes("/summary?"));
    await page.getByLabel("Time range").selectOption("all");
    const fullResponse = await full;
    expect(fullResponse.status()).toBe(200);
    const fullSummary = (await fullResponse.json()).data;
    expect(fullSummary.scope.start).toMatch(/\.123456\+00:00$/);
    expect(fullSummary.scope.end).toBe(fullSummary.scope.snapshot_at);
    expect(fullSummary.sampling.expected_slots).toBe(1440);
    const rolling = page.waitForResponse((res) => res.url().includes("/summary?"));
    await page.getByLabel("Time range").selectOption("h3");
    const rollingResponse = await rolling;
    expect(rollingResponse.status()).toBe(200);
    const rollingSummary = (await rollingResponse.json()).data;
    expect(rollingSummary.scope.start).toMatch(/\.123456\+00:00$/);
    expect(rollingSummary.scope.end).toBe(fullSummary.scope.end);
    expect(rollingSummary.sampling.expected_slots).toBe(180);
    publish("fresh");
    await page.clock.fastForward(61000);
    await expect(page.locator(".live-banner")).toContainText(
      "Current snapshot",
    );
    await page.getByLabel("Time range").selectOption("h3");
    await expect(page.locator(".kpis")).toContainText("4 / 5");
    if (process.env.DASHBOARD_SCREENSHOTS === "1") {
      await page.screenshot({
        style:
          ".source-badge::after { content: ' · Isolated synthetic acceptance'; }",
        path: path.join(
          cwd,
          "docs/images/dashboard/production-rehearsal-en.png",
        ),
      });
    }
    await page.getByRole("link", { name: "Host & network" }).click();
    await expect(page.locator(".chart-note")).toContainText(
      "Last actual observation",
    );
    await page.getByRole("link", { name: "AI diagnostics" }).click();
    const localMode = page.locator("select").filter({ has: page.locator("option[value='offline']") });
    await expect(localMode.locator("option")).toHaveCount(1);
    await expect(page.locator(".ai-history")).toHaveCount(0);
    await page.getByRole("button", { name: "Generate report" }).click();
    await expect(page.locator(".report-text")).toContainText(
      "Production monitoring snapshot",
    );
    for (const [lang, source] of [
      ["ja-JP", "本番監視スナップショット"],
      ["zh-CN", "正式监控快照"],
    ]) {
      await page.locator(".lang select").selectOption(lang);
      await expect(page.locator(".report-text")).toContainText(source);
    }
    const download = page.waitForEvent("download");
    await page.getByRole("button", { name: "导出 JSON", exact: true }).click();
    const report = JSON.parse(
      await readFile((await (await download).path())!, "utf8"),
    );
    expect(report.dashboard_source).toBe("production");
    expect(report.diagnostic_run.external_requests).toBe(0);
    publish("failure");
    await page.getByRole("button", { name: "刷新", exact: true }).click();
    await expect(page.locator(".live-banner")).toContainText(
      "最近一次发布失败",
    );
    await expect(page.locator(".source-badge")).toHaveText("正式监控数据");
  } finally {
    await writeFile(path.join(root, "stop"), "");
    await exited;
    await rm(root, { recursive: true, force: true });
  }
});
