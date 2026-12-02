import { expect, type APIRequestContext, type Page } from "@playwright/test";

export const ADMIN_USER = process.env.E2E_ADMIN_USER ?? "e2e_admin";
export const ADMIN_PASSWORD = process.env.E2E_ADMIN_PASSWORD ?? "";
export const PLAN_DAY = "2026-12-01"; // first day after the generated data: forecastable and approvable
export const PAST_DAY = "2026-11-20"; // already operated

if (!ADMIN_PASSWORD) throw new Error("E2E_ADMIN_PASSWORD is not set: run the suite with `python e2e/run.py`");

/** Fails the test on uncaught page errors and unexpected console errors (4xx API responses are expected). */
export function watchConsole(page: Page): string[] {
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(String(e)));
  page.on("console", (m) => {
    if (m.type() === "error" && !/Failed to load resource: the server responded with a status of 4\d\d/.test(m.text())) errors.push(m.text());
  });
  return errors;
}

export async function login(page: Page) {
  await page.goto("/admin/login");
  await page.getByLabel("Username").fill(ADMIN_USER);
  await page.getByLabel("Password").fill(ADMIN_PASSWORD);
  await page.getByRole("button", { name: "Sign in" }).click();
  await expect(page.getByTestId("admin-user")).toContainText(ADMIN_USER);
}

/** JSON from the API using the page's session cookies (CSRF header added for writes). */
export async function apiGet<T = any>(req: APIRequestContext, path: string): Promise<T> {
  const r = await req.get(`/api${path}`);
  expect(r.ok(), `${path}: ${r.status()}`).toBeTruthy();
  return (await r.json()) as T;
}

export async function apiSend<T = any>(page: Page, method: "POST" | "PATCH" | "PUT" | "DELETE", path: string, data?: unknown) {
  const cookies = await page.context().cookies();
  const csrf = cookies.find((c) => c.name === "csrf_access_token")?.value ?? "";
  const r = await page.request.fetch(`/api${path}`, { method, data, headers: { "X-CSRF-TOKEN": csrf } });
  return { status: r.status(), body: (await r.json().catch(() => null)) as T };
}

/** Fingerprint of a day's official allocation, read through the API. */
export async function allocationOf(page: Page, day: string): Promise<string> {
  const a = await apiGet<{ allocations: { bus_id: number; route_id: number; source: string }[] }>(page.request, `/admin/allocations?date=${day}`);
  return JSON.stringify(a.allocations.map((x) => [x.bus_id, x.route_id, x.source]));
}

/** Selects an option of a MUI select identified by its accessible label. */
export async function chooseOption(page: Page, label: string | RegExp, option: string | RegExp) {
  await page.getByLabel(label).click();
  await page.getByRole("option", { name: option }).first().click();
}
