# Testing and System Integration

How the system is tested, how to run every suite, the results for the **v1.0.0 release**, and what
the Milestone 7 integration pass found and fixed. All results are on **synthetic** operational data.

## Release results (v1.0.0)

| Suite | Command | Result |
|---|---|---|
| Database, generator, ML, optimizer, API | `python -m pytest` | **232 passed** |
| Frontend unit and component | `cd frontend && npm test` | **43 passed** |
| Frontend type check and production build | `cd frontend && npm run build` | passes (strict TypeScript) |
| System integration (full dataset) | `python e2e/run.py --only api` | **19 passed** |
| Browser end-to-end (production build, Chromium) | `python e2e/run.py --only browser` | **15 passed** |
| SQL demonstration | `python db/demo/run_demo.py` | 24 statements, 0 problems, rolled back |
| Data validation / reference data | `python -m bmtc_datagen validate` (in `datagen/`) · `python reference/scripts/validate_reference.py` | 39 / 50 checks pass |
| Dependency audit | `npm audit` in `frontend/` and `e2e/` | 0 vulnerabilities |

**Fresh-clone check.** For the release, the Docker volumes were deleted, the repository was cloned
from GitHub into an empty directory, and the README "Getting started" steps were followed literally
(new `.env` with random secrets → `docker compose up -d` → generate, load and validate the data
(3 min 44 s) → train (forecast for 1 Dec: 212,431 passengers, identical to earlier builds) →
recommendation → create an admin → API and `npm run dev`; login and dashboard through the dev
proxy). In that clone every suite above passed. The check was repeated with the **final** README
(commit `10e88d9`): the Getting started block run literally from a new clone reproduced the same data
and forecast, and every suite passed again. Limitation: Python packages were already installed in
that environment (see `LIMITATIONS.md` 52).

**Tested versions:** Linux, Docker 29.9 with Compose v5.7, MySQL 8.4.13, MongoDB 7.0.48, Python 3.13
(Flask 3.1, pydantic 2.13, scikit-learn 1.9, pandas 3.0, NumPy 2.5, PuLP 2.9.0, mysql-connector-python
26.10, PyMongo 4.20, pytest 9), Node 22 with npm 10 (versions in the lock files), Playwright 1.63
(Chromium).

## Test layers

| Layer | Where | What it covers | Needs | Count |
|---|---|---|---|---|
| Database | `db/tests` (pytest) | schema, constraints, triggers, procedures, views, transactions, MongoDB validators | Docker | 141 |
| Generator | `datagen/tests` | synthetic data rules, determinism | — | 14 |
| ML | `ml/tests` | features, leakage, baselines, models | — | 13 |
| Optimizer | `optim/tests` | ILP on hand-solvable cases, infeasibility, reserve, compatibility | — | 21 |
| API | `backend/tests` | every endpoint on a small seeded database (`bmtc_api_test`) | Docker | 43 |
| Frontend | `frontend/src/**/*.test.ts(x)` (Vitest) | API client (cookies, CSRF), helpers, page flows with a mocked API | Node | 43 |
| **System integration** | `e2e/integration` (pytest) | the running API over HTTP on the **full dataset**, effects checked directly in MySQL and MongoDB; real ML model and optimizer; SQL demo | Docker, full dataset | 19 |
| **Browser end-to-end** | `e2e/tests` (Playwright) | the production frontend build in Chromium against the running API and the full dataset | Docker, full dataset, Node | 15 |

`python -m pytest` (repository root) runs the first five layers: **232 tests**. The two
end-to-end layers run through `python e2e/run.py` because they need running servers and a
database they are allowed to change.

## Running everything

```bash
docker compose up -d                       # MySQL + MongoDB healthy
# full dataset, models and a recommendation must exist (README "Getting started"):
#   (cd datagen && python -m bmtc_datagen all); (cd ml && python -m bmtc_ml train)
#   (cd optim && python -m bmtc_optim recommend --date 2026-12-01)

python -m pytest                           # 232 database, generator, ML, optimizer and API tests
(cd frontend && npm ci && npm test && npm run build)     # 43 Vitest tests, type check, production build
(cd e2e && npm ci)                         # Playwright test runner (uses the preinstalled Chromium)
python e2e/run.py                          # 19 integration + 15 browser tests, about 2–3 minutes
python db/demo/run_demo.py                 # SQL demonstration (read-only; writes are rolled back)
```

`python e2e/run.py --screenshots` recaptures the documentation screenshots in `docs/screenshots`
from the isolated copy (Milestone 8).

`python e2e/run.py` options: `--only api` (integration suite, no browser), `--only browser`,
`--skip-build` (reuse `frontend/dist`), `--keep` (keep `bmtc_e2e` afterwards; drop it later with
`python e2e/stack.py down`). Extra arguments go to pytest or Playwright, e.g.
`python e2e/run.py --only browser -- --grep approve`. Server logs are written to `e2e/logs/`
and the Playwright HTML report to `e2e/playwright-report/` (both git-ignored).

## How the end-to-end stack is isolated (D41)

