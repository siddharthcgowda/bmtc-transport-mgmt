# Implementation Status — checkpoint after Milestone 5

**Status:** Milestones 0–5 are complete and on `main`. **Next:** Milestone 6 (frontend), not started.
Last implementation commit: `8057983` (Milestone 5). This checkpoint document is committed on top of it.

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
| 6 | Frontend | ⏳ next | — | React + TypeScript passenger and admin interfaces (architecture §7, endpoints in `API.md`) |
| 7 | Integration & testing | ⏳ | — | end-to-end tests (Playwright), SQL demonstration script |
| 8 | Documentation & release | ⏳ | — | final docs, screenshots, demo guide, GitHub release |

Feature branches (`feature/datagen`, `feature/ml`, `feature/optim`, `feature/backend`) were
fast-forwarded into `main` and are kept on GitHub for history.

**Tests: 230 pass** (`python -m pytest` from the repository root, with databases running):
141 database, 14 generator, 13 ML, 21 optimizer and 41 API tests. Separately, 50 reference-data
checks and 39 data-validation checks pass.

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

## Known issues and limitations to remember

Full list: [`LIMITATIONS.md`](LIMITATIONS.md) (41 items). Most relevant when resuming:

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

## State of the local environment at the pause

The development container is temporary; nothing below is in Git.

- **MySQL `bmtc_ttmc`:** the full dataset; 4 model versions; demand predictions for November and
  1 December 2026; **one PENDING recommendation (id 1, 1 December)** created by the optimizer, not
  approved. **No admin accounts** (the smoke-test account was deleted).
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
```

Generation and training are deterministic, so a fresh build reproduces the same data, models and
results. Optionally, `(cd optim && python -m bmtc_optim backtest)` (~2 min) regenerates the
optimizer report.

In a cloud Claude Code container the Docker daemon may need to be started first (`dockerd &`).

**Starting Milestone 6:** the frontend should use only the endpoints in [`API.md`](API.md). Send
requests with credentials (cookies), and copy the `csrf_access_token` cookie into the
`X-CSRF-TOKEN` header on every POST/PUT/PATCH/DELETE. Add the dev-server origin to `CORS_ORIGINS`
(default `http://127.0.0.1:5173`).
