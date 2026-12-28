// Run from web/ with an existing local Chromium binary. No server, real observations or native bridge.
import assert from "node:assert/strict";
import { build } from "vite";
import { chromium } from "playwright";

const [exe] = process.argv.slice(2);
assert(exe, "Pass a local Chromium executable");
const bundled = await build({
  configFile: false, logLevel: "error",
  plugins: [{
    name: "offline-live",
    resolveId(id) {
      if (id === "test-entry") return process.cwd() + "/offline-live.tsx";
    },
    load(id) {
      if (id.endsWith("/offline-live.tsx")) return [
        'import React from "react"; import {createRoot} from "react-dom/client";',
        'import {QualityHome} from "./src/Quality";',
        'createRoot(document.body).render(<QualityHome lang={window.fixture.lang} history={()=>{}}/>);',
      ].join("\n");
    },
  }],
  build: {write: false, rollupOptions: {input: "test-entry", output: {format: "iife", codeSplitting: false}}},
});
const script = bundled.output.find(f => f.type === "chunk").code;
const browser = await chromium.launch({
  executablePath: exe, headless: true,
  args: ["--disable-background-networking", "--disable-sync", "--no-first-run"],
});
try {
  for (const lang of ["zh-CN", "ja-JP", "en-US"]) {
    const failures = [];
    const page = await browser.newPage({locale: lang, timezoneId: "Asia/Tokyo", offline: true});
    page.on("pageerror", error => failures.push(error.name));
    await page.route("**/*", route => {
      failures.push("Unexpected resource");
      return route.abort();
    });
    page.setDefaultTimeout(12000);
    await page.evaluate(lang => {
      const state = window.fixture = {lang, mode: "normal", live: 0, reports: 0, rejected: 0};
      const bridge = new EventTarget();
      state.commands = [];
      Object.defineProperty(window.chrome, "webview", {value: Object.assign(bridge, {
        postMessage(message) {
          const [prefix, language, id, ...args] = message.split("|");
          state.commands.push([state.mode, prefix, language, ...args]);
          if (args[0] === "monitorStop") state.mode = "empty";
          bridge.dispatchEvent(new MessageEvent("message", {data: {id, result: {}}}));
        },
      })});
      const start = Date.now() / 1000 - 100;
      const roles = ["gateway", "ref1", "ref2"];
      const entries = fn => Object.fromEntries(roles.map(name => [name, fn()]));
      window.fetch = async (url, options) => {
        const now = Date.now() / 1000;
        if (options.method !== "GET") throw Error("Unexpected mutation");
        if (url === "/api/dashboard/v1/network-live") {
          state.live++;
          if (state.mode === "fail-live") return new Response(null, {status: 503});
          if (state.mode === "empty") return Response.json({running: false});
          return Response.json({
            running: true, key: "1".repeat(32), start, state: "running",
            label: "Fixture", scope: "quality", recentCoverage: 1, incidents: 0, duration: 0,
            samples: entries(() => [now, "reply", 12, 10, false]),
          });
        }
        if (!url.startsWith("/api/dashboard/v1/network-quality?")) throw Error("Unexpected endpoint");
        if (state.mode === "fail-report") {
          state.rejected++;
          return new Response(null, {status: 409});
        }
        state.reports++;
        const lane = {expected: 1, valid: 1, reply: 1, timeout: 0, unreachable: 0,
          missing: 0, unavailable: 0, spikes: 0};
        return Response.json({
          start, end: now, step: 1, inactive: [], config: {refs: ["one", "two"], custom: ""},
          series: [{at: now - 1, until: now, source: "raw", lanes: entries(() => lane), peak: entries(() => 12)}],
          diagnosis: {[lang]: ["Fixture " + state.reports]},
          findings: {loss: {runs: {}, longest: {}, unknown: 0}, peak: null, syncPeak: null, simultaneous: 0},
        });
      };
    }, lang);
    await page.addScriptTag({content: script});
    const set = mode => page.evaluate(mode => { window.fixture.mode = mode; }, mode);
    const diagnosis = page.locator(".q-diagnosis");
    const header = page.locator(".home-header p");
    await diagnosis.waitFor();
    const signal = page.locator(".signal-state");
    const active = await signal.innerText();
    const current = await header.innerText();
    const before = await diagnosis.innerText();
    const timeline = page.locator(".q-recap .review");
    const readings = page.locator(".live-readings");
    await timeline.waitFor();
    assert.match(await readings.innerText(), /12 ms/);
    await set("fail-report");
    await page.locator(".q-recap [role=status]").waitFor();
    const staleReport = await diagnosis.count();
    assert.ok(await page.evaluate(() => window.fixture.rejected > 0));
    assert.equal(await timeline.count(), 0);
    assert.equal(await signal.innerText(), active);
    assert.equal(await header.innerText(), current);
    assert.match(await readings.innerText(), /12 ms/);
    assert.equal(await page.locator("[role=alert]").count(), 0);
    await set("normal");
    await page.waitForFunction(old => {
      const next = document.querySelector(".q-diagnosis");
      return next && next.innerText !== old;
    }, before);
    await set("fail-live");
    await page.locator("[role=alert]").waitFor();
    const during = {
      status: await signal.innerText(),
      staleReport, staleHeadline: (await header.innerText()) === current,
      explanation: await header.innerText(),
      readings: await readings.count(),
      summaries: await page.locator(".q-recap").count(),
      recap: await diagnosis.count(),
      canStop: await page.locator("button.stop").isEnabled(),
    };
    const cycle = await page.evaluate(() => window.fixture.live);
    await set("normal");
    await page.waitForFunction(i => window.fixture.live > i, cycle);
    await diagnosis.waitFor();
    const recovered = {
      alerts: await page.locator("[role=alert]").count(),
      normal: (await header.innerText()) === current && (await signal.innerText()) === active,
    };
    // A second outage exercises a real click while the last successful read was active.
    await set("fail-live");
    await page.locator("[role=alert]").waitFor();
    await page.locator("button.stop").click();
    await page.locator(".welcome").waitFor();
    const commands = await page.evaluate(() => window.fixture.commands);
    console.log(JSON.stringify({lang, during, recovered, commands, failures}));
    assert.deepEqual(commands, [["fail-live", "native", lang, "monitorStop", ""]]);
    assert.equal(await page.locator(".q-recap, button.stop, [role=alert]").count(), 0);
    const explanation = {
      "zh-CN": "暂时无法显示当前读数。",
      "ja-JP": "現在の測定値を表示できません。",
      "en-US": "Current readings are unavailable.",
    };
    const unknown = {"zh-CN": "未知", "ja-JP": "不明", "en-US": "Unknown"};
    assert.deepEqual(during, {
      status: unknown[lang], explanation: explanation[lang], staleReport: 0, staleHeadline: false,
      readings: 0, summaries: 0, recap: 0, canStop: true,
    });
    assert.deepEqual(recovered, {alerts: 0, normal: true});
    assert.equal(await diagnosis.count(), 0);
    assert.equal(await page.locator(".live-readings").count(), 0);
    assert.deepEqual(failures, []);
    await page.close();
  }
} finally {
  await browser.close();
}
