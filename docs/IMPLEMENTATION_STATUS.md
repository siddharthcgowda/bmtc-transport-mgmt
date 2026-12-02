# Implementation Status — checkpoint after Milestone 7

**Status:** Milestones 0–7 are complete and on `main`. **Next:** Milestone 8 (documentation & release), not started.
Last implementation commit: `523b646` (Milestone 7). This checkpoint document is committed on top of it.

## Milestones

| # | Milestone | Status | Commit on `main` | Key outputs |
|---|---|---|---|---|
| 0 | Project foundation | ✅ | `89db954` | layout, README, Docker Compose, architecture, decision register |
| 1 | Database | ✅ | `6d20f1e` | 27 tables, views, triggers, procedures and functions, MongoDB validators, ER diagram, normalization notes |
| 1b | Reference research | ✅ | `c5159ff` | 20 real routes (bmtc-gtfs, ODbL), stops, stop order, timetable; source register |
| 2 | Synthetic data | ✅ | `5666268` (scheduler fixed in `6364400`) | reproducible six-month generator, loader, 39-check validator |
| 3 | ML demand prediction | ✅ | `5c5caa9` | baselines, Random Forest and HistGB; leakage-safe features; model registry in MySQL and MongoDB |
| 4 | Allocation optimizer | ✅ | `6364400` | two-stage ILP (PuLP 2.9 + CBC), PENDING recommendations, backtest against current practice |
| 5 | Backend API | ✅ | `8057983` | Flask REST API (43 endpoints), JWT cookie + CSRF, admin CLI |
| 6 | Frontend | ✅ | `a46e17d` | React + TypeScript (Vite, MUI, Recharts) passenger site and admin area on the existing API; Vitest tests, Playwright smoke script |
| 7 | Integration & testing | ✅ | `523b646` | isolated end-to-end stack; system integration suite (pytest over HTTP + DB checks) and browser suite (Playwright); SQL demonstration script; 7 integration fixes |
| 8 | Documentation & release | ⏳ next | — | final docs, screenshots, demo guide, GitHub release |

Feature branches (`feature/datagen`, `feature/ml`, `feature/optim`, `feature/backend`, `feature/frontend`,
`feature/integration`) were
fast-forwarded into `main` and are kept on GitHub for history.

**Tests (all passing at this checkpoint)** — details and commands in [`TESTING.md`](TESTING.md):

| Suite | Command | Result |
|---|---|---|
| Database, generator, ML, optimizer, API | `python -m pytest` | **232 passed** (141 + 14 + 13 + 21 + 43) |
| Frontend unit/component | `cd frontend && npm test` | **43 passed**; `npm run build` (strict type check + build) passes; `npm audit`: 0 vulnerabilities (also in `e2e/`) |
| System integration (full dataset, HTTP + MySQL/MongoDB checks, SQL demo) | `python e2e/run.py --only api` | **19 passed** |
| Browser end-to-end (production build, Chromium) | `python e2e/run.py --only browser` | **15 passed** |
| SQL demonstration | `python db/demo/run_demo.py` | 24 statements, 0 problems, rolled back |
| Frontend smoke script (M6) | `cd frontend && npm run smoke` | 10/10 read-only checks (no admin account in the application DB) |

Separately, 50 reference-data checks and 39 data-validation checks pass. `python e2e/run.py` runs
both end-to-end suites in about 2–3 minutes.

## Milestone 7 summary

- **Isolated end-to-end stack (D41):** the full dataset is cloned into `bmtc_e2e` (MySQL + MongoDB),
  a throw-away admin is created, Flask (:5001) and the production frontend build (:4174) are started,
  both suites run, and everything is dropped. The application databases are only read.
- **Workflows covered end to end:** passenger route search, timetable and fares; complaint submission,
  tracking and admin resolution; admin authentication, CSRF and dashboard; demand forecast with the
  deployed model → optimizer recommendation → edit / reject / approve; breakdown after generation;
  operated days; manual allocation and swap. **The official allocation is shown to change only after an
  explicit approval** (checksums of `daily_allocation` and its audit trail before and after every
  other step; exact match with the recommendation lines after approval; no other day touched).
