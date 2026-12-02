import { CssBaseline, ThemeProvider } from "@mui/material";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes } from "react-router";
import { vi } from "vitest";
import { theme } from "../theme";

export interface Call {
  method: string;
  url: string;
  headers: Record<string, string>;
  body: unknown;
  credentials?: RequestCredentials;
}

type Handler = (call: Call) => { status?: number; body?: unknown } | undefined;

/**
 * Replaces global fetch. `routes` maps "METHOD /path" (path without query, after /api) to a
 * response or a handler. Unmatched requests return 404. Every call is recorded.
 */
export function mockFetch(routes: Record<string, unknown | Handler>) {
  const calls: Call[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    const method = (init?.method ?? "GET").toUpperCase();
    const call: Call = {
      method,
      url,
      headers: (init?.headers ?? {}) as Record<string, string>,
      body: init?.body ? JSON.parse(String(init.body)) : undefined,
      credentials: init?.credentials,
    };
    calls.push(call);
    const path = url.replace(/^\/api/, "").split("?")[0];
    const r = routes[`${method} ${path}`];
    let res: { status?: number; body?: unknown } | undefined;
    if (typeof r === "function") res = (r as Handler)(call);
    else if (r !== undefined) res = { status: 200, body: r };
    if (!res) res = { status: 404, body: { error: { code: "not_found", message: `No mock for ${method} ${path}` } } };
    const status = res.status ?? 200;
    return new Response(res.body === undefined ? "" : JSON.stringify(res.body), { status, headers: { "Content-Type": "application/json" } });
  });
  vi.stubGlobal("fetch", fn);
  return { calls, fn };
}

export function renderAt(ui: ReactElement, { path = "/", route = "/" }: { path?: string; route?: string } = {}) {
  return render(
    <ThemeProvider theme={theme}>
      <CssBaseline />
      <MemoryRouter initialEntries={[route]}>
        <Routes>
          <Route path={path} element={ui} />
          <Route path="*" element={<div>other page</div>} />
        </Routes>
      </MemoryRouter>
    </ThemeProvider>,
  );
}

/** A handler returning the API's error envelope with the given status. */
export const apiError = (status: number, message: string, code = "rule_violation", details?: unknown) => () => ({
  status,
  body: { error: { code, message, ...(details ? { details } : {}) } },
});
