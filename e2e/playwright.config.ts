import { defineConfig, devices } from "@playwright/test";

/**
 * Browser end-to-end tests (Milestone 7). Start them with `python e2e/run.py` (or
 * `python e2e/run.py --only browser`), which clones the databases, builds the frontend and starts
 * the API (:5001) and the production build (:4174) before calling `playwright test`.
 *
 * The tests share one database and change it (they approve recommendations), so they run serially.
 */
export default defineConfig({
  testDir: "./tests",
  fullyParallel: false,
  workers: 1,
  retries: 0,
  timeout: 90_000,
  expect: { timeout: 15_000 },
  reporter: [["list"], ["html", { open: "never", outputFolder: "playwright-report" }]],
  use: {
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:4174",
    trace: "off",
    screenshot: "only-on-failure",
    viewport: { width: 1400, height: 900 },
    actionTimeout: 15_000,
  },
  projects: [{ name: "chromium", use: { ...devices["Desktop Chrome"], viewport: { width: 1400, height: 900 } } }],
});
