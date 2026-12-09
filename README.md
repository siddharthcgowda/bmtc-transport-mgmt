# Public Transport Management System — BMTC @ Banashankari TTMC

A database-driven fleet management platform for BMTC bus routes that originate from or
terminate at **Banashankari TTMC, Bengaluru**. It combines a normalised relational database,
a document store, a machine-learning demand forecaster and an integer-linear-programming
optimizer that **recommends** — but never applies on its own — a daily bus-to-route
allocation that minimises standing passengers.

> DBMS course project · RV College of Engineering, Bengaluru

**Team:** Siddharth C · Siddharth Dhanush R · Amith Gowda N

---

## ⚠️ Data disclaimer

This project mixes two kinds of data, and every record says which it is:

| Kind | Examples | Label |
|---|---|---|
| **Real-world reference data** | Route numbers, terminals, stop names and sequences, distances — only where a public source confirms them | `verified` (with source URL) |
| **Estimated reference data** | Values not published but derivable (e.g. round-trip time from distance) | `approximate` (method documented) |
| **Synthetic data** | Fleet registration IDs, staff, trips, passenger counts, tickets, maintenance, complaints | `synthetic` |

All operational history (six months, 1 Jun – 30 Nov 2026) is **synthetically generated**.
Model accuracy on this data demonstrates that the pipeline works; it is **not** evidence of
predictive accuracy on real BMTC operations. See [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md).

---

## What the system does

**Passengers** (no login) browse the 20 routes and their ordered stops in both directions, view
timetables and typical crowding, find routes between two stops with travel time and fare, get a
stop-count fare quote, and file and track complaints. — [Passenger guide](docs/USER_GUIDE_PASSENGER.md)

**Administrators** monitor fleet availability, demand and overcrowding; record maintenance and
breakdowns; run the ML demand forecast; generate, compare, edit and **approve or reject** allocation
recommendations; edit the allocation manually; handle complaints; and tune the service policy and
fares. — [Administrator guide](docs/USER_GUIDE_ADMIN.md)

```
historical trips ──► ML forecast (daily demand per route)
                           │
available fleet ──────────►│  two-stage ILP optimizer
compatibility, policy ────►│  (minimise standee-trips, then changes / buses used)
                           ▼
                 recommendation (advisory) ──► admin review / edit ──► approve
                                                                        │
                                                    single MySQL transaction
                                                                        ▼
                                                              daily_allocation
```

**Results on the synthetic data:** the deployed Random Forest forecasts daily route demand with a
7.3 % weighted error (22 % lower than the best baseline); in an independent re-simulation of
November, the optimizer's allocations give **21.7 % fewer standee-trips** than current practice using
all available buses, and are not worse on any of the 30 days. See [`docs/ML_REPORT.md`](docs/ML_REPORT.md)
and [`docs/OPTIMIZER_REPORT.md`](docs/OPTIMIZER_REPORT.md).

| | | |
|---|---|---|
| ![Route detail](docs/screenshots/03-route-stops.jpg) | ![Journey search](docs/screenshots/06-journey-search.jpg) | ![Typical crowding](docs/screenshots/05-route-crowding.jpg) |
| Route with ordered stops | Stop-to-stop search with fares | Typical crowding (synthetic) |
| ![Dashboard](docs/screenshots/11-dashboard.jpg) | ![Recommendation](docs/screenshots/18-recommendation-detail.jpg) | ![Approve](docs/screenshots/20-approve-confirmation.jpg) |
| Admin dashboard | Recommendation vs current allocation | Explicit, confirmed approval |

All 25 screenshots are in [`docs/screenshots`](docs/screenshots) and in the user guides.

## Technology stack

| Layer | Technology |
|---|---|
| Frontend | React + TypeScript (Vite), MUI, Recharts, React Router; Vitest + Testing Library |
| Backend | Flask (REST, JWT auth in HttpOnly cookie) |
| Relational DB | MySQL 8.4 — system of record |
| Document DB | MongoDB 7 — complaints, ML/optimization run documents, event logs |
| Data generation | Python, NumPy, Pandas (seeded, config-driven) |
| Machine learning | scikit-learn (Random Forest; baselines and gradient boosting for comparison) |
| Optimization | PuLP + CBC (integer linear programming) |
| Local infrastructure | Docker Compose |