1. `e2e/stack.py` clones `bmtc_ttmc` into **`bmtc_e2e`** in MySQL (schema, routines, triggers,
   views and data; `mysqldump | mysql` inside the container, about 20 s) and MongoDB
   (`mongodump | mongorestore` with a namespace rename, validators included). The ~10 million
   ticket aggregates (`trip_ticket_summary`) are cloned as an empty table: no API endpoint, ML
   feature or optimizer input reads them.
2. A throw-away admin `e2e_admin` is created with `python -m backend.manage` and a random password
   that exists only in the runner process.
3. Flask is started on **:5001** with `MYSQL_DATABASE=MONGO_DATABASE=bmtc_e2e`; the frontend is built
   (`npm run build`) and served by `vite preview` on **:4174**, which proxies `/api` to :5001 —
   the production bundle, as a user would get it.
4. The integration suite and then the browser suite run; the servers are stopped and `bmtc_e2e`
   is dropped. The application databases are only read.

## What the end-to-end suites check

**Passenger (API and browser):** the 20 routes; ordered stops in both directions with the TTMC at the
ends; timetable by day type (counts match MySQL); stop search and stop-to-stop search; the journey
fare equals the fare quote and the fare slab in MySQL; a reversed journey is refused with the
database rule message; typical crowding; complaint submission (references resolved against MySQL,
document stored in MongoDB as `user_submitted`), tracking by code (case-insensitive, no personal
data), validation messages.

**Admin:** login required (401), wrong password, session cookies and CSRF enforcement, logout;
dashboard numbers equal the SQL totals; complaint handling (OPEN → IN_PROGRESS → RESOLVED, invalid
transition refused, audit events in MongoDB, passenger sees the new status); model registry,
latest run, forecasts vs actuals.

**Demand prediction → optimizer → approval** (the central workflow):

| Step | Check |
|---|---|
| Forecast 1 Dec (real deployed model) | 20 predictions stored; 2 Dec refused (one-day-ahead model); **allocation unchanged** |
| Generate (with forecast) | PENDING recommendation, lines = buses used, minimum service met, explanation in MongoDB; **allocation and its audit trail unchanged** (checksum) |
| Edit lines | admin edit flagged; incompatible route refused by the trigger; take a bus out |
| Reject | REJECTED with note; further edits refused; **allocation unchanged** |
| Cancel the approval dialog | **allocation unchanged** |
| Approve (explicit, confirmed) | the day's allocation equals the recommendation lines exactly; source RECOMMENDATION; audit rows by the approving admin; competing recommendation SUPERSEDED; **no other day changed**; approving twice refused |
| Breakdown after generation | approval refused with the trigger message and fully rolled back; after taking the bus out, approval succeeds |
| Recommendation for an operated day | can be compared, approval refused with a clear message, UI disables Approve |
| Manual allocation on a new planning day | allocate, swap, remove; history records the admin; maintenance makes the allocation stale and blocks re-allocation |
| Policy change | stricter headway raises minimum buses (`v_route_min_service`) |

## SQL demonstration script (D46)

`db/demo/sql_demo.sql` (run with `python db/demo/run_demo.py`) walks through the DBMS concepts on
the real schema: joins, a view, a self-join procedure, stored functions, aggregation, window
functions, generated columns, the minimum-service view, subqueries, forecasts vs actuals, and a
transaction in which a breakdown fires `trg_maintenance_ai`, `v_allocation_conflicts` reports the
stale allocation, and four statements are refused by the database (trigger, foreign key,
append-only audit trigger, CHECK constraint). The runner prints every result and rolls the session
back, so the database is unchanged (only AUTO_INCREMENT counters advance). The integration suite
runs it and checks that nothing changed.

## Integration findings fixed in Milestone 7

| # | Found by | Problem | Fix |
|---|---|---|---|
| 1 | exploratory API run | Approving a recommendation for a day that had already operated returned the generic FK message "The record is referenced by other data…" | `POST …/approve` checks for operated trips first: 409 "Trips have already operated on 2026-11-20; its allocation can no longer be replaced"; recommendation detail returns `day_operated` and the UI disables Approve (D43) |
| 2 | exploratory API run | Manual set / swap / remove on an operated day gave the same vague message | explicit 409 "Bus N has already operated trips on …"; `GET /admin/allocations` returns `day_operated`; the page becomes read-only (D43) |
| 3 | exploratory API run | Recording maintenance or allocating a bus on a day after the generated data (e.g. 2 Dec) failed with 422 "A referenced record does not exist" (`calendar_date` FK) | the API adds missing `calendar_date` rows for those days; maintenance limited to 366 days (D44) |
| 4 | browser test | For such a new planning day `GET /admin/fleet` returned no buses, so the Allocate dialog had no options and the dashboard showed no fleet | fleet status for a day not yet in the calendar lists every active bus as available and unallocated (D44) |
| 5 | browser test | The per-row route selects (allocations, recommendation lines) had no accessible name (label put on the hidden input) | `aria-label` on the combobox itself |
| 6 | browser test | Allocate / Swap dialogs kept the previous selection when reopened | dialogs reset when opened |
| 7 | exploratory API run | After a breakdown, the recommendation page gave no hint why approval would fail | lines with an unavailable bus are flagged and a warning lists them; the Allocations page flags allocated buses that became unavailable (D45) |

All fixes are covered by new API tests (`backend/tests`), Vitest tests and the end-to-end suites.
No database schema change was needed.
