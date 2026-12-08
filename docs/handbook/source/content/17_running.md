# Running the system {#running}

This chapter is the practical companion to everything before it: how to get the whole system running on your machine from a fresh clone, what each command does and how long it takes, how to verify that every stage worked, how to explore the data by hand, and what to do when something goes wrong.

## Prerequisites

| Tool | Version used at release | Purpose |
|---|---|---|
| Git | any recent | clone the repository |
| Docker Engine + Compose v2 (or Docker Desktop) | Docker 29.9, Compose v5.7 | MySQL 8.4 and MongoDB 7 containers |
| Python | 3.11+ (3.13 tested) | generator, ML, optimizer, API, tests |
| Node.js + npm | 20+ (22 tested) | frontend, Playwright runner |

A first complete build takes about ten minutes, most of it the data generation.

## Step 1 — configuration

```bash
git clone https://github.com/siddharthcgowda/bmtc-transport-mgmt.git
cd bmtc-transport-mgmt
cp .env.example .env
```

Edit `.env`. The variables fall into four groups:

| Group | Variables | Notes |
|---|---|---|
| MySQL | `MYSQL_ROOT_PASSWORD`, `MYSQL_DATABASE` (`bmtc_ttmc`), `MYSQL_USER` (`bmtc_app`), `MYSQL_PASSWORD`, `MYSQL_HOST`, `MYSQL_PORT` | replace the `change_me_*` passwords |
| MongoDB | `MONGO_INITDB_ROOT_USERNAME`, `MONGO_INITDB_ROOT_PASSWORD`, `MONGO_DATABASE`, `MONGO_HOST`, `MONGO_PORT` | same |
| Flask | `FLASK_ENV`, `FLASK_SECRET_KEY`, `JWT_SECRET_KEY`, `CORS_ORIGINS`, `JWT_COOKIE_SECURE` | generate the keys (below) |
| Generator | `DATAGEN_SEED` (`20260601`) | every stage derives its seed from it |

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

> [!WARN] `FLASK_ENV` in `.env.example` is `development`
> The example file sets `FLASK_ENV=development` for local use, which *disables* the start-up check that rejects placeholder secrets (Chapter 13). Generate real keys anyway; and for any shared or deployed instance set `FLASK_ENV=production`, where the API refuses to start with weak secrets.

## Step 2 — the databases

```bash
docker compose up -d
docker compose ps        # both services "healthy" after about 30 s
```

What `docker-compose.yml` sets up, and why:

- **`mysql:8.4`** with `--character-set-server=utf8mb4`, `--default-time-zone=+05:30`, `--local-infile=1` (the loader uses `LOAD DATA LOCAL INFILE`) and `--log-bin-trust-function-creators=1` (lets a non-root user create stored functions and triggers while binary logging is on).
- **`mongo:7.0`** with a root user from `.env`.
- Both publish their ports on **127.0.0.1 only**.
- Both mount an `init/` directory into `/docker-entrypoint-initdb.d`. On the **first** start with an empty volume, the images run every script there in alphabetical order: `db/mysql/init/01_schema.sql`, `02_views.sql`, `03_triggers.sql`, … create the 27 tables, 7 views, 11 procedures, 4 functions and 17 triggers; `db/mongo/init/01_collections.js` creates the four collections with validators and indexes.
- Named volumes `mysql_data` and `mongo_data` keep data across restarts.
- Health checks (`mysqladmin ping`, `mongosh … ping`) let `docker compose ps` report readiness.

> [!NOTE] Init scripts run only once
> If you change a file in `db/mysql/init/` after the first start, nothing happens: the volume is not empty any more. Recreate with `docker compose down -v && docker compose up -d` (this **deletes all data**) and repeat the data steps.

## Step 3 — Python dependencies

```bash
pip install -r datagen/requirements.txt -r ml/requirements.txt -r optim/requirements.txt \
            -r backend/requirements.txt -r db/tests/requirements.txt
```

A virtual environment (`python -m venv .venv && source .venv/bin/activate`) is recommended. PuLP is pinned to 2.9.0, which bundles the CBC solver binary (D25), so no separate solver installation is needed.

## Step 4 — the data pipeline

