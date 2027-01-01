// Run from web/ with an existing local Chromium binary. No server, real observations or native bridge.
import assert from "node:assert/strict";
import { build } from "vite";
import { chromium } from "playwright";

async function checkFirstRead(page, lang, unknown, active) {
  const stop = page.locator(".home-header button.stop");
  const signal = page.locator(".signal-state");
  const retry = page.locator("[role=alert] button");
  const welcome = page.locator(".welcome");
  const submit = page.locator("form button.primary");
  const remount = async () => {
    await page.locator(".q-history-link").click();
    await page.locator(".home-panel").waitFor({state: "detached"});
    await page.evaluate(() => window.fixture.home());
  };
  const configure = async () => {
    await welcome.waitFor();
    await page.locator(".q-custom").click();
    assert.equal(await page.locator("form select").first().inputValue(), "0");
    const before = await commands();
    await page.locator("form input").first().press("Enter");
    assert.deepEqual(await commands(), before);
    await submit.click();
  };
  const patch = changes => page.evaluate(changes => { Object.assign(window.fixture, changes); }, changes);
  const commands = () => page.evaluate(() => window.fixture.commands.map(c => c[3]));
  const reads = () => page.evaluate(() => window.fixture.live);
  const nextRead = n => page.waitForFunction(n => window.fixture.live > n, n);
  const checkUnknown = async () => {
    await retry.waitFor();
    assert.equal(await signal.innerText(), unknown);
    assert.equal(await stop.count(), 1);
    assert.equal(await page.locator(".live-readings, .q-recap, .welcome, .home-header .primary, form").count(), 0);
    assert.ok(await stop.isEnabled());
  };

  // Start with a fresh component that has only seen idle, independent of the earlier outage.
  await remount();
  await patch({commands: [], afterStop: "empty"});
  await configure();
  await checkUnknown();
  await nextRead(await reads()); // Automatic retry.
  await checkUnknown();
  const count = await reads();
  await retry.click();
  await nextRead(count);
  await checkUnknown();
  assert.deepEqual(await commands(), ["monitorStart"]);
  await patch({mode: "normal", rtt: 37});
  await retry.click();
  await page.locator(".live-readings").waitFor();
  assert.match(await page.locator(".live-readings").innerText(), /37 ms/);
  assert.equal(await signal.innerText(), active);
  assert.equal(await retry.count(), 0);
  await stop.click();
  await welcome.waitFor();
  assert.deepEqual(await commands(), ["monitorStart", "monitorStop"]);

  // Stop directly during a first-read outage, with no navigation or prior running read.
  await patch({commands: [], afterStop: "fail-live"});
  await configure();
  await checkUnknown();
  const beforeStop = await reads();
  await stop.click();
  await nextRead(beforeStop);
  assert.deepEqual(await commands(), ["monitorStart", "monitorStop"]);
  assert.equal(await signal.innerText(), unknown);
  assert.ok(await stop.isDisabled());
  const requested = {"zh-CN":"已请求停止", "ja-JP":"停止要求済み", "en-US":"Stop requested"};
  assert.ok((await stop.innerText()).includes(requested[lang]));
  await patch({mode: "empty"});
  await retry.click();
  await welcome.waitFor();

  // A refused start keeps the form and waits for a new click. A new start survives remount.
  await patch({commands: [], rejectStart: true});
  await configure();
  await page.locator("[role=alert]").waitFor();
  assert.equal(await stop.count(), 0);
  assert.ok(await submit.isEnabled());
  assert.deepEqual(await commands(), ["monitorStart"]);
  await patch({rejectStart: false, afterStop: "fail-live"});
  await submit.click();
  await checkUnknown();
  await remount();
  await checkUnknown();

  // Reject the first Stop, then hold its explicit retry to test keyboard and double activation.
  await patch({rejectStop: true});
  await stop.press("Enter");
  const failed = {"zh-CN":"停止请求失败", "ja-JP":"停止要求に失敗", "en-US":"Stop request failed"};
  await page.getByRole("alert").filter({hasText: failed[lang]}).waitFor();
  await checkUnknown();
  assert.deepEqual(await commands(), ["monitorStart", "monitorStart", "monitorStop"]);
  await patch({rejectStop: false, holdStop: true});
  await stop.press("Space");
  await page.waitForFunction(() => !!window.fixture.acknowledge);
  assert.ok(await stop.isDisabled());
  await stop.evaluate(button => button.click());
  const beforeAck = await reads();
  await page.evaluate(() => window.fixture.acknowledge());
  await nextRead(beforeAck);
  assert.equal(await signal.innerText(), unknown);
  assert.ok(await stop.isDisabled());
  assert.equal(await page.locator(".welcome, .live-readings, .q-recap, .home-header .primary").count(), 0);
  assert.ok(!(await page.getByRole("alert").innerText()).includes(failed[lang]));
  assert.deepEqual(await commands(), ["monitorStart", "monitorStart", "monitorStop", "monitorStop"]);
  await patch({mode: "empty", holdStop: false});
  await retry.click();
  await welcome.waitFor();
  assert.ok(await page.locator(".home-header button.primary").isEnabled());

  // A pre-Stop read may finish after the new idle snapshot, even if aborted.
  await patch({commands: [], holdRead: true, afterStop: "empty"});
  await configure();
  await page.waitForFunction(() => !!window.fixture.releaseRead);
  await stop.waitFor();
  assert.equal(await signal.innerText(), unknown);
  await stop.click();
  await welcome.waitFor();
  assert.ok(await page.evaluate(() => window.fixture.releaseRead()));
  await page.evaluate(() => new Promise(resolve => requestAnimationFrame(() => requestAnimationFrame(resolve))));
  assert.equal(await stop.count(), 0);
  assert.ok(await welcome.isVisible());
  assert.deepEqual(await commands(), ["monitorStart", "monitorStop"]);
  for (const [selector,seconds] of [[".q-quick",60],[".q-ongoing",0]]) {
    await patch({commands:[],afterStop:"empty"});
    await page.locator(selector).click();
    await checkUnknown();
    const args=await page.evaluate(()=>JSON.parse(window.fixture.commands[0][4]));
    assert.deepEqual(args,{scope:"quality",refs:["1.1.1.1","8.8.8.8"],custom:"",site:"",label:"",
      https:false,hostStep:5,seconds,cadence:2,budget:7200,consent:true});
    await stop.click();
    await welcome.waitFor();
    assert.deepEqual(await commands(),["monitorStart","monitorStop"]);
  }
  console.log(lang, "first-read 503, automatic/manual retries, recovery, remount, failed actions, keyboard Stop and late response passed");
}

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
        'const root = createRoot(document.body);',
        'window.fixture.home = () => root.render(<QualityHome lang={window.fixture.lang} history={()=>root.render(null)}/>);',
        'window.fixture.home();',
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
          const reply = result => bridge.dispatchEvent(new MessageEvent("message", {data: {id, result}}));
          if (prefix !== "native" || language !== lang) throw Error("Unexpected bridge envelope");
          if (args[0] === "monitorStart") {
            const options = JSON.parse(args[1]);
            if (![0,60].includes(options.seconds) || options.consent !== true || options.scope !== "quality")
              throw Error("Expected confirmed continuous monitoring");
            if (state.rejectStart) return reply({error: "unavailable"});
            state.mode = "fail-live";
            return reply({session: "1".repeat(32)});
          }
          if (args[0] !== "monitorStop" || args[1] !== "") throw Error("Unexpected bridge command");
          if (state.rejectStop) return reply({error: "unavailable"});
          const acknowledge = () => {
            state.mode = state.afterStop ?? "empty";
            reply({stopping: true});
          };
          if (state.holdStop) state.acknowledge = acknowledge;
          else acknowledge();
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
          if (state.holdRead) {
            state.holdRead = false;
            await new Promise(resolve => {
              state.releaseRead = () => { resolve(); return options.signal.aborted; };
            });
            return Response.json({running: true});
          }
          if (state.mode === "fail-live") return new Response(null, {status: 503});
          if (state.mode === "empty") return Response.json({running: false});
          return Response.json({
            running: true, key: "1".repeat(32), start, state: "running",
            label: "Fixture", scope: "quality", recentCoverage: 1, incidents: 0, duration: 0,
            samples: entries(() => [now, "reply", state.rtt ?? 12, 10, false]),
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
    const before = await diagnosis.textContent();
    assert.match(before,/Fixture \d+/);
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
      return next && next.textContent.includes("Fixture ") && next.textContent !== old;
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
    await checkFirstRead(page, lang, unknown[lang], active);
    assert.deepEqual(failures, []);
    await page.close();
  }
} finally {
  await browser.close();
}
