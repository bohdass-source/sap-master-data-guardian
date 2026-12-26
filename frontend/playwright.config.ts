import { defineConfig, devices } from "@playwright/test";

/** The tests need a running stack with demo users: E2E_PASSWORD, optionally E2E_BASE_URL. */
export default defineConfig({
  testDir: "./tests/e2e",
  // The workflow builds on its own data set, but all files share one backend and its worker.
  workers: 1,
  timeout: 60_000,
  expect: { timeout: 15_000 },
  forbidOnly: Boolean(process.env.CI),
  reporter: process.env.CI ? [["list"], ["html", { open: "never" }]] : "list",
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.E2E_BASE_URL ?? "http://localhost:3000",
    locale: "de-DE",
    timezoneId: "Europe/Berlin",
    viewport: { width: 1440, height: 900 },
    // No traces: they would contain the password of the demo users.
    trace: "off",
    screenshot: "only-on-failure",
    // A missing control fails after seconds instead of using up the time of the whole test.
    actionTimeout: 20_000,
  },
});
