# The React frontend {#frontend}

The frontend is a **single-page application** (SPA): the browser downloads one HTML page and a bundle of JavaScript once, and from then on the JavaScript draws every screen and fetches data from the API as JSON. This chapter explains the stack, the structure of the code, how it talks to the API safely, how it manages state and asynchronous data, and how the two most important screens — the recommendation review and the allocation editor — are built.

## The stack

| Piece | Version | Role |
|---|---|---|
| React | 18.3 | UI library: components, state, effects |
| TypeScript | 5.9, `strict` | Static types for all code; build fails on type errors |
| Vite | 6 | Dev server with hot reload; production bundler (Rollup) |
| React Router | 7.18 | Client-side routing: URL → component |
| MUI (Material UI) | 6 | Ready-made accessible components: tables, dialogs, forms, layout grid |
| Recharts | 2 | SVG charts built from React components |
| Vitest + Testing Library + jsdom | 4 / 16 / 26 | Unit and component tests in a simulated DOM |

Exact versions are pinned in `package.json` and `package-lock.json` (D32). React Router 7 and Vitest 4 were chosen over the older majors because those had open security advisories; `npm audit` reports zero vulnerabilities.

> [!NOTE] React in one paragraph
> A React **component** is a function that receives **props** and returns a description of UI (JSX). It may hold **state** (`useState`), and when state or props change React calls the function again and updates only the parts of the page that differ. **Effects** (`useEffect`) run after rendering, for work such as fetching data; their dependency list says when to re-run. **Context** passes a value (such as "the logged-in user") to every component below a provider without threading props by hand. Everything in this chapter is built from these four ideas.

## Code layout

```text
frontend/src/
  main.tsx             createRoot → <StrictMode><ThemeProvider><BrowserRouter><App/>
  App.tsx              the route table (public and admin)
  theme.ts             MUI theme (colours, typography)
  api/client.ts        fetch wrapper: credentials, CSRF header, ApiError, 401 listeners
  api/endpoints.ts     one typed function per API endpoint (publicApi, authApi, adminApi)
  api/types.ts         TypeScript interfaces for API responses
  auth/AuthContext.tsx session state: user, checking, login(), logout()
  auth/RequireAdmin.tsx route guard: redirect to /admin/login
  components/          layouts, ConfirmDialog, DataNotice chips, ChartCard, StatCard, StatusChip, ...
  lib/useAsync.ts      data-loading hook that ignores stale responses
  lib/format.ts, time.ts, chartColors.tsx
  pages/public/        8 pages: Home, Routes, RouteDetail, Search, Fare, ComplaintForm, TrackComplaint, NotFound
  pages/admin/         12 pages: Login, Dashboard, Fleet, Allocations, History, Maintenance, Demand,
                                 Models, Recommendations, RecommendationDetail, Complaints, Settings
  test/                Vitest page tests and helpers
```

@fig frontend_tree.png | The component tree. Public pages share a layout and need no session; every admin page sits under AuthProvider and the RequireAdmin guard. | 0.85

## Routing

`App.tsx` is a declarative map from URL to component:

```tsx
<Routes>
  <Route element={<PublicLayout />}>
    <Route index element={<HomePage />} />
    <Route path="routes" element={<RoutesPage />} />
    <Route path="routes/:routeNo" element={<RouteDetailPage />} />
    ...
    <Route path="*" element={<NotFoundPage />} />
  </Route>
  <Route path="admin/*" element={<AuthProvider><AdminRoutes /></AuthProvider>} />
</Routes>
```

A route with `element` but no `path` is a **layout route**: `PublicLayout` renders the header, the "not an official BMTC service" footer and an `<Outlet />` where the matched child appears. `:routeNo` is a **URL parameter**, read in the page with `useParams()`.

The admin tree is nested one level more:

