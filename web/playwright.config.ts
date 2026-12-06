import { defineConfig } from "@playwright/test";
const port = 18765;
const executable = process.env.DASHBOARD_TEST_PYTHON || "python";
export default defineConfig({
  testDir: "./e2e",
  workers: 1,
  retries: 0,
  timeout: 30000,
  use: {
    baseURL: "http://127.0.0.1:" + port,
    viewport: { width: 1440, height: 1060 },
    channel: process.platform === "win32" ? "msedge" : undefined,
  },
  webServer: {
    command: '"' + executable + '" -m dashboard --port ' + port +
      (process.env.DASHBOARD_TEST_DEV_ASSETS === "1" ? " --dev-assets" : ""),
    cwd: "..",
    url: "http://127.0.0.1:" + port,
    reuseExistingServer: false,
    timeout: 60000,
  },
});
