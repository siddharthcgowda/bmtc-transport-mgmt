# frontend/

React + TypeScript web interface (**Milestone 6**): passenger pages (no login) and an `/admin`
area for administrators. It uses only the REST API in [`docs/API.md`](../docs/API.md).

Stack: React 18 · TypeScript (strict) · Vite 6 · MUI 6 · Recharts 2 · React Router 7 ·
Vitest 4 + Testing Library (decision D32).

## Run it

Prerequisites: Node.js 20+ (tested with Node 22 / npm 10), and the API running on port 5000
(see the repository [README](../README.md)).

```bash
cd frontend
npm ci                      # .npmrc sets legacy-peer-deps (D32)
npm run dev                 # http://127.0.0.1:5173
```

The dev server proxies `/api` to `http://127.0.0.1:5000`, so the session cookies are first-party
(D33). Use `VITE_PROXY_TARGET=http://host:port npm run dev` if the API runs elsewhere. To call the
API directly from another origin instead, set `VITE_API_BASE_URL` in `frontend/.env.local` (e.g. `http://127.0.0.1:5000/api`)
and add the frontend origin to `CORS_ORIGINS` in the repository `.env`.

Administrator accounts are created with `python -m backend.manage create-admin` (no default
credentials).

| Command | Purpose |
|---|---|
| `npm run dev` | development server with hot reload |
| `npm run build` | type check (`tsc --noEmit`) and production build into `dist/` |
| `npm run typecheck` | TypeScript type check only |
| `npm run preview` | serve `dist/` on http://127.0.0.1:4173 (also proxies `/api`) |
| `npm test` | Vitest unit and component tests (no API needed) |
| `npm run smoke` | Playwright smoke test of key pages against the running app and API |

### Smoke test

```bash
# API on :5000 and `npm run dev` on :5173 must be running
BMTC_ADMIN_USER=<name> BMTC_ADMIN_PASSWORD=<password> npm run smoke
```

Read-only by default (admin pages are skipped without credentials). `SMOKE_MUTATE=1` also submits
and tracks a complaint and generates a recommendation, checks that the allocation did not change,
then rejects it; it never approves. `SMOKE_SCREENSHOTS=<dir>` saves a screenshot of every page;
`SMOKE_BASE_URL` targets another server (e.g. `http://127.0.0.1:4173` for `npm run preview`). The
script uses the globally installed Playwright (`require('playwright')`).

## Pages

| Path | Page | API |
|---|---|---|
| `/` | home | — |
| `/routes` | route list with filter | `GET /public/routes` |
| `/routes/:routeNo` | ordered stops in both directions, timetable (weekday / Saturday / Sunday, next departures), typical crowding by time band | `GET /public/routes/{no}`, `…/timetable`, `…/crowding` |
| `/search` | stop-to-stop search with stop suggestions, travel time and fare | `GET /public/stops`, `GET /public/search` |
| `/fare` | stop-count fare quote (409 shown if the destination is not after the boarding stop) | `GET /public/fare` |
| `/complaints/new` | complaint or feedback form → tracking code | `POST /public/complaints` |
| `/complaints/track/:code` | status and history | `GET /public/complaints/{code}` |
| `/admin/login` | administrator login; logout from the top bar | `POST /auth/login`, `POST /auth/logout`, `GET /auth/me` |
| `/admin` | dashboard for a date | `GET /admin/dashboard` |
| `/admin/fleet` | fleet status by date, filters | `GET /admin/fleet` |
| `/admin/allocations` | allocation by date, buses per route vs minimum; manual set / move / remove / swap | `GET/PUT/DELETE /admin/allocations…`, `POST …/swap` |
| `/admin/history` | allocation history with acting admin | `GET /admin/allocation-history` |
| `/admin/maintenance` | records, new maintenance or breakdown (shows conflicting allocations), retire / reactivate a bus | `GET/POST /admin/maintenance`, `GET/PATCH /admin/buses` |
| `/admin/demand` | daily passengers and standee-trips, crowding by route, time-band profile | `GET /admin/demand`, `GET /admin/overcrowding` |
| `/admin/models` | model comparison, feature importance, error by route, model versions, forecasts vs actuals, run a forecast | `GET /admin/ml/…`, `POST /admin/ml/forecasts` |
| `/admin/recommendations` | generate (PENDING only), list with filters | `POST/GET /admin/recommendations` |
| `/admin/recommendations/:id` | per-route comparison, optimizer explanation, edit / add / remove lines, approve (confirmation), reject | `GET …/{id}`, `PATCH/DELETE …/lines/{bus}`, `POST …/approve`, `POST …/reject` |
| `/admin/complaints` | filtered list, detail with contact details, status changes | `GET/PATCH /admin/complaints…` |
| `/admin/settings` | service policy, minimum service, fare slabs (synthetic), bus type, time bands | `GET /admin/policy`, `PATCH /admin/policy/{type}`, `PATCH /admin/fare-slabs/{id}` |

## Rules the interface follows

- Requests are sent with `credentials: "include"`; on every POST/PUT/PATCH/DELETE the
  `csrf_access_token` cookie is copied into `X-CSRF-TOKEN` (`src/api/client.ts`, D34).
- API error messages are shown as returned; 409 responses are titled "Rejected by a database rule"
  and carry the trigger or procedure message.
- **Generating a recommendation never changes allocations.** Approving is an explicit action with a
  confirmation dialog that stays disabled until the admin confirms the review (D36).
- Synthetic data and the illustrative synthetic fares are labelled wherever they appear (D35).

## Layout

```
frontend/
├── index.html, vite.config.ts, tsconfig.json, .npmrc
├── scripts/smoke.cjs          Playwright smoke test
└── src/
    ├── api/                   fetch client (CSRF, errors), endpoint functions, response types
    ├── auth/                  session context and admin route guard
    ├── components/            layouts, error alert, confirm dialog, data labels, chart card…
    ├── lib/                   formatting, timetable helpers, data-loading hook, chart colours
    ├── pages/public/          passenger pages
    ├── pages/admin/           admin pages
    └── test/                  test setup, fetch mock, page tests
```
