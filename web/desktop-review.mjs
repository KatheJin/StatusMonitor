// Exercise the built desktop UI without launching the client or a network server.
// All requests are intercepted. Only generated test records reach the renderer.
import { chromium, expect } from "@playwright/test";
import assert from "node:assert/strict";
import { spawn } from "node:child_process";
import { createInterface } from "node:readline";
import fs from "node:fs/promises";
import path from "node:path";
import { fileURLToPath } from "node:url";

const root = fileURLToPath(new URL("../", import.meta.url));
const dir = path.resolve(process.argv[2]);
await fs.mkdir(dir, { recursive: true });
const child = spawn(
  process.env.SM_FIXTURE_PYTHON || "python",
  ["-B", "-m", "scripts.quality_preview"],
  { cwd: root, windowsHide: true, stdio: ["pipe", "pipe", "inherit"] },
);
const lines = createInterface({ input: child.stdout })[Symbol.asyncIterator]();
const receive = async () => JSON.parse((await lines.next()).value);
let browser;
try {
  const [data, live] = await receive();
  const empty = { running: false };
  let state = "empty",
    language = "zh-CN";
  const errors = [],
    actions = [],
    network = [];
  browser = await chromium.launch({
    ...(process.env.SM_REVIEW_BROWSER
      ? { channel: process.env.SM_REVIEW_BROWSER }
      : {}),
    headless: true,
  });
  const page = await browser.newPage({
    viewport: { width: 1100, height: 795 },
    locale: "zh-CN",
    serviceWorkers: "block",
  });
  page.setDefaultTimeout(7000);
  page.on("pageerror", (e) => {
    errors.push(e.message);
    console.error(e.message);
  });
  await page.clock.setFixedTime(new Date((live.start + 60) * 1000));
  let shared, granted=false;
  const assistant = { connection:"off", phase:"idle", control:false, permit:0, available:true,
    builds:{running:"0.5.0", registered:null, serving:null, pathValid:false, stale:false} };
  await page.exposeFunction("fixtureNative", (s) => {
    const [, lang, id, action, ...rest] = s.split("|");
    if (action === "controlView") return { id, result: { enabled: false, external: false } };
    if (action === "assistantView") {
      assert.deepEqual(JSON.parse(rest.join("|")), {});
      return {id,result:{...assistant,shared:Number(granted)}};
    }
    if (!["info", "qualityTiming"].includes(action))
      actions.push({ lang, action, value: rest.join("|") });
    if (action === "assistantAnalyze") {
      assert(granted && shared);
      assert.deepEqual(JSON.parse(rest.join("|")), {language:lang,alias:shared.alias});
      return {id,result:{error:"not_connected"}};
    }
    if (action === "historyPreview") {
      const value = JSON.parse(rest.join("|"));
      assert.equal(value.minutes, 1440);
      shared = { alias:"s12345678", start:value.start, end:value.end, roles:value.roles,
        fields:["counts","latency","events","pairs"], compare:true, grain_s:1,
        expires:Math.floor(live.start + 60) + 86400 };
      return { id, result: { ticket:"offline", preview:shared } };
    }
    if (action === "historyEnable") {
      assert.equal(JSON.parse(rest.join("|")).ticket, "offline");
      granted = true;
      return { id, result:{ enabled:true, alias:shared.alias } };
    }
    if (action === "monitorStart") state = "running";
    if (action === "monitorStop") state = "quiet";
    return { id, result: {} };
  });
  await page.addInitScript(() => {
    const listeners = new Set();
    window.chrome ??= {};
    window.chrome.webview = {
      addEventListener: (_, f) => listeners.add(f),
      removeEventListener: (_, f) => listeners.delete(f),
      postMessage: async (s) => {
        const data = await window.fixtureNative(s);
        for (const f of listeners) f({ data });
      },
    };
  });
  let queue = Promise.resolve();
  const dist = path.join(root, "web/dist-desktop");
  await page.route("**/*", async (route) => {
    const r = route.request(),
      u = new URL(r.url());
    if (u.origin !== "http://127.0.0.1" || r.method() !== "GET") {
      network.push(u.origin);
      return route.abort();
    }
    const endpoint = u.pathname.replace("/api/dashboard/v1/network-", "");
    if (endpoint === "history")
      return route.fulfill({
        json: { items: [], shared: [], available_after: 0, language },
      });
    if (endpoint === "live")
      return route.fulfill({
        json:
          state === "empty"
            ? empty
            : state === "running"
              ? {
                  ...live,
                  running: true,
                  end: null,
                  state: "running",
                  incidents: 1,
                  duration: 20,
                  latest: live.start + 26,
                }
              : live,
      });
    if (endpoint === "series") {
      const key = u.searchParams.get("key"),
        current = data.sessions.find((s) => s.id === key) || data.current;
      return route.fulfill({
        json:
          state === "empty"
            ? { ...empty, sessions: [], size: 0 }
            : { ...data, current },
      });
    }
    if (endpoint === "quality") {
      const query = Object.fromEntries(u.searchParams.entries());
      for (const k of ["start", "end", "begin", "finish"])
        query[k] = Number(query[k]);
      query.single = query.single === "true";
      queue = queue.then(async () => {
        child.stdin.write(JSON.stringify(query) + "\n");
        return receive();
      });
      const reply = await queue;
      return route.fulfill({ json: reply });
    }
    if (
      u.pathname === "/" ||
      /^\/assets\/[\w.-]+\.(css|js)$/.test(u.pathname)
    ) {
      return route.fulfill({
        path: path.join(dist, u.pathname === "/" ? "desktop.html" : u.pathname),
      });
    }
    errors.push(u.pathname);
    return route.abort();
  });
  const button = (name) => page.getByRole("button", { name, exact: true });
  const device = await page.context().newCDPSession(page);
  const capture = async (name, scaled = false) => {
    await page.mouse.move(1, 1);
    await page.evaluate(() => document.fonts.ready);
    const overflow = await page.evaluate(() =>
      [...document.querySelectorAll("main,nav,.review,.home-body,.choices,.ask-bar,.ask-versions,.ask-actions")]
        .filter((e) => e.scrollWidth > e.clientWidth + 1)
        .map((e) => e.className),
    );
    assert.deepEqual(overflow, []);
    const output = path.join(dir, name + ".png");
    if (scaled) {
      const {data} = await device.send("Page.captureScreenshot", {format:"png", fromSurface:true});
      const contents = Buffer.from(data, "base64");
      assert.equal(contents.readUInt32BE(16), 1440);
      assert.equal(contents.readUInt32BE(20), 1080);
      await fs.writeFile(output, contents);
    } else await page.screenshot({ path: output });
  };
  const show = async () => {
    await page.goto("http://127.0.0.1/");
    await expect(page.locator(".home-header button.primary, .home-header button.stop")).toBeEnabled();
  };
  const traces = page.locator(".review .trace[data-role]");
  const history = page.locator(".series-options select").first();
  await show();
  await capture("01-home");
  await expect(page.locator(".home-panel")).not.toContainText(/回环|公网实测/);
  await expect(page.locator(".home-header")).not.toContainText(/ICMP|RTT|IPv4/);
  await expect(button("检测网络 1 分钟")).toBeEnabled();
  await expect(button("开始持续监测")).toBeEnabled();
  await button("自定义监测").click();
  await expect(page.locator(".home-panel select").first()).toHaveValue("0");
  await capture("02-confirm");
  const form=page.locator(".home-panel form");
  await expect(form.locator("button.primary")).toBeEnabled();
  await form.locator("select").first().selectOption("900");
  await expect(form.locator("button.primary")).toBeEnabled();
  await button("取消").click();
  await button("快速排查").click();
  await capture("03-quick");
  const cases = page.locator(".problems .choices button");
  await expect(cases).toHaveCount(6);
  for (let i = 0; i < 6; i++) {
    await cases.nth(i).click();
    await expect(page.locator(".answer")).toBeVisible();
  }
  for (const [i, val] of [
    [2, "website"],
    [3, "gateway"],
    [5, "proxy"],
  ]) {
    await cases.nth(i).click();
    await page.locator(".answer button").first().click();
    await expect(page.locator(".launcher select").first()).toHaveValue(val);
    await button("快速排查").click();
  }
  await cases.first().click();
  await page.locator(".answer button").first().click();
  await expect(page.locator(".home-panel form")).toBeVisible();
  await button("取消").click();
  assert.deepEqual(actions, []);
  await button("试用演示（不联网）").click();
  await expect(button("停止监测")).toBeVisible();
  assert.deepEqual(JSON.parse(actions[0].value).refs, []);
  await expect(traces).toHaveCount(3);
  await capture("04-running");
  await button("停止监测").click();
  await expect(button("开始持续监测")).toBeVisible();
  await expect(traces.nth(1)).toContainText("10 / 30");
  await expect(traces.nth(0)).toContainText("0 / 60");
  await expect(page.locator(".q-recap .q-diagnosis strong")).toContainText("连续 10 次");
  await expect(page.locator(".q-recap .trace[data-role=ref1] > span").first()).toHaveText("网络检测点 1");
  await capture("05-missed");
  const lane = page.locator("[data-role=ref1] svg").first();
  const rect = await lane.boundingBox();
  await page.mouse.move(rect.x + rect.width * 0.44, rect.y + 12);
  await expect(traces.nth(2)).toContainText("1 / 1");
  await page.mouse.down();
  await page.mouse.move(rect.x + rect.width * 0.76, rect.y + 12);
  await page.mouse.up();
  await expect(traces.nth(0)).toContainText("0 / 20");
  await expect(traces.nth(2)).toContainText("10 / 10");
  await expect(traces.nth(1)).not.toContainText(" ms");
  await capture("06-selection");
  await lane.focus();
  await page.keyboard.press("Home");
  await page.keyboard.press("Shift+ArrowRight");
  await expect(traces.nth(0)).toContainText("0 / 2");
  await page.keyboard.press("Escape");
  await button("查看完整报告与历史").click();
  await expect(traces).toHaveCount(3);
  const ask = button("让 AI 分析");
  await expect(ask).toBeInViewport();
  await expect(page.locator(".period button").first()).toHaveText("让 AI 分析");
  await expect(page.locator(".ev-duration")).toHaveValue("1440");
  assert(!actions.some(entry=>entry.action==="historyPreview" || entry.action==="historyEnable"));
  await capture("07-history");
  await ask.click();
  await expect(button("连接并分析")).toBeVisible();
  await expect(page.locator(".ask-bar")).not.toContainText("分析已完成");
  await page.locator(".ev-ask summary").click();
  const question = page.locator(".ev-ask textarea");
  await expect(question).toHaveValue(/s12345678/);
  const text = await question.inputValue();
  assert(text.includes("60 / 60 / 60") && text.includes("10 / 0 / 0"));
  assert(!text.includes("192.0.2.") && !text.includes("198.51.100."));
  await capture("07-ask-ai");
  await history.selectOption(data.sessions[1].id);
  await expect(traces.nth(1)).toContainText("0 / 30");
  await expect(question).toHaveCount(0);
  await expect(page.locator(".review")).not.toContainText("三路同步升高");
  await capture("08-peaks");
  await history.selectOption(data.sessions[4].id);
  await expect(traces.first()).toContainText("0 / 900");
  await page.locator(".highlights button").first().click();
  await expect(traces.first()).toContainText("0 / 60");
  await expect(traces.nth(2)).toContainText("202 ms");
  await expect(page.locator(".trace.head")).toContainText("分钟汇总");
  await capture("12-minute");
  await history.selectOption(data.sessions[3].id);
  await expect(traces.first()).toContainText("0 / 4320");
  const samples = button("逐样本 CSV（最多 1 小时）");
  await expect(samples).toBeDisabled();
  await button("最近 15 分钟").click();
  await expect(traces.first()).toContainText("0 / 900");
  await expect(samples).toBeEnabled();
  await button("最近 1 小时").click();
  await expect(traces.first()).toContainText("0 / 3600");
  await samples.click();
  assert.equal(actions.at(-1).action, "qualitySamples");
  const sent = JSON.parse(actions.at(-1).value);
  assert.equal(sent.end - sent.start, 3600);
  await page.getByText("自选时间、网络和高峰时段", { exact: true }).click();
  await page.locator("select[name=day]").selectOption("weekend");
  await button("最近 1 小时").click();
  await expect(page.locator("select[name=day]")).toHaveValue("all");
  await page.locator("select[name=day]").selectOption("weekday");
  await expect(page.getByRole("alert")).toContainText("尚未生效");
  await expect(button("图表报告")).toBeDisabled();
  await expect(ask).toHaveCount(0);
  await button("分析").click();
  await button("CSV").click();
  assert.equal(JSON.parse(actions.at(-1).value).day, "weekday");
  await button("图表报告").click();
  assert.equal(actions.at(-1).action, "qualityReport");
  await history.selectOption(data.sessions[2].id);
  await expect(traces.first()).toContainText("0 / 1200");
  await page.locator(".highlights button").first().click();
  await expect(traces.first()).toContainText("0 / 60");
  await button("完整会话").click();
  await expect(traces.first()).toContainText("0 / 1200");
  await button("快速排查").click();
  await cases.nth(4).click();
  await page.locator(".answer button").first().click();
  await expect(page.locator(".q-panel .review")).toHaveCount(2);
  await button("高级工具").click();
  await capture("09-tools");
  for (language of ["zh-CN", "ja-JP", "en-US"]) {
    await page.setViewportSize({ width: 680, height: 590 });
    await show();
    await expect(traces).toHaveCount(3);
    await capture("10-compact-" + language);
    await page.setViewportSize({ width: 1024, height: 720 });
    await capture("11-last-" + language);
  }
  assert.deepEqual(
    actions.map((x) => x.action),
    [
      "monitorStart",
      "monitorStop",
      "historyPreview",
      "historyEnable",
      "assistantAnalyze",
      "qualitySamples",
      "qualityCsv",
      "qualityReport",
    ],
  );
  const nav = page.locator("nav button");
  for (language of ["en-US", "ja-JP", "zh-CN"]) {
    for (const scale of [1.25, 1.5]) {
      const width = Math.floor(1440 / scale), height = Math.floor(1080 / scale);
      await device.send("Emulation.setDeviceMetricsOverride", {
        width, height, deviceScaleFactor: scale, mobile: false,
      });
      granted = false;
      state = "empty";
      assistant.connection = "off";
      assistant.control = false;
      assistant.builds = {running:"0.5.0", registered:null, serving:null, pathValid:false, stale:false};
      await show();
      assert.deepEqual(await page.evaluate(() => [innerWidth,innerHeight,devicePixelRatio]), [width,height,scale]);
      const suffix = language + "-" + scale * 100;
      await capture("home-" + suffix, true);
      state = "quiet";
      assistant.connection = "online";
      assistant.control = true;
      assistant.builds = {running:"0.5.0", registered:"0.5.0", serving:"0.5.0", pathValid:true, stale:false};
      await show();
      await expect(traces).toHaveCount(3);
      await capture("review-" + suffix, true);
      await nav.nth(2).click();
      await expect(history).toBeVisible();
      await capture("history-" + suffix, true);
      await nav.last().click();
      await expect(page.locator(".ask-versions")).toContainText("0.5.0");
      await expect(page.locator(".ask-bar")).toContainText(/5/);
      await capture("settings-" + suffix, true);
    }
  }
  assert.deepEqual(errors, []);
  assert.deepEqual(network, []);
  console.log(
    "Desktop review passed: synthetic data, no network, three locales, two long sessions, gated exports.",
  );
} finally {
  child.stdin.end();
  await browser?.close();
}
