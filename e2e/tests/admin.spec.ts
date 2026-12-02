import { expect, test, type Page } from "@playwright/test";
import { allocationOf, apiGet, apiSend, chooseOption, login, PAST_DAY, PLAN_DAY, watchConsole } from "./helpers";

/**
 * Administrator workflows in the browser: authentication, dashboard, complaint handling, demand
 * forecast, recommendation generate / edit / reject / approve, and the rule that the official
 * allocation changes only after an explicit approval.
 */

test.describe.configure({ mode: "serial" });

let errors: string[];
test.beforeEach(({ page }) => {
  errors = watchConsole(page);
});
test.afterEach(() => expect(errors, errors.join("\n")).toEqual([]));

async function generateInUi(page: Page, day: string, forecast = false): Promise<number> {
  await page.goto("/admin/recommendations");
  await page.getByLabel("Target date").first().fill(day);
  if (forecast) await page.getByLabel("Run the ML forecast first").check();
  await page.getByRole("button", { name: "Generate" }).click();
  await page.waitForURL(/\/admin\/recommendations\/\d+$/, { timeout: 60_000 });
  await expect(page.locator('table[aria-label="Per-route comparison"] tbody tr')).toHaveCount(20);
  return Number(page.url().split("/").pop());
}

test("admin area needs a login; wrong password is refused", async ({ page }) => {
  await page.goto("/admin/recommendations");
  await expect(page).toHaveURL(/\/admin\/login$/);
  await page.getByLabel("Username").fill("e2e_admin");
  await page.getByLabel("Password").fill("not-the-password");
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("api-error")).toContainText("Invalid username or password");
});

test("login, dashboard and logout", async ({ page }) => {
  await login(page);
  await expect(page.getByRole("heading", { name: "Dashboard" })).toBeVisible();
  await page.goto("/admin?date=2026-11-30");
  await expect(page.getByText("Operations on 30 Nov 2026")).toBeVisible();
  const d = await apiGet(page.request, "/admin/dashboard?date=2026-11-30");
  await expect(page.getByText(Math.round(d.demand.passengers).toLocaleString("en-IN")).first()).toBeVisible();
  await expect(page.getByText("Most crowded routes")).toBeVisible();
  await page.getByRole("button", { name: "Log out" }).click();
  await expect(page).toHaveURL(/\/admin\/login$/);
  await page.goto("/admin/fleet");
  await expect(page).toHaveURL(/\/admin\/login$/);
});