## Repository structure

```
bmtc-transport-mgmt/
├── backend/        Flask REST API (43 endpoints) and admin CLI
├── frontend/       React + TypeScript web interface (passenger site and /admin)
├── db/
│   ├── mysql/      Schema, views, procedures, triggers; init/ is auto-run by Docker
│   ├── mongo/      Collection validators and indexes; init/ is auto-run by Docker
│   └── demo/       SQL demonstration script and runner
├── reference/      Researched real-world reference data + source register
├── datagen/        Reproducible synthetic data generator
├── ml/             Feature pipeline, models, evaluation
├── optim/          Allocation optimizer
├── e2e/            End-to-end and system integration tests
├── docs/           Architecture, guides, decisions, limitations, methodology, testing, release notes
│   └── screenshots/
├── docker-compose.yml
└── .env.example
```

## Getting started

Prerequisites: Git, Docker Desktop (or Docker Engine + Compose v2), Python 3.11 or newer and Node.js 20+
(released and verified from a fresh clone with Python 3.13, Node 22 and Docker 29 on Linux).
The first build takes about 10 minutes.

```bash
git clone https://github.com/siddharthcgowda/bmtc-transport-mgmt.git
cd bmtc-transport-mgmt
cp .env.example .env
# edit .env: replace the three change_me_* database passwords, and set FLASK_SECRET_KEY and
# JWT_SECRET_KEY to random values, e.g.:  python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d
docker compose ps             # mysql and mongo should both show "healthy" (about 30 s)

pip install -r datagen/requirements.txt -r ml/requirements.txt -r optim/requirements.txt -r backend/requirements.txt -r db/tests/requirements.txt
(cd datagen && python -m bmtc_datagen all)                       # generate, load and validate six months of data (~4 min)
(cd ml && python -m bmtc_ml train)                               # train, evaluate, register models; forecast 1 Dec 2026 (~20 s)
(cd optim && python -m bmtc_optim recommend --date 2026-12-01)   # a PENDING recommendation (never applied automatically)

python -m backend.manage create-admin --username <name> --full-name "<Full Name>"   # asks for a password
flask --app backend.app run --port 5000     # terminal 1: REST API on http://127.0.0.1:5000/api

cd frontend && npm ci && npm run dev        # terminal 2: http://127.0.0.1:5173 (passenger site; /admin for administrators)
```

The frontend dev server forwards `/api` to Flask, so no CORS setup is needed for local use.
Everything is deterministic: a fresh build reproduces the same data, models and results.

Troubleshooting:

- On Debian/Ubuntu system Python, `pip install` may fail to uninstall the system `blinker`; add
  `--ignore-installed blinker`.
- `docker compose up` answering `429 Too Many Requests` is Docker Hub rate limiting; retry
  `docker compose pull` after a short wait.
- Stop with `docker compose down`; add `-v` to delete the database volumes (then repeat the three
  data steps).

A scripted walk-through for presenting the project: [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md).

## Project status

| # | Milestone | Status |
|---|---|---|
| 0 | Project foundation | ✅ Complete |
| 1 | Database foundation (schema, ER diagram, constraints, views, procedures, triggers) | ✅ Complete |
| 1b | Reference data research (sources + provenance) | ✅ Complete |
| 2 | Synthetic data generation | ✅ Complete |
| 3 | Machine learning (demand forecasting) | ✅ Complete |
| 4 | Optimization engine | ✅ Complete |
| 5 | Backend API | ✅ Complete |
| 6 | Frontend (passenger and admin web interface) | ✅ Complete |
| 7 | Integration & testing (end-to-end suites, SQL demonstration, fixes) | ✅ Complete |
| 8 | Documentation & release (guides, screenshots, demo guide, release `v1.0.0`) | ✅ Complete |