- **Integration findings fixed** (all with tests): clear 409 messages for operated days and a
  `day_operated` flag (D43); planning days after the data (calendar rows added, fleet listed) (D44);
  UI flags for unavailable buses, read-only operated days, dialog reset, accessible names (D45).
  Small, tested backend changes; **no schema change**. Full list in `TESTING.md`.
- **SQL demonstration script** `db/demo/sql_demo.sql` with a rolled-back runner (D46).
- New decisions **D41–D46**; new limitations 47–51.

## Milestone 6 summary

## Milestone 6 summary

- **Passenger pages (no login):** route list; route detail with ordered stops in both directions,
  timetable by day type with next departures, typical crowding by time band (chart + table);
  stop-to-stop search with stop suggestions and fares; fare quote; complaint submission and tracking.
- **Admin pages (login):** login/logout; dashboard; fleet status by date; allocations by date with
  manual set / move / remove / swap; allocation history; maintenance (with conflicting allocations)
  and bus retire/reactivate; demand and overcrowding charts; ML models, latest run metrics, forecasts
  vs actuals and running a forecast; recommendations (generate, list, detail with per-route
  comparison and optimizer explanation, edit/add/remove lines, approve with confirmation, reject);
  complaint management; policy and fare-slab settings.
- **No backend or database change was needed** (D40). The dev server proxies `/api` (D33); requests
  carry cookies and the CSRF header (D34); synthetic data and fares are labelled (D35); approval needs
  an explicit, confirmed action and generation never touches allocations (D36).
- New decisions **D32–D40** (for review: D32 stack/versions). New limitations 42–46.

## Key results (synthetic data)

- **Demand forecast (November test month):** Random Forest error 715 passengers per route-day
  (7.3 % of demand), 22 % lower than the best baseline.
- **Optimizer vs current practice (November, independent re-simulation):** 21.7 % fewer standee-trips
  using all available buses, not worse on any of the 30 days; 6.5 % fewer with the same fleet size.

## Decisions awaiting the team's review

Decisions D11–D15 were approved explicitly. The following were taken during implementation and are
marked "for review" in [`DECISIONS.md`](DECISIONS.md):

| ID | Decision | Why it matters |
|---|---|---|
| **D22** | **Uneven-loading term added to the approved band model** (20 trip-load quantiles) | **Changes the approved optimizer formulation.** Without it the model sees only 39 % of simulated crowding (81 % with it) |
| D27 | Generator scheduler fixed to even headways; data regenerated, models retrained | Changed Milestone 2 code and data |
| D16–D18 | Trips generated from the allocation; synthetic operating policy (headways, layover, time bands); "current practice" planner | Synthetic assumptions behind the dataset |
| D19–D21 | ML setup, selection by validation error, storage of ML outputs | |
| D23–D24 | Optimizer inputs from the 28 days before the target date; definition of status quo and deployed model | |
| D25–D26, D28–D31 | PuLP pin, recommendations-only rule, API conventions, session security, who may change allocations, complaint workflow | Implemented; recorded for completeness |
| D32 | Frontend library versions: React 18, MUI 6, Recharts 2, React Router 7, Vite 6, Vitest 4; `.npmrc` `legacy-peer-deps` | Pins the approved stack to specific majors |
| D33–D40 | Dev proxy, browser session handling, provenance labels, approval UX, admin dates, charts, frontend testing, no backend change | Implemented in M6; recorded for completeness |
| D43–D44 | API changes from the integration pass: explicit operated-day 409s and `day_operated`; calendar rows added for planning days, fleet for days not yet in the calendar | Small behaviour changes to the approved API (documented in `API.md`) |
| D41–D42, D45–D46 | End-to-end isolation and layers, frontend fixes, SQL demo | Implemented in M7; recorded for completeness |

## Known issues and limitations to remember

Full list: [`LIMITATIONS.md`](LIMITATIONS.md) (51 items). Most relevant when resuming:

- `flask run` is a development server only; no production WSGI or HTTPS configuration.
- The login rate limiter is in memory (per process).
- Optimizer estimates are approximate. The simulation in the backtest is the better guide, and all
  validation is inside the synthetic world.