test("complaint handled by an admin is visible to the passenger", async ({ page }) => {
  const sub = await page.request.post("/api/public/complaints", {
    data: { category: "CLEANLINESS", description: "E2E: seats were dirty on the evening trip", route_no: "12" },
  });
  const code = (await sub.json()).tracking_code as string;
  await login(page);
  await page.goto("/admin/complaints?data_origin=user_submitted&route_no=12");
  await page.getByRole("button", { name: code }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("seats were dirty");
  await chooseOption(page, "New status", "In progress");
  await dialog.getByLabel("Note (optional)").fill("Cleaning team informed");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(dialog).toContainText("Cleaning team informed");
  await chooseOption(page, "New status", "Resolved");
  await dialog.getByRole("button", { name: "Update status" }).click();
  await expect(dialog).toContainText("This complaint is closed");
  await dialog.getByRole("button", { name: "Close" }).click();

  await page.goto(`/complaints/track/${code}`);
  await expect(page.getByTestId("complaint-status")).toContainText("Resolved");
  await expect(page.getByTestId("complaint-status")).toContainText("In progress");
});

test("demand forecast from the ML page", async ({ page }) => {
  await login(page);
  await page.goto("/admin/models");
  await expect(page.getByText("Model comparison")).toBeVisible();
  await page.getByLabel("Date").fill(PLAN_DAY);
  await page.getByRole("button", { name: "Run deployed model for this date" }).click();
  await expect(page.getByText("Forecast stored for 1 Dec 2026 (20 routes).")).toBeVisible({ timeout: 60_000 });
  await expect(page.locator('table[aria-label="Forecasts"] tbody tr')).toHaveCount(20);

  await page.getByLabel("Date").fill("2026-12-02");
  await page.getByRole("button", { name: "Run deployed model for this date" }).click();
  await expect(page.getByTestId("api-error").first()).toContainText("one day ahead");
});

test("generate, edit and reject: the official allocation never changes", async ({ page }) => {
  await login(page);
  const before = await allocationOf(page, PLAN_DAY);
  const rid = await generateInUi(page, PLAN_DAY, true);
  await expect(page.getByText("This recommendation is advisory.")).toBeVisible();
  expect(await allocationOf(page, PLAN_DAY)).toBe(before);

  // move the first bus to another route
  const firstLine = page.locator('table[aria-label="Recommendation lines"] tbody tr').first();
  const reg = (await firstLine.locator("td").first().innerText()).split(" ")[0];
  await page.getByRole("combobox", { name: `Route for ${reg}` }).click();
  await page.getByRole("option", { name: "KIA-5", exact: true }).click();
  await expect(page.getByText(`Bus ${reg} moved`)).toBeVisible();
  await expect(page.locator('table[aria-label="Recommendation lines"]').getByText("admin edit").first()).toBeVisible();

  // take a bus out (with confirmation)
  const lines = page.locator('table[aria-label="Recommendation lines"] tbody tr');
  const n = await lines.count();
  await lines.last().getByRole("button", { name: /Remove line/ }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Take out" }).click();
  await expect(lines).toHaveCount(n - 1);
  expect(await allocationOf(page, PLAN_DAY)).toBe(before);

  // reject with a note
  await page.getByRole("button", { name: "Reject…" }).click();
  await page.getByRole("dialog").getByLabel("Note (optional)").fill("E2E: not needed");
  await page.getByRole("dialog").getByRole("button", { name: "Reject" }).click();
  await expect(page.getByText(/Rejected by e2e_admin .*“E2E: not needed”/)).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve…" })).toHaveCount(0);
  expect(await allocationOf(page, PLAN_DAY)).toBe(before);
  const d = await apiGet(page.request, `/admin/recommendations/${rid}`);
  expect(d.recommendation.status).toBe("REJECTED");
});

test("approve with confirmation: the allocation becomes the recommendation", async ({ page }) => {
  await login(page);
  const before = await allocationOf(page, PLAN_DAY);
  const rid = await generateInUi(page, PLAN_DAY);
  const lines = await apiGet(page.request, `/admin/recommendations/${rid}`);

  await page.getByRole("button", { name: "Approve…" }).click();
  const dialog = page.getByRole("dialog");
  await expect(dialog).toContainText("replaces the official allocation for 1 Dec 2026");
  const confirm = dialog.getByRole("button", { name: "Approve and replace allocation" });
  await expect(confirm).toBeDisabled();
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(await allocationOf(page, PLAN_DAY)).toBe(before); // cancelling changes nothing

  await page.getByRole("button", { name: "Approve…" }).click();
  await dialog.getByRole("checkbox").check();
  await confirm.click();
  await expect(page.getByText(/^Approved by e2e_admin/)).toBeVisible();

  const after = await apiGet(page.request, `/admin/allocations?date=${PLAN_DAY}`);
  const applied = Object.fromEntries(after.allocations.map((a: any) => [a.bus_id, a.route_id]));
  const proposed = Object.fromEntries(lines.lines.map((l: any) => [l.bus_id, l.route_id]));
  expect(applied).toEqual(proposed);
  expect(after.allocations.every((a: any) => a.source === "RECOMMENDATION" && a.recommendation_id === rid)).toBe(true);

  await page.getByRole("link", { name: "View the official allocation" }).click();
  await expect(page.locator('table[aria-label="Allocations"] tbody tr').first()).toContainText(`Recommendation (rec. ${rid})`);
  await page.goto(`/admin/history?date=${PLAN_DAY}`);
  await expect(page.locator('table[aria-label="Allocation history"] tbody tr').first()).toContainText("e2e_admin");
});

test("a breakdown after generation blocks approval until the bus is taken out", async ({ page }) => {
  await login(page);
  const rid = await generateInUi(page, PLAN_DAY);
  const detail = await apiGet(page.request, `/admin/recommendations/${rid}`);
  const bus = detail.lines[0];

  // record the breakdown in the maintenance page
  await page.goto("/admin/maintenance");
  const form = page.getByRole("form", { name: "Record maintenance" });
  await form.getByRole("combobox", { name: /^Bus/ }).fill(bus.registration_no);
  await page.getByRole("option", { name: new RegExp(`^${bus.registration_no} `) }).click();
  await form.getByLabel("Type").click();
  await page.getByRole("option", { name: "Breakdown" }).click();
  await form.getByLabel("Start").fill(PLAN_DAY);
  await form.getByLabel("End").fill(PLAN_DAY);
  await form.getByLabel("Notes (optional)").fill("E2E: engine failure");
  await form.getByRole("button", { name: "Save" }).click();
  await expect(page.getByText(/Maintenance record \d+ saved/)).toBeVisible();
  await expect(page.getByText(`bus #${bus.bus_id} on route`)).toBeVisible(); // stale allocation listed

  await page.goto(`/admin/recommendations/${rid}`);
  await expect(page.getByTestId("rec-unavailable")).toContainText(`${bus.registration_no}: Breakdown`);
  const before = await allocationOf(page, PLAN_DAY);
  await page.getByRole("button", { name: "Approve…" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Approve and replace allocation" }).click();
  await expect(dialog.getByTestId("api-error")).toContainText(`Bus ${bus.bus_id} is unavailable on ${PLAN_DAY} (BREAKDOWN)`);
  await dialog.getByRole("button", { name: "Cancel" }).click();
  expect(await allocationOf(page, PLAN_DAY)).toBe(before);

  await page.getByRole("button", { name: `Remove line ${bus.registration_no}` }).click();
  await page.getByRole("dialog").getByRole("button", { name: "Take out" }).click();
  await expect(page.getByTestId("rec-unavailable")).toHaveCount(0);
  await page.getByRole("button", { name: "Approve…" }).click();
  await dialog.getByRole("checkbox").check();
  await dialog.getByRole("button", { name: "Approve and replace allocation" }).click();
  await expect(page.getByText(/^Approved by e2e_admin/)).toBeVisible();
  expect(await allocationOf(page, PLAN_DAY)).not.toBe(before);
});

test("an operated day can be compared but not approved or edited", async ({ page }) => {
  await login(page);
  const gen = await apiSend<{ recommendation_id: number }>(page, "POST", "/admin/recommendations", { target_date: PAST_DAY });
  expect(gen.status).toBe(201);
  await page.goto(`/admin/recommendations/${gen.body.recommendation_id}`);
  await expect(page.getByTestId("rec-day-operated")).toBeVisible();
  await expect(page.getByRole("button", { name: "Approve…" })).toBeDisabled();

  await page.goto(`/admin/allocations?date=${PAST_DAY}`);
  await expect(page.getByTestId("day-operated")).toBeVisible();
  await expect(page.getByRole("button", { name: "Allocate bus" })).toBeDisabled();
  await expect(page.getByRole("button", { name: "Swap buses" })).toBeDisabled();
});

test("manual allocation, swap and removal on a planning day", async ({ page }) => {
  await login(page);
  const day = "2026-12-04";
  await page.goto(`/admin/allocations?date=${day}`);
  await expect(page.getByText("No buses are allocated on this day yet.")).toBeVisible();
  for (const [reg, route] of [["SYN-BUS-0010", "375-D"], ["SYN-BUS-0011", "12"]]) {
    await page.getByRole("button", { name: "Allocate bus" }).click();
    const dialog = page.getByRole("dialog");
    await dialog.getByRole("combobox", { name: "Bus", exact: true }).fill(reg);
    await page.getByRole("option", { name: new RegExp(`^${reg} `) }).click();
    await dialog.getByRole("combobox", { name: /^Route/ }).click();
    await page.getByRole("option", { name: new RegExp(`^${route} —`) }).click();
    await dialog.getByRole("button", { name: "Allocate" }).click();
    await expect(dialog).toHaveCount(0);
  }
  const rows = page.locator('table[aria-label="Allocations"] tbody tr');
  await expect(rows).toHaveCount(2);

  await page.getByRole("button", { name: "Swap buses" }).click();
  const dialog = page.getByRole("dialog");
  await dialog.getByRole("combobox", { name: "Bus A" }).click();
  await page.getByRole("option", { name: /^SYN-BUS-0010/ }).click();
  await dialog.getByRole("combobox", { name: "Bus B" }).click();
  await page.getByRole("option", { name: /^SYN-BUS-0011/ }).click();
  await dialog.getByRole("button", { name: "Swap" }).click();
  await expect(page.getByText("Buses swapped")).toBeVisible();
  const a = await apiGet(page.request, `/admin/allocations?date=${day}`);
  expect(Object.fromEntries(a.allocations.map((x: any) => [x.registration_no, x.route_no]))).toEqual({ "SYN-BUS-0010": "12", "SYN-BUS-0011": "375-D" });

  for (const reg of ["SYN-BUS-0010", "SYN-BUS-0011"]) {
    await page.getByRole("button", { name: `Remove ${reg}` }).click();
    await page.getByRole("dialog").getByRole("button", { name: "Remove" }).click();
    await expect(page.getByText(`Allocation of ${reg} removed`)).toBeVisible();
  }
  await expect(rows).toHaveCount(0);
});

test("every admin page renders with live data", async ({ page }) => {
  await login(page);
  const pages: [string, string][] = [
    ["/admin/fleet", 'table[aria-label="Fleet"] tbody tr'],
    ["/admin/demand", 'table[aria-label="Overcrowding by route"] tbody tr'],
    ["/admin/models", 'table[aria-label="Model comparison"] tbody tr'],
    ["/admin/recommendations", 'table[aria-label="Recommendations"] tbody tr'],
    ["/admin/complaints", 'table[aria-label="Complaints"] tbody tr'],
    ["/admin/settings", 'table[aria-label="Fare slabs"] tbody tr'],
    ["/admin/maintenance", 'table[aria-label="Maintenance records"] tbody tr'],
  ];
  for (const [path, rows] of pages) {
    await page.goto(path);
    await expect(page.locator(rows).first(), path).toBeVisible();
  }
});
