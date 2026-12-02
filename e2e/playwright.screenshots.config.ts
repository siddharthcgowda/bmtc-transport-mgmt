import { defineConfig, devices } from "@playwright/test";

/**
 * Captures the documentation screenshots in docs/screenshots (Milestone 8).
 * Run with `python e2e/run.py --screenshots`: the pages are filled from the isolated bmtc_e2e copy.
 */
export default defineConfig({
  testDir: "./screenshots",
  workers: 1,
  timeout: 180_000,
  expect: { timeout: 20_000 },
  reporter: [["list"]],
  use: {
    ...devices["Desktop Chrome"],
    baseURL: process.env.E2E_BASE_URL ?? "http://127.0.0.1:4174",
    viewport: { width: 1280, height: 800 },
    deviceScaleFactor: 2,
    trace: "off",
  },
});
