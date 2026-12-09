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
    await expect(page).toHaveURL(/#netRun$/);
    await page.locator(".lang select").selectOption("en-US");
    await page
      .getByRole("link", { name: "Network diagnostics", exact: true })
      .click();
    await expect(page.getByText("No tests recorded yet.")).toBeVisible();
    const reference = page.locator(".net-reference");
    await reference.locator("summary").click();
    await expect(reference).toContainText("This local test did not run a cloud check.");
    await expect(reference).toContainText("No historical receipt imported.");
    await reference.locator("summary").click();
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
    await expect(page.getByText("系统手动代理", {exact:false}).first()).not.toBeVisible();
    await page.locator(".net-stages summary").filter({hasText:"默认路由"}).click();
    await expect(page.locator(".net-stages .net-values").filter({hasText:"系统手动代理"})).toBeVisible();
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
      await page.screenshot({path:path.resolve("../docs/images/dashboard/local-network-workflow.png"),fullPage:true,
        style: ".source-badge {font-size:0}.source-badge::after {font-size:12px;content:'合成数据 · 界面验收'}"});
    }
    // Read a pre-existing gateway report with healthy local HTTP controls.
    const gateway = {...row, profile:"gateway"};
    await page.route("**/network-run?*", r=>r.fulfill({json:{...gateway,evidence:{...evidence,
      icmp:{quality:"ok",attempts:3,replies:0,timed_out:3},summary:{code:"both_responded"}}}}));
    await page.reload();
    await expect(page.locator(".net-verdict")).toContainText("未收到 Echo 应答");
    await page.route("**/network-reference", r=>r.fulfill({json:{
      pilot:{state:"unavailable"},study:{state:"not_configured"}}}));
    await page.reload();
    await reference.locator("summary").click();
    await expect(reference).toContainText("参考证据不可用");
    await expect(page.locator(".net-verdict")).toContainText("未收到 Echo 应答");
    const obs = {status:200,utc:"2026-01-01T03:21:00Z",clock_error_ms:null,outcome:"http_ok",elapsed_ms:20, quality:"observed"};
    await page.route("**/network-reference", r=>r.fulfill({json:{
      pilot:{state:"history",remote:{...obs,utc:"2025-12-15T00:00:00Z"}}, study:{state:"not_configured"},
      pair:{state:"selected",issued:obs.utc,local:obs,remote:obs,comparison:"clock_unverified",target:"owned-health"}}}));
    await page.reload();
    await reference.locator("summary").click();
    await expect(reference).toContainText("2025-12-15");
    await expect(reference).toContainText("这条记录仅描述当时的 EC2");
    await expect(reference.locator(".ref-pair")).not.toContainText("2025-12-15");
    await reference.getByRole("checkbox", {name:"加入该票据的参考端观测"}).check();
    await expect(reference).toContainText("同票回执已齐，时钟误差未知");
    await expect(reference.locator(".ref-pair")).not.toContainText("两条路径均可达");
    await expect(page.locator(".net-verdict")).toContainText("未收到 Echo 应答");
    // Display-only fixture: no DNS lookup, route query or public transfer.
    const vpn = {...row, profile:"vpn-once"};
    await page.route("**/network-history", r=>r.fulfill({json:{items:[vpn],profile:vpn.profile,
      expected_vpn_index:27,spent:true,available_after:0,stages:Object.keys(evidence)}}));
    await page.route("**/network-run?*", r=>r.fulfill({json:{...vpn,evidence:{...evidence,
      icmp:{quality:"skipped",scope:"vpn_no_echo"},
      target:{outcome:"tunnel_mismatch",quality:"skipped",route_check:{resolved_ipv4:"1.0.0.1",
        checked_utc:row.started,selected_index:15,result:"tunnel_mismatch"}},
      summary:{code:"vpn_withheld"}}}}));
    await page.reload();
    await expect(page.locator(".net-verdict")).toContainText("可达性未知");
    await expect(page.locator(".net-launch")).toContainText("指定隧道接口 27");
    const blocked = page.locator(".net-stages details").filter({has:page.locator("summary", {hasText:"与指定隧道不匹配"})});
    await blocked.locator("summary").click();
    await expect(blocked).toContainText("1.0.0.1");
    await expect(blocked).toContainText("15");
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
