import { defineConfig } from "@playwright/test";
export default defineConfig({
  testDir:
    process.env.CP_BROWSER_TEST === "1" ? "./tests/browser" : "./tests/e2e",
  workers: 1,
  forbidOnly: !!process.env.CI,
  reporter: "list",
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:3100",
    trace: "retain-on-failure",
    screenshot: "only-on-failure",
  },
  projects: [
    { name: "desktop", use: { viewport: { width: 1440, height: 980 } } },
    {
      name: "mobile",
      use: { viewport: { width: 375, height: 812 }, hasTouch: true },
    },
  ],
});