```bash
(cd datagen && python -m bmtc_datagen all)                       # ~4 min
(cd ml && python -m bmtc_ml train)                               # ~20 s
(cd optim && python -m bmtc_optim recommend --date 2026-12-01)   # a few seconds
```

Each line runs in a sub-shell (the parentheses) so the `cd` does not affect your terminal.

| Command | What it does | Writes |
|---|---|---|
| `bmtc_datagen all` | `generate` (reference data → fleet, staff, maintenance, demand, simulation of 183 days with worker processes → CSVs + `manifest.json`), `load` (truncate, `LOAD DATA` in FK order with triggers active, row-count checks, refresh summaries), `validate` (39 checks) | MySQL operational tables; MongoDB complaints |
| `bmtc_ml train` | build features, tune RF and HistGB on October, evaluate on November, refit on Jul–Oct, register both models, deploy RF, forecast 1 Dec | `ml/artifacts/<run_id>/*.joblib` (git-ignored); MySQL `model_version`, `demand_prediction`; MongoDB `ml_runs` |
| `bmtc_optim recommend --date` | build the problem for the date, solve both ILP stages, explain, store | MySQL `allocation_recommendation` (PENDING), lines, route summaries; MongoDB `optimization_runs` |

Useful variants:

```bash
(cd datagen && python -m bmtc_datagen generate --days 7)        # a quick pilot of the first week
(cd datagen && python -m bmtc_datagen validate)                 # re-run the 39 checks only
(cd ml && python -m bmtc_ml predict --date 2026-12-01)          # forecast again with the deployed model
(cd optim && python -m bmtc_optim recommend --date 2026-12-01 --dry-run)   # solve and print, store nothing
(cd optim && python -m bmtc_optim backtest)                     # the November re-simulation of Chapter 12
```

Everything is deterministic: the same seed and code reproduce the same CSV hashes, the same models and the same recommendation (at release, the 1 December forecast was 212,431 passengers in every fresh build).

## Step 5 — an administrator and the servers

```bash
python -m backend.manage create-admin --username asha --full-name "Asha Rao"   # prompts for a password (≥ 10 chars)
flask --app backend.app run --port 5000          # terminal 1: API at http://127.0.0.1:5000/api
cd frontend && npm ci && npm run dev             # terminal 2: http://127.0.0.1:5173
```

Open `http://127.0.0.1:5173` for the passenger site and `http://127.0.0.1:5173/admin` for the console. Vite forwards `/api` to Flask, so no CORS configuration is needed locally.

Quick health check:

```bash
curl http://127.0.0.1:5000/api/health        # {"status":"ok"}
curl "http://127.0.0.1:5000/api/public/fare?route=375-D&direction=FROM_TTMC&board=Banashankari%20Bus%20Station&alight=Kengeri%20Bus%20Stand"
```

## Exploring the databases by hand

Open a MySQL shell inside the container:

```bash
docker exec -it bmtc-mysql mysql -u bmtc_app -p bmtc_ttmc
```

Some queries to try, each tied to a chapter:

```sql
-- Chapter 4: the shape of the data
SELECT table_name, table_rows FROM information_schema.tables
 WHERE table_schema = 'bmtc_ttmc' ORDER BY table_rows DESC;

-- Chapter 6: the minimum-service view
SELECT route_no, service_type, cycle_min, max_headway_min, min_buses FROM v_route_min_service;

-- Chapter 10: peak-band crowding by direction
SELECT band_code, direction, ROUND(AVG(standing_passengers > 0), 3) AS standee_share
  FROM v_trip_load GROUP BY band_code, direction ORDER BY MIN(scheduled_departure), direction;

-- Chapter 11: forecast vs actual
SELECT r.route_no, p.predicted_demand, p.lower_bound, p.upper_bound
  FROM demand_prediction p JOIN route r USING (route_id) WHERE p.cal_date = '2026-12-01';

-- Chapter 12: the pending recommendation
SELECT * FROM allocation_recommendation ORDER BY recommendation_id DESC LIMIT 1;
```

And MongoDB:

```bash
docker exec -it bmtc-mongo mongosh -u bmtc_admin -p --authenticationDatabase admin bmtc_ttmc
```

