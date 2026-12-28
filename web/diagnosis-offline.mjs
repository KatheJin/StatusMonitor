// Offline WebView stand-in. All answers were computed through the production archive reader.
import assert from "node:assert/strict";
import { execFileSync } from "node:child_process";
import { join } from "node:path";
import { build } from "vite";
import { chromium } from "playwright";
const [exe, out] = process.argv.slice(2);
const examples = JSON.parse(execFileSync("python", ["-B", "-S", "-m", "demo.offline.diagnosis"], { cwd: ".." }));
const app = await build({
  configFile: false,
  logLevel: "error",
  plugins: [
    {
      name: "analysis-test",
      resolveId(id) {
        if (id === "fixture") return process.cwd() + "/fixture.tsx";
      },
      load(id) {
        if (id.endsWith("/fixture.tsx"))
          return [
            'import React from "react";import {createRoot} from "react-dom/client";',
            'import {Diagnosis} from "./src/Diagnosis";',
            'import "./src/desktop.css";import "./src/evidenceReview.css";import theme from "../desktop/theme.json";',
            'for(const [k,v] of Object.entries(theme)) document.documentElement.style.setProperty("--"+k,v);',
            "const root=createRoot(document.body);const w=window.fixture;",
            'w.select=i=>{const item=w.examples[i]; root.render(<div className="ev-review"><Diagnosis key={i} {...item} lang={w.lang}',
            "sessions={w.examples} zoom={(a,b)=>w.zoom=[a,b]}/></div>)};w.select(0);",
          ].join("\n");
      },
    },
  ],
  build: {
    write: false,
    cssCodeSplit: false,
    rollupOptions: { input: "fixture", output: { format: "iife", codeSplitting: false } },
  },
});
const browser = await chromium.launch({
  executablePath: exe,
  headless: true,
  args: ["--disable-background-networking", "--disable-sync", "--no-first-run"],
});
try {
  for (const lang of ["zh-CN", "ja-JP", "en-US"]) {
    const page = await browser.newPage({
      locale: lang,
      timezoneId: "Asia/Tokyo",
      offline: true,
      viewport: { width: 680, height: 1000 },
    });
    page.setDefaultTimeout(4500);
    const errors = [];
    page.on("pageerror", (err) => {
      console.error(lang, err.name, err.message.slice(0, 100));
      errors.push(err.name);
    });
    await page.route("**/*", (r) => {
      errors.push("request");
      return r.abort();
    });
    await page.evaluate(
      ({ lang, examples }) => {
        const w = (window.fixture = { examples, lang, calls: [], pending: new Map() });
        const bridge = new EventTarget();
        Object.defineProperty(window.chrome, "webview", {
          value: Object.assign(bridge, {
            postMessage(msg) {
              const [, , id, action, raw] = msg.split("|"),
                data = JSON.parse(raw);
              const reply = (result) =>
                bridge.dispatchEvent(new MessageEvent("message", { data: { id, result } }));
              w.calls.push(action);
              if (action === "diagnosisCancel") return reply({ state: "cancelled" });
              if (action === "diagnosisStart") {
                const e = w.examples.find((e) => e.id === data.key);
                if (!e || e.start !== data.start || e.end !== data.end) throw Error("wrong selection");
                w.pending.set(data.run, e.replies[data.question]);
                return reply({ state: "running", step: "summary" });
              }
              if (action !== "diagnosisPoll") throw Error("unexpected operation");
              const result = w.pending.get(data.run);
              if (w.hold) {
                w.late = () => reply(result);
                return;
              }
              return reply(w.fail ? { error: "unavailable" } : result);
            },
          }),
        });
      },
      { lang, examples },
    );
    await page.addStyleTag({
      content: app.output.find((x) => x.type === "asset" && x.fileName.endsWith(".css")).source,
    });
    await page.addScriptTag({ content: app.output.find((x) => x.type === "chunk").code });
    const q = (s) => page.locator(s),
      start = q(".diag-controls button.primary"),
      answer = q(".diag-answer");
    const shot = async (name) => {
      if (out) await page.screenshot({ path: join(out, lang + "-" + name + ".png"), fullPage: true });
    };
    await start.waitFor();
    assert.equal(await page.evaluate(() => window.fixture.calls.length), 0);
    await start.press("Enter");
    await answer.waitFor();
    assert.match(await answer.innerText(), /11\/11/);
    assert.match(await answer.innerText(), /16:49:46.*16:50:06/);
    assert.match(await answer.innerText(), /20 s.*22 s/);
    assert.match(await answer.innerText(), /58\/60/);
    assert.match(await answer.innerText(), /96\/120/);
    assert.equal(await page.evaluate(() => document.body.scrollWidth <= innerWidth), true);
    await shot("answer");
    await q(".diag-period button").press("Enter");
    assert.deepEqual(await page.evaluate(() => window.fixture.zoom), [
      examples[0].start + 6,
      examples[0].start + 27,
    ]);
    await q(".diag-choices button").nth(1).press("Enter");
    await start.click();
    await answer.waitFor();
    assert.equal(await q(".diag-period").count(), 0);
    await q(".diag-choices button").last().click();
    await start.click();
    await answer.waitFor();
    await page.evaluate(() => (window.fixture.fail = true));
    await start.click();
    await page.waitForFunction(
      () =>
        document.querySelector(".diag-controls span").textContent &&
        !document.querySelector(".diag-controls .primary").disabled,
    );
    assert.equal(await answer.count(), 0);
    const cancelled = () =>
      page.evaluate(() => window.fixture.calls.filter((x) => x === "diagnosisCancel").length);
    assert.equal(await cancelled(), 1); // failed reply must also revoke the slot
    await page.evaluate(() => Object.assign(window.fixture, { fail: false, hold: true }));
    await start.click();
    await page.waitForFunction(() => !!window.fixture.late);
    await q(".diag-controls button").last().press("Enter");
    await page.evaluate(() => window.fixture.late());
    assert.equal(await cancelled(), 2);
    assert.equal(await answer.count(), 0);
    await page.evaluate(() => delete window.fixture.late);
    await start.click();
    await page.waitForFunction(() => !!window.fixture.late);
    await page.evaluate(() => window.fixture.select(1));
    await page.waitForFunction(() => window.fixture.calls.filter((x) => x === "diagnosisCancel").length === 3);
    await page.evaluate(() => {
      window.fixture.hold = false;
      window.fixture.late();
    });
    assert.equal(await answer.count(), 0);
    await start.click();
    await answer.waitFor();
    assert.match(await answer.innerText(), /10\/11/);
    assert.match(await answer.innerText(), /95\/120/);
    assert.doesNotMatch(await answer.innerText(), /11\/11/);
    await shot("gap");
    await page.evaluate(() => window.fixture.select(2));
    await answer.waitFor({ state: "detached" });
    await start.click();
    await q(".diag-limit").waitFor();
    assert.equal(await q(".diag-period").count(), 0);
    assert.equal(await q(".diag-result").count(), 0);
    await shot("minute");
    assert.deepEqual(errors, []);
    console.log(
      lang,
      "offline diagnosis, selection, schedule, keyboard cancel, retry, late reply, missing gateway, minute and narrow layout passed",
    );
    await page.close();
  }
} finally {
  await browser.close();
}
