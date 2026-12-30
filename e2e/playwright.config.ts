import { defineConfig } from "@playwright/test";

const { WEB_PORT, STANDIN_PORT, CHROMIUM_PATH } = process.env;
if (!WEB_PORT || !CHROMIUM_PATH) throw new Error("Start these tests with ./e2e/run.sh");

export default defineConfig({
  testDir: "tests",
  outputDir: "results",
  timeout: 90_000,
  expect: { timeout: 10_000 },
  workers: 3, // one per file: each plays games of its own
  forbidOnly: true,
  reporter: "list",
  use: {
    baseURL: `http://localhost:${WEB_PORT}`,
    actionTimeout: 10_000,
    screenshot: "only-on-failure",
    trace: "retain-on-failure",
    launchOptions: { executablePath: CHROMIUM_PATH },
  },
  webServer: {
    command: "node standin.mjs",
    url: `http://127.0.0.1:${STANDIN_PORT}/v1/models`,
    reuseExistingServer: false,
  },
});