```tsx
function AdminRoutes() {
  return (
    <Routes>
      <Route path="login" element={<LoginPage />} />
      <Route element={<RequireAdmin />}>
        <Route element={<AdminLayout />}>
          <Route index element={<DashboardPage />} />
          <Route path="recommendations/:id" element={<RecommendationDetailPage />} />
          ...
```

Two design choices are visible here. `AuthProvider` wraps **only** `/admin/*`, so a passenger browsing timetables never triggers a session check against the API (D34). And `RequireAdmin` is itself a layout route: it either renders its children through `<Outlet />` or redirects.

## Talking to the API: `client.ts`

Every request goes through one function, `request()`. Its responsibilities mirror the API's security design:

```ts
export async function request<T>(method: string, path: string, opts = {}): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (opts.body !== undefined) headers["Content-Type"] = "application/json";
  if (MUTATING.has(method)) {
    const csrf = readCookie("csrf_access_token");
    if (csrf) headers["X-CSRF-TOKEN"] = csrf;
  }
  let resp: Response;
  try {
    resp = await fetch(buildUrl(path, opts.query), {
      method, headers, credentials: "include",
      body: opts.body !== undefined ? JSON.stringify(opts.body) : undefined,
    });
  } catch {
    throw new ApiError(0, "network_error", "Cannot reach the server. Is the API running?");
  }
  ...
  if (!resp.ok) {
    const err = data?.error;
    const e = new ApiError(resp.status, err?.code ?? "http_error", err?.message ?? `Request failed (HTTP ${resp.status})`, err?.details);
    if (resp.status === 401 && path.startsWith("/admin")) unauthorizedListeners.forEach((fn) => fn());
    throw e;
  }
  return data as T;
}
```

- **`credentials: "include"`** makes the browser send the HttpOnly session cookie. JavaScript never sees the JWT itself.
- **Double-submit CSRF.** For POST, PUT, PATCH and DELETE the readable `csrf_access_token` cookie is copied into the `X-CSRF-TOKEN` header. A malicious site can make the browser *send* cookies, but it cannot *read* them, so it cannot produce the matching header (Chapter 15).
- **One error type.** Network failures, non-JSON bodies and API errors all become an `ApiError` with `status`, `code`, `message` and optional `details`. Because the API passes trigger messages through on 409, a page can show "Bus 120 is unavailable on 2026-12-01 (BREAKDOWN)" verbatim. `fieldErrors` exposes 422 details for forms.
- **Session expiry.** A 401 on an admin path notifies listeners; `AuthProvider` is one, and clears the user, which makes `RequireAdmin` redirect to the login page.

`endpoints.ts` then wraps each endpoint in a typed function — for example `adminApi.approve(id)` is `api.post<{ recommendation: RecommendationHeader }>(\`/admin/recommendations/${id}/approve\`)` — so pages never build URLs by hand and the compiler checks response shapes against `types.ts`.

### Why same-origin in development

In development the SPA runs on `http://127.0.0.1:5173` (Vite) and Flask on port 5000. If the browser called port 5000 directly, the cookies would belong to another origin and the CSRF cookie would not be readable by the page's JavaScript. Instead the SPA calls `/api/...` on its own origin and Vite forwards it:

```ts
server: { host: "127.0.0.1", port: 5173, strictPort: true,
          proxy: { "/api": { target, changeOrigin: false } } },
```

From the browser's point of view everything is first-party (D33). In production the same arrangement is achieved by serving the built files and the API behind one web server or reverse proxy.

## Session state: `AuthContext` and `RequireAdmin`

```tsx
export function AuthProvider({ children }) {
  const [user, setUser] = useState<User | null>(null);
  const [checking, setChecking] = useState(true);
  useEffect(() => {
    let alive = true;
    authApi.me()
      .then((r) => alive && setUser(r.user))
      .catch(() => alive && setUser(null))
      .finally(() => alive && setChecking(false));
    const off = onUnauthorized(() => setUser(null));
    return () => { alive = false; off(); };
  }, []);
  ...
}
```