- The ML model forecasts one day ahead only. Forecasting a date after the data adds that date to
  `calendar_date`.
- The generated dataset (~215 MB), trained models and backtest output are **not in Git**; they are
  rebuilt deterministically (steps below).
- **PuLP must stay at 2.9.0** (newer versions no longer bundle the CBC solver).
- On Debian-based Python, `pip install` of Flask may fail on the system `blinker`; use
  `pip install --ignore-installed blinker -r backend/requirements.txt`.
- Admin CRUD for routes, stops, route stops and staff, an audit-log viewer and a stop map have no
  API endpoints and therefore no pages (limitation 42).
- Edited recommendations are not re-scored; the page shows new bus counts but the optimizer's
  original standee-trip estimates (limitation 44).
- End-to-end suites need Docker, the full dataset, models and Node dependencies; desktop Chromium
  only; no CI, load or security testing (limitations 47–51).

## State of the local environment at the pause

The development container is temporary; nothing below is in Git.

- **Unchanged by Milestone 7:** the end-to-end runs used the `bmtc_e2e` clone, which was dropped;
  the SQL demo was rolled back. The only traces are advanced AUTO_INCREMENT counters.
- **MySQL `bmtc_ttmc`:** rebuilt from scratch for Milestone 6 (deterministic, same results): the full
  dataset; 4 model versions; demand predictions for November and 1 December 2026;
  **one PENDING recommendation (id 1, 1 December)** created by the optimizer, not approved. The
  official allocation was never changed. **No admin accounts**: the local test account and the
  artefacts of the mutating smoke test (a rejected recommendation, a test complaint, event logs) were
  deleted, so the next recommendation id is 3.
- **MongoDB `bmtc_ttmc`:** 623 synthetic complaints, 1 `ml_runs` record, 1 `optimization_runs`
  record, an empty `event_logs`.
- **Test databases** (`bmtc_test`, `bmtc_api_test`) are created and dropped by the tests; none remain.
- **Secrets:** `.env` is git-ignored. The development container used the `change_me_*` placeholder
  database passwords from `.env.example`. Use real passwords on any shared machine.

## How to resume (fresh environment)

```bash
git clone https://github.com/siddharthcgowda/bmtc-transport-mgmt.git && cd bmtc-transport-mgmt
cp .env.example .env
# edit .env: set the three database passwords, and FLASK_SECRET_KEY / JWT_SECRET_KEY to
#   python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d                       # wait until `docker compose ps` shows both healthy
pip install -r db/tests/requirements.txt -r datagen/requirements.txt -r backend/requirements.txt
(cd datagen && python -m bmtc_datagen all)                       # ~3 min: generate, load, validate
(cd ml && python -m bmtc_ml train)                               # ~20 s: train, register, forecast 1 Dec
(cd optim && python -m bmtc_optim recommend --date 2026-12-01)   # PENDING recommendation
python -m backend.manage create-admin --username <name> --full-name "<Full Name>"
python -m pytest                                                 # expect 230 passed
flask --app backend.app run --port 5000                          # API at http://127.0.0.1:5000/api
cd frontend && npm ci && npm test && npm run dev                 # 43 tests; app at http://127.0.0.1:5173
(cd e2e && npm ci) && python e2e/run.py                          # 19 integration + 15 browser tests
python db/demo/run_demo.py                                       # SQL demonstration (rolled back)
```

Generation and training are deterministic, so a fresh build reproduces the same data, models and
results. Optionally, `(cd optim && python -m bmtc_optim backtest)` (~2 min) regenerates the
optimizer report.

In a cloud Claude Code container the Docker daemon may need to be started first (`dockerd &`).

In a cloud container Docker Hub may answer `429 Too Many Requests` on the first `docker compose up`;
retrying `docker compose pull` after a short wait worked.

**Starting Milestone 8:** `docs/TESTING.md` and the end-to-end suites describe and exercise every
workflow a demo guide would show; `SMOKE_SCREENSHOTS=<dir> npm run smoke` (frontend) saves page
screenshots, and the Playwright suite can be extended for release screenshots.
