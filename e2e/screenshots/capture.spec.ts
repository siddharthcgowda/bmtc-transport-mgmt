import { expect, test, type Page } from "@playwright/test";
import { chooseOption, login } from "../tests/helpers";

/** Documentation screenshots (JPEG, 1280 × 800 at 2× scale) of the main passenger and admin pages. */

const OUT = "../docs/screenshots";

async function shot(page: Page, name: string) {
  await page.waitForTimeout(700); // let charts finish their entry animation
  await page.screenshot({ path: `${OUT}/${name}.jpg`, type: "jpeg", quality: 72 });
}

test("passenger pages", async ({ page }) => {
  await page.goto("/");
  await expect(page.getByText("Buses from Banashankari TTMC")).toBeVisible();
  await shot(page, "01-home");

  await page.goto("/routes");
  await expect(page.locator('table[aria-label="Routes"] tbody tr')).toHaveCount(20);
  await shot(page, "02-routes");

  await page.goto("/routes/375-D");
  await expect(page.locator('table[aria-label="Stops From Banashankari TTMC"] tbody tr').first()).toBeVisible();
  await shot(page, "03-route-stops");
  await page.getByRole("tab", { name: "Timetable" }).click();
  await chooseOption(page, "Day", "Weekday");
  await expect(page.getByText(/departures, first/).first()).toBeVisible();
  await shot(page, "04-route-timetable");
  await page.getByRole("tab", { name: "Typical crowding" }).click();
  await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  await shot(page, "05-route-crowding");

  await page.goto(`/search?from=${encodeURIComponent("Jayanagara 5th Block")}&to=${encodeURIComponent("Banashankari Bus Station")}`);
  await expect(page.locator('table[aria-label="Journey options"] tbody tr').first()).toBeVisible();
  await shot(page, "06-journey-search");

  const q = new URLSearchParams({ route: "375-D", direction: "FROM_TTMC", board: "Banashankari Bus Station", alight: "Uttarahalli" });
  await page.goto(`/fare?${q}`);
  await expect(page.getByTestId("fare-result")).toBeVisible();
  await shot(page, "07-fare-quote");

  await page.goto("/complaints/new");
  await chooseOption(page, "Category", "Overcrowding");
  await chooseOption(page, "Route (optional)", /^375-D/);
  await page.getByLabel("Description").fill("The 8:15 bus from the TTMC was so full that passengers could not board at Kadirenahalli Cross.");
  await page.getByLabel("Name").fill("A. Passenger");
  await shot(page, "08-complaint-form");
  await page.getByRole("button", { name: "Submit" }).click();
  await expect(page.getByTestId("complaint-submitted")).toBeVisible();
  await page.getByRole("link", { name: "Track it now" }).click();
  await expect(page.getByTestId("complaint-status")).toBeVisible();
  await shot(page, "09-complaint-tracking");
});

test("admin pages", async ({ page }) => {
  await page.goto("/admin/login");
  await shot(page, "10-admin-login");
  await login(page);
  await page.goto("/admin?date=2026-11-30");
  await expect(page.getByText("Most crowded routes")).toBeVisible();
  await shot(page, "11-dashboard");

  await page.goto("/admin/fleet?date=2026-11-30");
  await expect(page.locator('table[aria-label="Fleet"] tbody tr').first()).toBeVisible();
  await shot(page, "12-fleet");

  await page.goto("/admin/allocations?date=2026-11-30");
  await expect(page.locator('table[aria-label="Allocations"] tbody tr').first()).toBeVisible();
  await shot(page, "13-allocations");

  await page.goto("/admin/demand");
  await expect(page.locator('table[aria-label="Overcrowding by route"] tbody tr').first()).toBeVisible();
  await shot(page, "14-demand-crowding");

  await page.goto("/admin/models");
  await expect(page.getByText("Model comparison")).toBeVisible();
  await shot(page, "15-ml-models");
  await page.getByLabel("Date").fill("2026-11-15");
  await expect(page.getByText(/MAE vs actual/)).toBeVisible();
  await page.getByText("Forecasts vs actuals").scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, -80));
  await shot(page, "16-forecasts-vs-actuals");

  await page.goto("/admin/recommendations");
  await expect(page.locator('table[aria-label="Recommendations"] tbody tr').first()).toBeVisible();
  await shot(page, "17-recommendations");

  await page.locator('table[aria-label="Recommendations"] tbody tr a').first().click();
  await expect(page.locator('table[aria-label="Per-route comparison"] tbody tr').first()).toBeVisible();
  await shot(page, "18-recommendation-detail");
  await page.getByText("Optimizer explanation").click();
  await expect(page.getByText("What-if checks")).toBeVisible();
  await page.getByText("Optimizer explanation").scrollIntoViewIfNeeded();
  await page.evaluate(() => window.scrollBy(0, -80));
  await shot(page, "19-optimizer-explanation");
  await page.evaluate(() => window.scrollTo(0, 0));
  await page.getByRole("button", { name: "Approve…" }).click();
  await page.getByRole("dialog").getByRole("checkbox").check();
  await shot(page, "20-approve-confirmation");
  await page.getByRole("dialog").getByRole("button", { name: "Approve and replace allocation" }).click();
  await expect(page.getByText(/^Approved by/)).toBeVisible();
  await shot(page, "21-recommendation-approved");

  await page.goto("/admin/history?date=2026-12-01");
  await expect(page.locator('table[aria-label="Allocation history"] tbody tr').first()).toBeVisible();
  await shot(page, "22-allocation-history");

  await page.goto("/admin/maintenance");
  await expect(page.locator('table[aria-label="Maintenance records"] tbody tr').first()).toBeVisible();
  await shot(page, "23-maintenance");

  await page.goto("/admin/complaints?data_origin=user_submitted");
  await page.locator('table[aria-label="Complaints"] tbody tr button').first().click();
  await expect(page.getByRole("dialog")).toContainText("Status history");
  await shot(page, "24-complaint-management");

  await page.goto("/admin/settings");
  await expect(page.locator('table[aria-label="Fare slabs"] tbody tr').first()).toBeVisible();
  await shot(page, "25-policy-and-fares");
});
