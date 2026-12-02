import { afterEach, describe, expect, it, vi } from "vitest";
import { mockFetch } from "../test/utils";
import { ApiError, api, buildUrl, onUnauthorized, readCookie } from "./client";

afterEach(() => {
  vi.unstubAllGlobals();
  document.cookie = "csrf_access_token=; expires=Thu, 01 Jan 1970 00:00:00 GMT; path=/";
});

describe("readCookie", () => {
  it("finds a cookie among several and decodes it", () => {
    expect(readCookie("csrf_access_token", "a=1; csrf_access_token=abc%3D%3D; b=2")).toBe("abc==");
    expect(readCookie("missing", "a=1")).toBeNull();
  });
});

describe("buildUrl", () => {
  it("drops empty query values and encodes the rest", () => {
    expect(buildUrl("/public/search", { from: "A B", to: "C&D", x: "", y: undefined })).toBe("/api/public/search?from=A+B&to=C%26D");
    expect(buildUrl("/health")).toBe("/api/health");
  });
});

describe("request", () => {
  it("sends credentials on every request and no CSRF header on GET", async () => {
    document.cookie = "csrf_access_token=tok123; path=/";
    const { calls } = mockFetch({ "GET /public/routes": { routes: [] } });
    await api.get("/public/routes");
    expect(calls[0].credentials).toBe("include");
    expect(calls[0].headers["X-CSRF-TOKEN"]).toBeUndefined();
  });

  it.each(["POST", "PUT", "PATCH", "DELETE"])("copies the csrf_access_token cookie into X-CSRF-TOKEN on %s", async (method) => {
    document.cookie = "csrf_access_token=tok123; path=/";
    const { calls } = mockFetch({ [`${method} /admin/x`]: { ok: true } });
    const fn = { POST: api.post, PUT: api.put, PATCH: api.patch, DELETE: api.del }[method]!;
    await fn("/admin/x", method === "DELETE" ? undefined : { a: 1 });
    expect(calls[0].method).toBe(method);
    expect(calls[0].headers["X-CSRF-TOKEN"]).toBe("tok123");
    expect(calls[0].credentials).toBe("include");
  });

  it("turns the API error body into an ApiError with the server's message", async () => {
    mockFetch({ "POST /admin/recommendations/1/approve": () => ({ status: 409, body: { error: { code: "rule_violation", message: "Bus 7 is unavailable on 2026-12-01" } } }) });
    const err = (await api.post("/admin/recommendations/1/approve").catch((e: ApiError) => e)) as ApiError;
    expect(err).toBeInstanceOf(ApiError);
    expect(err.status).toBe(409);
    expect(err.code).toBe("rule_violation");
    expect(err.message).toBe("Bus 7 is unavailable on 2026-12-01");
  });

  it("exposes 422 field errors", async () => {
    mockFetch({
      "POST /public/complaints": () => ({ status: 422, body: { error: { code: "validation_error", message: "Invalid request", details: [{ field: "description", message: "too short" }] } } }),
    });
    const err = (await api.post("/public/complaints", {}).catch((e: ApiError) => e)) as ApiError;
    expect(err.fieldErrors).toEqual([{ field: "description", message: "too short" }]);
  });

  it("notifies listeners when an admin call returns 401, not for public calls", async () => {
    const spy = vi.fn();
    const off = onUnauthorized(spy);
    mockFetch({ "GET /admin/fleet": () => ({ status: 401, body: { error: { code: "unauthorized", message: "Authentication required" } } }) });
    await api.get("/admin/fleet").catch(() => undefined);
    await api.get("/public/whatever").catch(() => undefined);
    expect(spy).toHaveBeenCalledTimes(1);
    off();
  });

  it("reports a network failure as an ApiError with status 0", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    const err = (await api.get("/health").catch((e: ApiError) => e)) as ApiError;
    expect(err.status).toBe(0);
    expect(err.message).toMatch(/Cannot reach the server/);
  });
});