Because the token is HttpOnly, the SPA cannot inspect it to decide whether the user is logged in. It asks the server: `GET /api/auth/me` succeeds with the user or fails with 401. While that request is in flight, `checking` is true and the guard shows "Checking session…" rather than flashing the login page.

The `alive` flag and the cleanup function handle a subtle React rule: if the component unmounts before the request finishes, calling `setUser` afterwards would update a component that no longer exists. The cleanup also unsubscribes the 401 listener.

```tsx
export default function RequireAdmin() {
  const { user, checking } = useAuth();
  const loc = useLocation();
  if (checking) return <Loading label="Checking session…" />;
  if (!user) return <Navigate to="/admin/login" replace state={{ from: loc.pathname + loc.search }} />;
  return <Outlet />;
}
```

The redirect stores where the administrator was going in `state.from`, and the login page navigates back there after success. `replace` avoids leaving the protected URL in the history, so "Back" does not bounce between the page and the login form.

> [!WARN] The guard is a convenience, not security
> `RequireAdmin` only decides what the *browser* shows. Anyone can edit JavaScript in their own browser. Real protection is on the server: every admin endpoint is wrapped in `@admin_required`. The client-side guard exists for user experience.

## Loading data: `useAsync`

Most pages fetch data when they appear and again when a filter changes. `useAsync` packages that pattern:

```ts
export function useAsync<T>(fn: () => Promise<T>, deps: unknown[], enabled = true): AsyncState<T> {
  const [data, setData] = useState<T>();
  const [error, setError] = useState<ApiError>();
  const [loading, setLoading] = useState<boolean>(enabled);
  const [tick, setTick] = useState(0);
  const seq = useRef(0);

  useEffect(() => {
    if (!enabled) { setLoading(false); return; }
    const mine = ++seq.current;
    setLoading(true); setError(undefined);
    fn()
      .then((d) => { if (mine === seq.current) setData(d); })
      .catch((e) => { if (mine === seq.current) setError(toApiError(e)); })
      .finally(() => { if (mine === seq.current) setLoading(false); });
  }, [...deps, tick, enabled]);

  const reload = useCallback(() => setTick((t) => t + 1), []);
  return { data, error, loading, reload };
}
```

The interesting line is `const mine = ++seq.current`. Suppose an administrator picks 1 November and then, quickly, 2 November. Two requests are in flight; nothing guarantees they finish in order. If the 1 November response arrived *last*, a naive hook would display November 1 data under a November 2 heading. Each effect run takes a sequence number; a response is applied only if its number is still the latest. Older responses are silently dropped. This is the client-side twin of the "check before you act" idea from Chapter 7.

Other details:

- **`enabled`** lets a page wait for an input. The recommendation page loads the fleet only once it knows the target date: `useAsync(() => adminApi.fleet(target), [target], Boolean(target))`.
- **`reload()`** bumps `tick`, a dependency, to re-run the fetch after a mutation (for example after approving).
- `useRef` is used for the counter because changing it must not cause a re-render.

## Dates in the URL: `useAdminDate`

Admin pages are about a date. The selected date lives in the query string (`/admin/allocations?date=2026-12-01`) rather than in component state:

```ts
export function useAdminDate(): [string, (d: string) => void] {
  const [params, setParams] = useSearchParams();
  const date = params.get("date") ?? "";
  const set = (d: string) => { ...setParams(next, { replace: true }); };
  return [date, set];
}
```

The date therefore survives a reload, can be bookmarked or shared, and is preserved when moving between pages. An empty date means "let the API choose": the API returns the latest allocated day (or the last 28 days for ranges), and the page displays the date the API actually used (D37). With synthetic data ending in November 2026, a page that defaulted to "today" would mostly show nothing.

## The public site

The passenger pages are read-only views over the public endpoints.