```js
db.complaints.aggregate([{ $group: { _id: "$category", n: { $sum: 1 } } }, { $sort: { n: -1 } }])
db.ml_runs.find().sort({ created_at: -1 }).limit(1)          // the latest training run
db.optimization_runs.findOne({}, { totals: 1, solver: 1 })   // a recommendation's explanation
db.event_logs.find().sort({ at: -1 }).limit(5)
```

For a guided tour, run the SQL demonstration — everything is rolled back at the end:

```bash
python db/demo/run_demo.py
```

## Running the tests

```bash
python -m pytest                                   # 232 tests (Docker must be up)
python -m pytest db/tests -k approval -v           # a subset, verbosely
(cd frontend && npm test)                          # 43 Vitest tests
(cd frontend && npm run build)                     # strict type check + production bundle
(cd e2e && npm ci) && python e2e/run.py            # 19 integration + 15 browser tests (2–3 min)
```

The test suites create and drop their own databases (`bmtc_test`, `bmtc_api_test`, `bmtc_e2e`); they never modify `bmtc_ttmc`.

## A repeatable demonstration

Approving a recommendation changes the database. To demonstrate repeatedly, work on a throw-away copy:

```bash
E2E_ADMIN_PASSWORD='<choose one>' python e2e/stack.py up       # clone into bmtc_e2e, admin e2e_admin
MYSQL_DATABASE=bmtc_e2e MONGO_DATABASE=bmtc_e2e flask --app backend.app run --port 5000
python e2e/stack.py down                                        # drop the copy afterwards
```

`docs/DEMO_GUIDE.md` scripts a 25-minute walk-through: architecture, the SQL demo, the passenger site, the ML forecast, generating, editing and approving a recommendation, a breakdown that blocks approval, and complaint handling.

## Troubleshooting

| Symptom | Cause | Fix |
|---|---|---|
| `docker compose up` fails with `set MYSQL_ROOT_PASSWORD in .env` | `.env` missing or variable empty | `cp .env.example .env` and fill in |
| `429 Too Many Requests` pulling images | Docker Hub rate limit | wait, then `docker compose pull` |
| Service never becomes healthy | port 3306/27017 already in use by a local server | stop it, or change `MYSQL_PORT` / `MONGO_PORT` in `.env` |
| Tables missing after editing SQL files | init scripts run only on an empty volume | `docker compose down -v && docker compose up -d`, repeat data steps |
| `pip install` cannot uninstall `blinker` | Debian/Ubuntu system Python | add `--ignore-installed blinker`, or use a venv |
| `Loading local data is disabled` during load | server started without `--local-infile=1` | use the provided compose file |
| API exits: `JWT_SECRET_KEY must be set…` | `FLASK_ENV` is not development/testing and the key is weak | generate keys with `secrets.token_hex(32)` |
| Logged in, but every change returns 401 | the frontend is served from another origin, so the CSRF cookie is not readable and the header is missing | use the Vite proxy (D33), or set `VITE_API_BASE_URL` and `CORS_ORIGINS` together |
| `forecast_unavailable` / `insufficient_history` | forecasting more than one day after the last observed day | forecast only the day after the data ends (1 Dec 2026) |
| `missing_inputs` when generating a recommendation | no predictions for that date | run the forecast first, or tick "run forecast" when generating |
| Approval refused: "Bus N is unavailable…" | maintenance recorded after generation | take the bus out (or move another in), approve again |
| Approval refused: "Trips have already operated…" | the target day is in the generated history | plan a future day (1 Dec 2026 onward) |
| `validate` reports a calendar mismatch | days added after generation | fixed by D48: only the generated period is counted |

## Stopping and resetting

```bash
docker compose stop          # stop, keep data
docker compose down          # remove containers, keep volumes
docker compose down -v       # remove containers AND data (full reset)
```

> [!Q] Check your understanding
> 1. You add a column to `db/mysql/init/01_schema.sql` and restart the containers, but the column does not appear. Why, and what must you do?
> 2. Why does the loader need `--local-infile=1`, and what does `--log-bin-trust-function-creators=1` allow?
> 3. You serve the built frontend from `http://localhost:8080` and point it at the API on port 5000. Login works but every POST fails with 401. Explain using Chapter 15.
> 4. Which command would you run to see the optimizer's result for a date without creating a recommendation?
