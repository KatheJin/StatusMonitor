import { test, expect, type Page } from "@playwright/test";
import { mkdir, readFile } from "node:fs/promises";
import path from "node:path";

async function english(page: Page) {
  await page.goto("/");
  await page.locator(".donut").waitFor();
  await page.locator(".lang select").selectOption("en-US");
}
async function capture(page: Page, name: string) {
  if (process.env.DASHBOARD_SCREENSHOTS !== "1") return;
  await expect(page.locator(".source-badge")).toContainText(
    /演示数据|デモデータ|Demo data/,
  );
  await page.evaluate(() => document.fonts.ready);
  const dir = path.resolve("../docs/images/dashboard");
  await mkdir(dir, { recursive: true });
  await page.screenshot({
    path: path.join(dir, name + ".png"),
    animations: "disabled",
  });
}
test("seven pages, read-only controls, revisions and a truly empty monitor", async ({
  page,
}) => {
  await english(page);
  await expect(page.locator(".kpis")).toContainText("92.9%");
  await expect(page.locator(".kpis")).toContainText("52 / 56");
  await capture(page, "overview-en");
  await page.getByRole("link", { name: "Monitors", exact: true }).click();
  await expect(
    page.getByRole("button", { name: "Run check", exact: true }),
  ).toBeDisabled();
  await expect(page.getByRole("table")).toContainText("503");
  await page.getByLabel("Monitor", { exact: true }).selectOption("3");
  await expect(page.locator(".table-wrap + .empty")).toBeVisible();
  await page.getByRole("link", { name: "Overview", exact: true }).click();
  await expect(page.locator(".kpis")).toContainText("—");
  await page.getByLabel("Monitor", { exact: true }).selectOption("1");
  await page.getByLabel("Revision", { exact: true }).selectOption("1");
  await expect(page.locator(".no-chart")).toBeVisible();
  await page.getByRole("link", { name: "Settings", exact: true }).click();
  await expect(page.locator("main")).toContainText(
    "Path archives retain up to seven days or 50,000 attempts.",
  );
});
test("host history, unconfigured observer, paired probe and empty knowledge search", async ({
  page,
}) => {
  await english(page);
  await page.getByRole("link", { name: "Host & network" }).click();
  await expect(page.locator("main")).toContainText("No path archive");
  await page
    .locator(".series-picker select")
    .selectOption("disk-total/write_latency");
  await expect(page.locator(".plot-foot")).toContainText("ms/op");
  await page.getByLabel("Monitor", { exact: true }).selectOption("2");
  await expect(page.locator(".attempt")).toHaveCount(2);
  await expect(page.locator(".attempt").first()).toContainText("DNS lookup");
  await expect(page.locator(".attempt").first()).toContainText("— ms");
  await page.getByRole("link", { name: "Knowledge base", exact: true }).click();
  await page.getByRole("textbox").fill("K-TRANSPORT");
  await expect(page.locator(".book").first()).toContainText("K-TRANSPORT");
  await page.getByRole("textbox").fill("zzznomatchzzz");
  await expect(page.locator("main")).toContainText("No matching knowledge");
});
test("range, event evidence, multilingual local RAG and downloads", async ({
  page,
}) => {
  await english(page);
  await page.getByRole("link", { name: "Anomalies & incidents" }).click();
  // The score history has its own pager and can render before the timeline.
  const timeline = page.locator("section.panel").filter({
    has: page.getByRole("heading", { name: "Anomaly timeline", exact: true }),
  });
  const previous = timeline.getByRole("button", { name: "Previous", exact: true });
  await expect(previous).toBeDisabled();
  const anchor = timeline.locator(".event-toggle code").first();
  const initial = await anchor.innerText();
  await timeline.getByRole("button", { name: "Next", exact: true }).click();
  await expect(previous).toBeEnabled();
  await expect(anchor).not.toHaveText(initial);
  await page.getByLabel("Time range").selectOption("custom");
  await page.getByLabel("Start UTC").fill("2026-12-04T11:47");
  await page.getByLabel("End UTC").fill("2026-12-04T11:48");
  await page.getByRole("button", { name: "Apply", exact: true }).click();
  await page
    .locator(".event-toggle")
    .filter({ hasText: "Slow HTTP response" })
    .click();
  await expect(page.locator(".event-detail")).toContainText(
    "Supporting evidence",
  );
  await page.getByRole("link", { name: "AI diagnostics" }).click();
  await expect(page.locator("main")).toContainText("Not run");
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.locator(".report-text")).toContainText("K-HOST");
  await page.locator(".diagnose-controls select").selectOption("mock");
  await page.getByRole("button", { name: "Generate report" }).click();
  await expect(page.locator("main .panel .violet")).toHaveText(
    "Local RAG mock",
  );
  await page.locator(".lang select").selectOption("ja-JP");
  await expect(page.locator(".report-text")).toContainText("反証");
  await capture(page, "diagnostics-ja");
  await page.locator(".lang select").selectOption("zh-CN");
  await expect(page.locator(".report-text")).toContainText("反向证据");
  for (const fmt of ["JSON", "Markdown"]) {
    const download = page.waitForEvent("download");
    await page
      .getByRole("button", { name: "导出 " + fmt, exact: true })
      .click();
    const local = await (await download).path();
    const raw = await readFile(local!, "utf8");
    if (fmt === "JSON") {
      const r = JSON.parse(raw);
      expect(r.version).toBe("monitor-report-v1");
      expect(r.diagnostic_run.external_requests).toBe(0);
      expect(r.diagnostic_run.real_llm_report).toBe(false);
    } else expect(raw).toContain("反向证据");
  }
});
test("responsive navigation, request failure and retry", async ({ page }) => {
  await page.setViewportSize({ width: 390, height: 844 });
  await page.route("**/api/dashboard/v1/summary?**", (r) =>
    r.fulfill({ status: 503, body: "{}" }),
  );
  await page.goto("/");
  await expect(page.getByRole("alert")).toContainText("无法读取数据");
  await page.unroute("**/api/dashboard/v1/summary?**");
  await page.getByRole("button", { name: "重试", exact: true }).click();
  await expect(page.locator(".donut")).toBeVisible();
  await capture(page, "overview-mobile-zh");
  expect(
    await page.evaluate(() => document.documentElement.scrollWidth),
  ).toBeLessThanOrEqual(390);
  await page.getByRole("button", { name: "导航", exact: true }).click();
  await page.getByRole("link", { name: "设置", exact: true }).click();
  await expect(page.getByRole("heading", { level: 1 })).toHaveText("设置");
});
