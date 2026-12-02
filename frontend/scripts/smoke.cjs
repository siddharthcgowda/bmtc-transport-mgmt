/*
 * Smoke test of key pages against the running API (Milestone 6).
 *
 *   flask --app backend.app run --port 5000        # API (repository root)
 *   npm run dev                                   # frontend on http://127.0.0.1:5173 (proxies /api)
 *   BMTC_ADMIN_USER=<name> BMTC_ADMIN_PASSWORD=<pw> npm run smoke
 *
 * Read-only by default. With SMOKE_MUTATE=1 it also submits and tracks a complaint, and generates a
 * recommendation and then rejects it (it checks that generation leaves the allocation unchanged).
 * Never approves anything. Set SMOKE_SCREENSHOTS=<dir> to save a screenshot of every page.
 *
 * Uses the globally installed Playwright (`require('playwright')`); no extra dependency.
 */
const { chromium } = require("playwright");
const fs = require("fs");
const path = require("path");

const BASE = process.env.SMOKE_BASE_URL || "http://127.0.0.1:5173";
const USER = process.env.BMTC_ADMIN_USER;
const PASS = process.env.BMTC_ADMIN_PASSWORD;
const MUTATE = process.env.SMOKE_MUTATE === "1";
const SHOTS = process.env.SMOKE_SCREENSHOTS;

const results = [];
async function step(name, fn) {
  const t = Date.now();
  try {
    await fn();
    results.push({ name, ok: true, ms: Date.now() - t });
    console.log(`  ✔ ${name}`);
  } catch (e) {
    results.push({ name, ok: false, ms: Date.now() - t, error: String(e.message || e).split("\n")[0] });
    console.log(`  ✘ ${name}: ${String(e.message || e).split("\n")[0]}`);
  }
}

async function shot(page, name) {
  if (!SHOTS) return;
  fs.mkdirSync(SHOTS, { recursive: true });
  await page.screenshot({ path: path.join(SHOTS, `${name}.png`), fullPage: true });
}

async function expectText(page, text, timeout = 15000) {
  await page.getByText(text, { exact: false }).first().waitFor({ timeout });
}