@fig shots/03-route-stops.jpg | Route detail, stops tab: the canonical stop pattern of each direction. The reference-data chip states the source (bmtc-gtfs, ODbL). | 0.9

@fig shots/05-route-crowding.jpg | Route detail, crowding tab: typical crowding by time band and direction, from synthetic trip loads, with the synthetic-data chip. | 0.9

| Page | Endpoint(s) | Notes |
|---|---|---|
| Routes | `GET /public/routes` | Table with service type, terminals, distance |
| Route detail | `/routes/:no`, `/timetable`, `/crowding` | Tabs: stops, timetable by day type, crowding |
| Search | `/stops?q=`, `/search` | `StopAutocomplete` for both stops; results from `sp_routes_between_stops` |
| Fare | `/routes`, `/routes/:no`, `/fare` | Pick route, direction, boarding and alighting stop; synthetic-fare notice |
| Complaint form | `POST /public/complaints` | Field-level 422 errors shown under inputs; tracking code on success |
| Track complaint | `GET /public/complaints/:code` | Status timeline only (no personal data) |

@fig shots/07-fare-quote.jpg | Fare quote. The fare is synthetic (stop-count slabs, D14) and every fare carries a notice saying so. | 0.9

@fig shots/08-complaint-form.jpg | Complaint form. Passengers do not log in; the API validates the route and bus against MySQL and returns a tracking code. | 0.9

### Provenance everywhere (D35)

Academic honesty is built into the components in `DataNotice.tsx`: `ReferenceChip` ("Reference data (bmtc-gtfs, ODbL)") for routes, stops and timetables; `SyntheticChip` and `SyntheticNotice` for anything operational (crowding, demand, fleet, complaints, ML, recommendations); `FareNotice` on every fare. The page tests assert that these labels appear, so a future change cannot silently remove them.

## The administrator console

@fig shots/11-dashboard.jpg | The dashboard for the latest allocated day: fleet by availability, passengers and standee-trips, the most crowded routes, pending recommendations and allocation conflicts. | 0.92

### Allocations

@fig shots/13-allocations.jpg | Allocation editor: per-route counts against minimum service, and the bus-by-bus allocation with Allocate, Swap and Remove actions and a per-row route selector to move a bus. | 0.92

The allocations page shows, for the chosen date, the per-route bus count against `v_route_min_service`, and every allocated bus. Actions map one-to-one onto endpoints: allocate, or move a bus by changing its row's route selector (`PUT`), remove (`DELETE`, with confirmation), swap (`POST …/swap`). The page does **not** pre-validate availability — the database would have the final word anyway — but it flags lines whose bus has become unavailable and shows the API's 409 message when an action is refused (D45). If the API reports `day_operated`, the page is read-only with an explanation.

### Recommendations: the review workflow

This is the screen where the project's central rule — *the optimizer advises, a human decides* — becomes an interface.

@fig shots/18-recommendation-detail.jpg | Recommendation detail: header and status, the per-route comparison (current vs recommended buses and standee-trips), and the editable bus lines. | 0.92

The list page's "Generate" button calls exactly one endpoint, `POST /api/admin/recommendations`; a unit test asserts that nothing else (in particular no approval) is called (D36). The detail page loads three things in parallel with `useAsync`: the recommendation, the route list (for the line editor's route selector) and the fleet status for the target date. From the fleet it derives which lines use buses that are no longer available:

```tsx
const availability = useMemo(() => new Map((fleet.data?.buses ?? []).map((b) => [b.bus_id, b.availability])), [fleet.data]);
const unavailable = lines.filter((l) => (availability.get(l.bus_id) ?? "AVAILABLE") !== "AVAILABLE");
```

If that list is non-empty a warning explains that approval will be refused until those buses are taken out — the race of Chapter 7 (Race 4), surfaced before the administrator even tries.

The approval dialog is the most carefully designed interaction in the application:

