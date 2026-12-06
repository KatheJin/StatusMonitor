import { expect, test } from "@playwright/test";
import { execFileSync, spawn } from "node:child_process";
import { mkdtemp, rm } from "node:fs/promises";
import { tmpdir } from "node:os";
import path from "node:path";

for (const paths of [false, true]) test(paths ? "compares real direct, CONNECT and SOCKS5 fixture paths" : "one click measures two owned loopback services and keeps selectable history", async ({
  page,
}) => {
  test.setTimeout(100000);
  const root = await mkdtemp(path.join(tmpdir(), "sm-active-browser-"));
  const python = process.env.DASHBOARD_TEST_PYTHON || "python";
  const server = spawn(
    python,
    [
      "-m",
      "dashboard",
      "--port",
      "18770",
      "--network-mode",
      "lab",
      "--network-state",
      path.join(root, "state"),
    ],
    { cwd: path.resolve(".."), stdio: "ignore", windowsHide: true },
  );
  const exited = new Promise<void>((resolve) =>
    server.once("exit", () => resolve()),
  );
  const url = "http://127.0.0.1:18770/";
  try {
    await expect
      .poll(
        async () => {
          try {
            return (await page.request.get(url)).status();
          } catch {
            return 0;
          }
        },
        { timeout: 25000 },
      )
      .toBe(200);
    await page.goto(url);
    await page.locator(".lang select").selectOption("en-US");
    await page
      .getByRole("link", { name: "Network diagnostics", exact: true })
      .click();
    await expect(page.getByText("No tests recorded yet.")).toBeVisible();
    if (paths) {
      let submissions = 0;
      page.on("request", r=>{ if (r.method()==="POST" && r.url().includes("/network-start")) submissions++; });
      await page.getByLabel("Test path").selectOption("compare");
      await expect(page.locator(".net-launch")).toContainText("temporary lab proxies");
      await page.getByRole("button", {name:"Start test"}).click();
      await expect(page.locator(".net-verdict")).toContainText("received a success", {timeout:65000});
      await expect(page.locator(".net-stages")).toContainText("Target name delegated");
      await expect(page.getByText(/Connected peer matched the selected proxy/)).toHaveCount(2);
      await page.locator(".lang select").selectOption("ja-JP");
      await expect(page.locator(".net-verdict")).toContainText("測定経路");
      await page.reload();
      await page.locator(".lang select").selectOption("zh-CN");
      await expect(page.locator(".net-stages")).toContainText("已核实连接对端为指定代理");
      expect(submissions).toBe(1);
      return;
    }
    await page.getByRole("button", { name: "Start test" }).click();
    await expect(page.locator(".net-verdict")).toContainText(
      "Both local fixtures responded.",
      { timeout: 65000 },
    );
    await expect(page.locator(".net-stages")).toContainText("HTTP success 200");
    await expect(page.locator(".net-stages")).toContainText(
      "Not tested in this mode",
    );
    await page.reload();
    await expect(page.locator(".net-verdict")).toContainText(
      "Internet reachability is still unknown.",
    );
    await page.locator(".lang select").selectOption("ja-JP");
    await expect(page.locator(".net-verdict")).toContainText(
      "インターネットの状態は不明",
    );
    await page.locator(".lang select").selectOption("zh-CN");
    await expect(page.locator(".net-verdict")).toContainText("公网状态仍未知");
    await expect(page.locator(".net-history option")).toHaveCount(1);
    // Isolated presentation fixture. No actual host data enters the optional screenshot.
    const row = {id:"a".repeat(32), profile:"internet-once", state:"completed", started:"2026-01-01T00:00:00Z"};
    const evidence = {
      resources:{quality:"missing",readings:{},interfaces:{}}, route:{quality:"ambiguous"},
      icmp:{quality:"missing",scope:"gateway"}, dns:{targets:{target:{outcome:"name_not_found"},control:{outcome:"resolved",elapsed_ms:8}}},
      target:{target:"target",outcome:"name_not_found",quality:"skipped",timings:{}},
      control:{target:"control",quality:"observed",outcome:"http_ok",status:200,timings:{tcp_ms:6,tls_ms:12,first_byte_ms:19,elapsed_ms:39}},
      summary:{code:"different_results"},
    };
    await page.route("**/network-history", r=>r.fulfill({json:{items:[row],profile:"internet-once",spent:true,
      available_after:0,stages:Object.keys(evidence)}}));
    await page.route("**/network-run?*", r=>r.fulfill({json:{...row,evidence,vantage:"fixture"}}));
    await page.reload();
    await expect(page.locator(".net-stages")).toContainText("名称未找到");
    await expect(page.locator(".net-verdict")).toContainText("先核对该名称");
    await expect(page.locator(".net-verdict")).toContainText("影响范围有待核实");
    if (process.env.NETWORK_UI_SCREENSHOT === "1") {
      await page.evaluate(()=>document.fonts.ready);
      await page.screenshot({path:path.resolve("../docs/images/dashboard/active-network-synthetic.png"),fullPage:true,
        style: ".source-badge {font-size:0}.source-badge::after {font-size:12px;content:'合成数据 · 界面验收'}"});
    }
    // Read a pre-existing gateway report with healthy local HTTP controls.
    const gateway = {...row, profile:"gateway"};
    await page.route("**/network-run?*", r=>r.fulfill({json:{...gateway,evidence:{...evidence,
      icmp:{quality:"ok",attempts:3,replies:0,timed_out:3},summary:{code:"both_responded"}}}}));
    await page.reload();
    await expect(page.locator(".net-verdict")).toContainText("未收到 Echo 应答");
  } finally {
    if (server.exitCode === null && server.pid) {
      // A Windows venv launcher owns a separate Python child. Terminate only this test's tree.
      if (process.platform === "win32")
        execFileSync("taskkill", ["/PID", String(server.pid), "/T", "/F"], {
          stdio: "ignore",
        });
      else server.kill();
    }
    await exited;
    await rm(root, {
      recursive: true,
      force: true,
      maxRetries: 4,
      retryDelay: 300,
    });
  }
});