(async () => {
  const browser = await chromium.launch();
  const ctx = await browser.newContext({ viewport: { width: 1400, height: 900 } });
  const page = await ctx.newPage();
  const consoleErrors = [];
  page.on("console", (m) => {
    // 4xx API responses are expected in some checks (session check, 409 fare, 404 code, bad login);
    // the browser logs them as "Failed to load resource". Anything else counts.
    if (m.type() === "error" && !/Failed to load resource: the server responded with a status of 4\d\d/.test(m.text())) consoleErrors.push(m.text());
  });
  page.on("pageerror", (e) => consoleErrors.push(String(e)));

  console.log(`Smoke test against ${BASE}`);

  // ---------------------------------------------------------------- passenger
  await step("home page renders with disclaimer", async () => {
    await page.goto(`${BASE}/`);
    await expectText(page, "Buses from Banashankari TTMC");
    await expectText(page, "not an official BMTC service");
    await shot(page, "01-home");
  });

  await step("route list shows 20 routes", async () => {
    await page.goto(`${BASE}/routes`);
    await page.locator('table[aria-label="Routes"] tbody tr').nth(19).waitFor();
    const n = await page.locator('table[aria-label="Routes"] tbody tr').count();
    if (n !== 20) throw new Error(`expected 20 routes, got ${n}`);
    await shot(page, "02-routes");
  });

  await step("route detail: stops in both directions, timetable, crowding", async () => {
    await page.goto(`${BASE}/routes/375-D`);
    await expectText(page, "Route 375-D");
    await page.locator('table[aria-label="Stops From Banashankari TTMC"] tbody tr').first().waitFor();
    await page.locator('table[aria-label="Stops To Banashankari TTMC"] tbody tr').first().waitFor();
    await shot(page, "03-route-stops");
    await page.getByRole("tab", { name: "Timetable" }).click();
    await expectText(page, "departures");
    await shot(page, "04-route-timetable");
    await page.getByRole("tab", { name: "Typical crowding" }).click();
    await page.locator('table[aria-label="Crowding by time band"] tbody tr').first().waitFor();
    await page.getByTestId("synthetic-notice").waitFor();
    await shot(page, "05-route-crowding");
  });

  await step("stop-to-stop search returns options with synthetic fares", async () => {
    await page.goto(`${BASE}/search?from=${encodeURIComponent("Jayanagara 5th Block")}&to=${encodeURIComponent("Banashankari Bus Station")}`);
    await page.locator('table[aria-label="Journey options"] tbody tr').first().waitFor();
    await page.getByTestId("fare-notice").waitFor();
    await shot(page, "06-search");
  });

  await step("fare quote (and 409 for a reversed journey)", async () => {
    const q = new URLSearchParams({ route: "375-D", direction: "FROM_TTMC", board: "Banashankari Bus Station", alight: "Prarthana School" });
    await page.goto(`${BASE}/fare?${q}`);
    await page.getByTestId("fare-result").waitFor();
    await shot(page, "07-fare");
    const bad = new URLSearchParams({ route: "375-D", direction: "FROM_TTMC", board: "Prarthana School", alight: "Banashankari Bus Station" });
    await page.goto(`${BASE}/fare?${bad}`);
    await page.getByTestId("api-error").waitFor();
    await expectText(page, "Rejected by a database rule");
  });

  await step("complaint form renders", async () => {
    await page.goto(`${BASE}/complaints/new`);
    await expectText(page, "Complaint or feedback");
  });

  await step("unknown tracking code shows a not-found message", async () => {
    await page.goto(`${BASE}/complaints/track/CMP-00000000-XXXXXX`);
    await page.getByTestId("api-error").waitFor();
  });

  if (MUTATE) {
    await step("submit a complaint and track it", async () => {
      await page.goto(`${BASE}/complaints/new`);
      await page.getByLabel("Category").click();
      await page.getByRole("option", { name: "Overcrowding" }).click();
      await page.getByLabel("Description").fill("Smoke test: the 08:00 bus was very crowded near Kadirenahalli.");
      await page.getByRole("button", { name: "Submit" }).click();
      await page.getByTestId("complaint-submitted").waitFor();
      await shot(page, "08-complaint-submitted");
      await page.getByRole("link", { name: "Track it now" }).click();
      await page.getByTestId("complaint-status").waitFor();
      await shot(page, "09-complaint-track");
    });
  }

  // ---------------------------------------------------------------- admin
  await step("admin area redirects to login", async () => {
    await page.goto(`${BASE}/admin`);
    await page.waitForURL(/\/admin\/login/);
    await expectText(page, "Administrator login");
    await shot(page, "10-login");
  });

  await step("wrong password shows the API message", async () => {
    await page.getByLabel("Username").fill("nobody-smoke");
    await page.getByLabel("Password").fill("wrong-password");
    await page.getByRole("button", { name: "Sign in" }).click();
    await expectText(page, "Invalid username or password");
  });

  if (!USER || !PASS) {
    console.log("  (BMTC_ADMIN_USER / BMTC_ADMIN_PASSWORD not set: admin pages skipped)");
  } else {
    await step("login", async () => {
      await page.getByLabel("Username").fill(USER);
      await page.getByLabel("Password").fill(PASS);
      await page.getByRole("button", { name: "Sign in" }).click();
      await page.waitForURL(`${BASE}/admin`);
      await expectText(page, "Most crowded routes");
      await shot(page, "11-dashboard");
    });

    const pages = [
      ["fleet", "Fleet status", 'table[aria-label="Fleet"] tbody tr'],
      ["allocations", "Buses per route vs minimum service", 'table[aria-label="Allocations"] tbody tr'],
      ["history", "Allocation history", 'table[aria-label="Allocation history"] tbody tr'],
      ["maintenance", "Record maintenance or a breakdown", 'table[aria-label="Maintenance records"] tbody tr'],
      ["demand", "Passengers per day", 'table[aria-label="Overcrowding by route"] tbody tr'],
      ["models", "Model comparison", 'table[aria-label="Forecasts"] tbody tr'],
      ["recommendations", "Generate a recommendation", 'table[aria-label="Recommendations"] tbody tr'],
      ["complaints", "Complaints & feedback", 'table[aria-label="Complaints"] tbody tr'],
      ["settings", "Fare slabs", 'table[aria-label="Fare slabs"] tbody tr'],
    ];
    let i = 12;
    for (const [slug, text, rows] of pages) {
      await step(`admin ${slug}`, async () => {
        await page.goto(`${BASE}/admin/${slug}`);
        await expectText(page, text);
        await page.locator(rows).first().waitFor({ timeout: 20000 });
        await page.waitForTimeout(300);
        await shot(page, `${i++}-admin-${slug}`);
      });
    }

    await step("allocation swap dialog opens", async () => {
      await page.goto(`${BASE}/admin/allocations`);
      await page.getByRole("button", { name: "Swap buses" }).click();
      await expectText(page, "sp_swap_buses");
      await page.getByRole("button", { name: "Cancel" }).click();
    });

    await step("recommendation detail + approve needs explicit confirmation", async () => {
      await page.goto(`${BASE}/admin/recommendations?status=PENDING`);
      const link = page.locator('table[aria-label="Recommendations"] tbody tr a').first();
      await link.waitFor();
      await link.click();
      await page.locator('table[aria-label="Per-route comparison"] tbody tr').first().waitFor();
      await page.getByText("Optimizer explanation").click();
      await expectText(page, "What-if checks");
      await shot(page, "21-recommendation-detail");
      await page.getByRole("button", { name: "Approve…" }).click();
      const confirm = page.getByRole("button", { name: "Approve and replace allocation" });
      await confirm.waitFor();
      if (await confirm.isEnabled()) throw new Error("approve must stay disabled until the review box is ticked");
      await shot(page, "22-approve-dialog");
      await page.getByRole("button", { name: "Cancel" }).click();
    });

    if (MUTATE) {
      await step("generate a recommendation (allocation unchanged), then reject it", async () => {
        const before = await page.evaluate(async () => (await (await fetch("/api/admin/allocations?date=2026-12-01", { credentials: "include" })).json()).allocations.length);
        await page.goto(`${BASE}/admin/recommendations`);
        await page.getByLabel("Target date").first().fill("2026-12-01");
        await page.getByRole("button", { name: "Generate" }).click();
        await page.waitForURL(/\/admin\/recommendations\/\d+$/, { timeout: 60000 });
        await page.locator('table[aria-label="Per-route comparison"] tbody tr').first().waitFor();
        const after = await page.evaluate(async () => (await (await fetch("/api/admin/allocations?date=2026-12-01", { credentials: "include" })).json()).allocations.length);
        if (before !== after) throw new Error(`allocation changed by generation (${before} → ${after})`);
        await page.getByRole("button", { name: "Reject…" }).click();
        await page.getByLabel("Note (optional)").fill("smoke test");
        await page.getByRole("button", { name: "Reject", exact: true }).click();
        await expectText(page, "It can no longer be edited");
      });
    }

    await step("logout returns to login", async () => {
      await page.goto(`${BASE}/admin`);
      await page.getByRole("button", { name: "Log out" }).click();
      await page.waitForURL(/\/admin\/login/);
      await page.goto(`${BASE}/admin/fleet`);
      await page.waitForURL(/\/admin\/login/);
    });
  }

  await step("no unexpected browser console errors", async () => {
    if (consoleErrors.length) { if (process.env.SMOKE_VERBOSE) console.log(consoleErrors.join("\n---\n")); throw new Error(consoleErrors.slice(0, 3).join(" | ")); }
  });

  await browser.close();
  const failed = results.filter((r) => !r.ok);
  console.log(`\n${results.length - failed.length}/${results.length} smoke checks passed`);
  process.exit(failed.length ? 1 : 0);
})();