```tsx
<ConfirmDialog open={approveOpen} title={`Approve recommendation ${h.recommendation_id}?`}
               confirmLabel="Approve and replace allocation" confirmColor="success"
               busy={busy} disabled={!reviewed} ...>
  <Typography gutterBottom>
    Approving <strong>replaces the official allocation for {fmtDate(h.target_date)}</strong> with these
    {lines.length} bus lines, in one database transaction (<code>sp_approve_recommendation</code>). If any rule
    fails — for example a bus has broken down since, or the day has already operated — nothing changes and the
    database message is shown.
  </Typography>
  <FormControlLabel control={<Checkbox checked={reviewed} onChange={(e) => setReviewed(e.target.checked)} />}
                    label="I have reviewed the per-route comparison and the bus lines." />
  <ErrorAlert error={err} />
</ConfirmDialog>
```

@fig shots/20-approve-confirmation.jpg | The approval dialog. The confirm button stays disabled until the "I have reviewed…" box is ticked; the text states exactly what will be replaced. | 0.8

Notice what the dialog does: it names the consequence ("replaces the official allocation for 1 Dec"), the mechanism (one transaction), and what happens on failure (nothing changes, the database message is shown). The confirm button is disabled until the checkbox is ticked, and while the request runs (`busy`) both buttons are disabled and the dialog cannot be dismissed, preventing double submission. If the API refuses, the error appears *inside* the dialog, next to the action that caused it.

@fig shots/19-optimizer-explanation.jpg | The optimizer explanation (from MongoDB `optimization_runs`): per-route expected standee-trips, the upper-bound what-if and the marginal value of one more bus. | 0.92

### Charts that can be read by everyone (D38)

```ts
export const SERIES = ["#257de0", "#f47230", "#00b894"] as const;
export const legendText = (value: string) => <span style={{ color: "#191919" }}>{value}</span>;
```

Charts use a fixed categorical order from a palette checked for colour-vision deficiency. Each chart has **one** y-axis (passengers and standee-trips, which differ by orders of magnitude, are separate charts rather than a dual-axis chart that invites false comparisons). Legend text is drawn in the normal text colour, with the swatch carrying the identity. And every chart is accompanied on its page by a **table of the same numbers** (`ChartCard` itself is only a titled, responsive frame), which serves screen readers, printing, and anyone who wants exact values.

@fig shots/16-forecasts-vs-actuals.jpg | Forecasts vs actuals on the models page, with prediction intervals; the same numbers are available as a table. | 0.92

## Accessibility and robustness checklist

- MUI components provide keyboard focus and ARIA roles; dialogs have `aria-labelledby` pointing at their title.
- Per-row selects in tables have explicit accessible names ("Route for KA-…", using the bus registration) so screen-reader users know which row they are editing; these were added after the browser tests found ambiguous labels (D45).
- Every error path produces a visible message: network failure, 401 (redirect), 409/422 (message), 500 (generic).
- `StrictMode` in development runs effects twice to expose missing cleanups — one reason `useAsync` and `AuthProvider` handle cancellation explicitly.
- The production build is split into vendor chunks (`react`, `mui`, `charts`) so the browser can cache libraries separately from application code.

> [!EX] Exercise
> Open the browser's developer tools on the admin console, approve a recommendation for a day that has already operated, and look at the network request: status, response body, and the request's `X-CSRF-TOKEN` header. Then find the line in `client.ts` that produced the header and the line in `errors.py` that produced the status.

> [!Q] Check your understanding
> 1. Why can the SPA not decide whether the user is logged in by reading the JWT, and what does it do instead?
> 2. Describe the bug that `seq` in `useAsync` prevents, with a concrete sequence of events.
> 3. Why does `AuthProvider` wrap only the `/admin/*` routes?
> 4. Why is the selected date kept in the URL rather than in `useState`?
> 5. List three things the approval dialog does to prevent an accidental or uninformed approval.
