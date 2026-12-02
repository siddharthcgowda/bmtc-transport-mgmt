import { expect, test } from "@playwright/test";
import { chooseOption, watchConsole } from "./helpers";

/** Passenger workflows in the production build, against the real API and the full dataset. */

test.describe("passenger", () => {
  let errors: string[];
  test.beforeEach(({ page }) => {
    errors = watchConsole(page);
  });
  test.afterEach(() => expect(errors, errors.join("\n")).toEqual([]));

  test("browse routes, ordered stops, timetable and crowding", async ({ page }) => {
    await page.goto("/");
    await expect(page.getByRole("contentinfo")).toContainText("not an official BMTC service");
    await page.getByRole("navigation", { name: "Passenger" }).getByRole("link", { name: "Routes" }).click();
    const rows = page.locator('table[aria-label="Routes"] tbody tr');
    await expect(rows).toHaveCount(20);
    await page.getByLabel("Filter routes").fill("375-D");
    await expect(rows).toHaveCount(1);
    await rows.first().getByRole("link").click();

    await expect(page.getByRole("heading", { name: "Route 375-D" })).toBeVisible();
    const from = page.locator('table[aria-label="Stops From Banashankari TTMC"] tbody tr');
    const to = page.locator('table[aria-label="Stops To Banashankari TTMC"] tbody tr');
    await expect(from.first()).toContainText("Banashankari Bus Station");
    await expect(from.first()).toContainText("TTMC");
    await expect(to.last()).toContainText("Banashankari Bus Station");
    expect(await from.count()).toBeGreaterThan(5);

    await page.getByRole("tab", { name: "Timetable" }).click();
    await chooseOption(page, "Day", "Sunday");
    await expect(page.getByText(/departures, first \d\d:\d\d, last \d\d:\d\d/).first()).toBeVisible();

    await page.getByRole("tab", { name: "Typical crowding" }).click();
    await expect(page.getByTestId("synthetic-notice")).toBeVisible();
    await expect(page.locator('table[aria-label="Crowding by time band"] tbody tr')).toHaveCount(10);
    await expect(page.locator(".recharts-bar-rectangle").first()).toBeVisible();
  });

  test("plan a journey between two stops and open its fare", async ({ page }) => {
    await page.goto("/search");
    await page.getByLabel("From stop").fill("Jayanagara 5th");
    await page.getByRole("option", { name: /Jayanagara 5th Block/ }).click();
    await page.getByLabel("To stop").fill("Banashankari Bus");
    await page.getByRole("option", { name: /Banashankari Bus Station/ }).click();
    await page.getByRole("button", { name: "Search" }).click();

    const options = page.locator('table[aria-label="Journey options"] tbody tr');
    await expect(options.first()).toBeVisible();
    await expect(page.getByTestId("fare-notice")).toBeVisible();
    const firstFare = (await options.first().locator("td").nth(5).innerText()).trim();
    expect(firstFare).toMatch(/^₹\d+/);
    await options.first().getByRole("link", { name: "Fare details" }).click();
    await expect(page.getByTestId("fare-result")).toContainText(firstFare);
    await expect(page.getByTestId("fare-result")).toContainText("Synthetic fare");
  });

  test("fare quote form, including the database rule for a reversed journey", async ({ page }) => {
    await page.goto("/fare");
    await chooseOption(page, "Route", /^375-D/);
    await chooseOption(page, "Board at", /^1\. Banashankari Bus Station/);
    await chooseOption(page, "Get off at", /^6\. /);
    await page.getByRole("button", { name: "Get fare" }).click();
    await expect(page.getByTestId("fare-result")).toContainText("5 stops");

    await chooseOption(page, "Board at", /^6\. /);
    await chooseOption(page, "Get off at", /^2\. /);
    await page.getByRole("button", { name: "Get fare" }).click();
    await expect(page.getByTestId("api-error")).toContainText("Rejected by a database rule");
    await expect(page.getByTestId("api-error")).toContainText("Destination must come after the boarding stop in this direction");
  });

  test("submit a complaint and track it", async ({ page }) => {
    await page.goto("/complaints/new");
    await chooseOption(page, "Category", "Delay");
    await chooseOption(page, "Route (optional)", /^375-D/);
    await page.getByLabel("Description").fill("E2E browser: the 07:30 bus did not come; waited 40 minutes.");
    await page.getByLabel("Bus registration (optional)").fill("syn-bus-0002");
    await page.getByRole("button", { name: "Submit" }).click();

    const done = page.getByTestId("complaint-submitted");
    await expect(done).toContainText(/CMP-\d{8}-[A-Z0-9]{6}/);
    const code = (await done.locator("strong").innerText()).trim();
    await page.getByRole("link", { name: "Track it now" }).click();
    const status = page.getByTestId("complaint-status");
    await expect(status).toContainText(code);
    await expect(status).toContainText("Open");
    await expect(status).toContainText("route 375-D");

    await page.goto("/complaints/track");
    await page.getByLabel("Tracking code").fill(code.toLowerCase());
    await page.getByRole("button", { name: "Track" }).click();
    await expect(page.getByTestId("complaint-status")).toContainText(code);
  });

  test("invalid input shows the API's messages", async ({ page }) => {
    await page.goto("/complaints/new");
    await chooseOption(page, "Category", "Other");
    await page.getByLabel("Description").fill("E2E browser: unknown bus registration");
    await page.getByLabel("Bus registration (optional)").fill("KA-00-0000");
    await page.getByRole("button", { name: "Submit" }).click();
    await expect(page.getByTestId("api-error")).toContainText("Unknown bus registration");

    await page.goto("/complaints/track/CMP-00000000-XXXXXX");
    await expect(page.getByTestId("api-error")).toContainText("Complaint not found");
    await page.goto("/routes/NOPE");
    await expect(page.getByTestId("api-error")).toContainText("Route not found");
  });
});
