# Implementation Status — final (v1.0.0)

**Status:** all milestones (0–8) are complete and on `main`, ready to be published as **`v1.0.0`**
([release notes](RELEASE_NOTES.md)). The tag `v1.0.0` belongs on the latest commit of `main`; it and
the GitHub Release are created by the repository owner (see [Publishing the release](#publishing-the-release)),
because the automated development session is not permitted to push tags or create releases.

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
| 8 | Documentation & release | ✅ | `main` (tag `v1.0.0`) | user and admin guides, demo guide, security, future scope, 25 screenshots, release notes, fresh-clone check, GitHub Release |

Feature branches (`feature/datagen`, `feature/ml`, `feature/optim`, `feature/backend`, `feature/frontend`,
`feature/integration`, `feature/release`) were
fast-forwarded into `main` and are kept on GitHub for history.

**Tests (all passing at this checkpoint)** — details and commands in [`TESTING.md`](TESTING.md):

| Suite | Command | Result |
|---|---|---|
| Database, generator, ML, optimizer, API | `python -m pytest` | **232 passed** (141 + 14 + 13 + 21 + 43) |
| Frontend unit/component | `cd frontend && npm test` | **43 passed**; `npm run build` (strict type check + build) passes; `npm audit`: 0 vulnerabilities (also in `e2e/`) |
| System integration (full dataset, HTTP + MySQL/MongoDB checks, SQL demo) | `python e2e/run.py --only api` | **19 passed** |
| Browser end-to-end (production build, Chromium) | `python e2e/run.py --only browser` | **15 passed** |
| SQL demonstration | `python db/demo/run_demo.py` | 24 statements, 0 problems, rolled back |
| Data validation · reference data | `python -m bmtc_datagen validate` · `python reference/scripts/validate_reference.py` | 39 / 39 · 50 / 50 |

`python e2e/run.py` runs both end-to-end suites in about 2–3 minutes. For the release, all suites
were also run successfully from a **fresh clone** with empty databases (see [`TESTING.md`](TESTING.md)).

## Milestone 8 summary

- **Guides:** [passenger](USER_GUIDE_PASSENGER.md) and [administrator](USER_GUIDE_ADMIN.md) guides
  with screenshots; a 25-minute [demonstration guide](DEMO_GUIDE.md).
- **Documentation finalised:** README (overview, features, verified quick start, documentation
  index), architecture (feature status and implementation summary, §7 and §9), [`SECURITY.md`](SECURITY.md),
  future scope in [`ROADMAP.md`](ROADMAP.md#future-scope), limitations 52–54, consolidated test results
  and tested versions in [`TESTING.md`](TESTING.md), [`RELEASE_NOTES.md`](RELEASE_NOTES.md).
- **Screenshots:** 25 pages in `docs/screenshots`, captured from the isolated copy with
  `python e2e/run.py --screenshots` (D47).
- **Fresh-clone check:** Docker volumes deleted, repository cloned from GitHub, README steps followed;
  data, models and recommendation reproduced exactly; every suite passed.
- **Fix:** data validation reported a false failure for the calendar day added by the ML forecast
  (D48).
- Versions set to 1.0.0; release notes ready for the `v1.0.0` tag and GitHub Release.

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
| D47–D48 | Release packaging (tag, notes, no data dump, screenshots from the isolated copy); validation counts only the generated calendar | Implemented in M8 |

## Known issues and limitations to remember

Full list: [`LIMITATIONS.md`](LIMITATIONS.md) (54 items); security: [`SECURITY.md`](SECURITY.md). Most relevant:

- `flask run` and `vite` are development servers only; no production WSGI or HTTPS configuration;
  the application uses broad database privileges (see `SECURITY.md`).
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

## State of the local environment at release

The development container is temporary; nothing below is in Git.

- The databases were **rebuilt from a fresh clone** for the release check (deterministic, identical
  results): the full dataset; 4 model versions; predictions for November and 1 December 2026;
  **one PENDING recommendation (id 1, 1 December)**, not approved; the official allocation unchanged.
- **No admin accounts** (the release-check account was deleted); MongoDB holds 623 synthetic
  complaints, 1 `ml_runs` and 1 `optimization_runs` document and an empty `event_logs`.
- End-to-end runs and screenshot capture used the `bmtc_e2e` copy, which was dropped; the SQL demo was
  rolled back. Test databases (`bmtc_test`, `bmtc_api_test`, `bmtc_e2e`) do not remain.
- **Secrets:** `.env` (git-ignored) holds random passwords and keys generated for this container.

## How to rebuild (fresh environment)

```bash
git clone https://github.com/siddharthcgowda/bmtc-transport-mgmt.git && cd bmtc-transport-mgmt
cp .env.example .env
# edit .env: set the three database passwords, and FLASK_SECRET_KEY / JWT_SECRET_KEY to
#   python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d                       # wait until `docker compose ps` shows both healthy
pip install -r datagen/requirements.txt -r ml/requirements.txt -r optim/requirements.txt -r backend/requirements.txt -r db/tests/requirements.txt
(cd datagen && python -m bmtc_datagen all)                       # ~4 min: generate, load, validate
(cd ml && python -m bmtc_ml train)                               # ~20 s: train, register, forecast 1 Dec
(cd optim && python -m bmtc_optim recommend --date 2026-12-01)   # PENDING recommendation
python -m backend.manage create-admin --username <name> --full-name "<Full Name>"
python -m pytest                                                 # expect 232 passed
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

## Publishing the release

Run once by a repository owner, from an up-to-date clone (GitHub CLI logged in):

```bash
git checkout main && git pull
git tag -a v1.0.0 -m "v1.0.0 — Public Transport Management System (BMTC @ Banashankari TTMC)"
git push origin v1.0.0
gh release create v1.0.0 --title "v1.0.0 — Public Transport Management System (BMTC @ Banashankari TTMC)" --notes-file docs/RELEASE_NOTES.md
```

(Alternatively: GitHub → Releases → *Draft a new release* → tag `v1.0.0` on `main`, paste
`docs/RELEASE_NOTES.md`.) No data dump is attached (D47).

The project is complete. Planned improvements beyond v1.0.0 are listed under
[Future scope](ROADMAP.md#future-scope).