**Release `v1.0.0`** — [release notes](docs/RELEASE_NOTES.md) (published on GitHub under
[Releases](https://github.com/siddharthcgowda/bmtc-transport-mgmt/releases)). Future scope: [`docs/ROADMAP.md`](docs/ROADMAP.md#future-scope).

## Documentation

**Using and presenting the system**
- [`docs/manual/BMTC_User_Administrator_Manual.pdf`](docs/manual/BMTC_User_Administrator_Manual.pdf) — 72-page User & Administrator Manual in plain English, with annotated screenshots of every page, plus an explanation of the forecasts and bus allocation. Editable source: [`BMTC_Manual_Source.md`](docs/manual/BMTC_Manual_Source.md). Page list: [`BMTC_Page_Inventory.md`](docs/manual/BMTC_Page_Inventory.md)
- [`docs/USER_GUIDE_PASSENGER.md`](docs/USER_GUIDE_PASSENGER.md) — passenger guide
- [`docs/USER_GUIDE_ADMIN.md`](docs/USER_GUIDE_ADMIN.md) — administrator guide
- [`docs/DEMO_GUIDE.md`](docs/DEMO_GUIDE.md) — 25-minute demonstration workflow
- [`docs/RELEASE_NOTES.md`](docs/RELEASE_NOTES.md) — release notes for v1.0.0

**Design**
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — architecture, data model, data generation, ML and optimization design, implementation summary
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — decision register (what was decided, by whom, and why)
- [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md) · [`docs/NORMALIZATION.md`](docs/NORMALIZATION.md) · [`db/README.md`](db/README.md) — database design, 3NF analysis, schema files
- [`docs/API.md`](docs/API.md) — REST API reference: endpoints, authentication, errors
- [`frontend/README.md`](frontend/README.md) — web interface: pages, how to run, build and test

**Data, ML and optimization**
- [`reference/SOURCES.md`](reference/SOURCES.md) — real-world reference data sources and provenance
- [`docs/SYNTHETIC_DATA_DESIGN.md`](docs/SYNTHETIC_DATA_DESIGN.md) · [`docs/DATA_VALIDATION_REPORT.md`](docs/DATA_VALIDATION_REPORT.md) — synthetic data generation and its validation
- [`docs/ML_METHODOLOGY.md`](docs/ML_METHODOLOGY.md) · [`docs/ML_REPORT.md`](docs/ML_REPORT.md) — demand prediction design and results
- [`docs/OPTIMIZER_METHODOLOGY.md`](docs/OPTIMIZER_METHODOLOGY.md) · [`docs/OPTIMIZER_REPORT.md`](docs/OPTIMIZER_REPORT.md) — two-stage ILP and backtest

**Quality, security and status**
- [`docs/TESTING.md`](docs/TESTING.md) — test layers, how to run every suite, release results, integration findings
- [`docs/SECURITY.md`](docs/SECURITY.md) — security measures and what a deployment would need
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — modelling assumptions and known limitations
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — milestones, workflow and future scope
- [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) — final status, decisions awaiting review, how to rebuild

## Running the tests

```bash
docker compose up -d                # and the data, models and recommendation built (Getting started)
python -m pytest                    # 232 database, generator, ML, optimizer and API tests

cd frontend && npm ci
npm test                            # 43 Vitest unit and component tests
npm run build                       # type check + production build
BMTC_ADMIN_USER=<name> BMTC_ADMIN_PASSWORD=<pw> npm run smoke   # Playwright smoke test (API + `npm run dev` running)

cd ../e2e && npm ci && cd ..
python e2e/run.py                   # end-to-end: 19 integration (pytest over HTTP) + 15 browser (Playwright) tests
python db/demo/run_demo.py          # SQL demonstration script (changes are rolled back)
```

`python e2e/run.py` clones the databases into `bmtc_e2e`, builds the frontend, starts the API and
the production build, runs both suites and cleans up; the application data is never changed. It
needs the full dataset and models (steps above). Details: [`docs/TESTING.md`](docs/TESTING.md).

The database and API tests create and drop their own test databases (`bmtc_test`, `bmtc_api_test`);
application data is not touched. The generator, ML and optimizer tests need no database. Data validation: `python -m bmtc_datagen validate`
(from `datagen/`); reference data checks: `python reference/scripts/validate_reference.py`.

## Licence

The reference data in `reference/data/` is derived from an ODbL-licensed dataset and is
therefore available under the ODbL 1.0 (see [`reference/data/LICENSE.md`](reference/data/LICENSE.md)).

Apart from that, no open-source licence has been granted. The source is publicly visible for academic
evaluation; all rights are reserved by the authors.
