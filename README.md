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

**Passengers** (no login) can browse routes and ordered stops, find buses between two stops,
view timetables and typical crowding, and file and track complaints.

**Administrators** manage buses, routes, stops, staff and maintenance; monitor fleet
availability and overcrowding; view historical and predicted demand; and generate, edit,
approve or reject allocation recommendations.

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
├── backend/        Flask API (Milestone 5)
├── frontend/       React + TypeScript app (Milestone 6)
├── db/
│   ├── mysql/      Schema, views, procedures, triggers; init/ is auto-run by Docker
│   ├── mongo/      Collection validators and indexes; init/ is auto-run by Docker
│   └── demo/       SQL demonstration script and runner (Milestone 7)
├── reference/      Researched real-world reference data + source register
├── datagen/        Reproducible synthetic data generator
├── ml/             Feature pipeline, models, evaluation
├── optim/          Allocation optimizer
├── e2e/            End-to-end and system integration tests (Milestone 7)
├── docs/           Architecture, decisions, limitations, methodology, testing
├── docker-compose.yml
└── .env.example
```

## Getting started

Prerequisites: Git, Docker Desktop (or Docker Engine + Compose v2).

```bash
git clone https://github.com/siddharthcgowda/bmtc-transport-mgmt.git
cd bmtc-transport-mgmt
cp .env.example .env          # then replace every change_me / replace_with value
docker compose up -d
docker compose ps             # mysql and mongo should both show "healthy"

pip install -r datagen/requirements.txt
cd datagen && python -m bmtc_datagen all   # generate, load and validate six months of data (~3 min)

pip install -r ../ml/requirements.txt
cd ../ml && python -m bmtc_ml train         # train, evaluate and register demand models (~20 s)

pip install -r ../optim/requirements.txt
cd ../optim && python -m bmtc_optim recommend --date 2026-12-01   # PENDING recommendation (never applied automatically)

cd .. && pip install -r backend/requirements.txt
python -m backend.manage create-admin --username <name> --full-name "<Full Name>"   # prompts for a password
flask --app backend.app run --port 5000     # REST API on http://127.0.0.1:5000/api

# in a second terminal: the web interface (Node.js 20+)
cd frontend && npm ci && npm run dev        # http://127.0.0.1:5173 (passenger site; /admin for administrators)
```

The frontend dev server forwards `/api` to Flask, so no CORS setup is needed for local use. See
[`frontend/README.md`](frontend/README.md) for the pages, build and test commands.

Stop with `docker compose down`; add `-v` to also delete the database volumes.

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
| 8 | Documentation & release | ⏳ Planned |

## Documentation

- [`docs/IMPLEMENTATION_STATUS.md`](docs/IMPLEMENTATION_STATUS.md) — **current status, decisions awaiting review, how to resume**
- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md) — system architecture, data model, data generation, ML and optimization design
- [`docs/DECISIONS.md`](docs/DECISIONS.md) — decision register (what was decided, by whom, and why)
- [`docs/LIMITATIONS.md`](docs/LIMITATIONS.md) — modelling assumptions and known limitations
- [`docs/ROADMAP.md`](docs/ROADMAP.md) — milestones, deliverables and development workflow
- [`docs/ER_DIAGRAM.md`](docs/ER_DIAGRAM.md) — entity–relationship diagrams
- [`docs/NORMALIZATION.md`](docs/NORMALIZATION.md) — functional dependencies, 3NF analysis, documented denormalisation
- [`reference/SOURCES.md`](reference/SOURCES.md) — real-world reference data sources and provenance
- [`docs/SYNTHETIC_DATA_DESIGN.md`](docs/SYNTHETIC_DATA_DESIGN.md) — how the synthetic operational data is generated, and which columns are safe ML features
- [`docs/DATA_VALIDATION_REPORT.md`](docs/DATA_VALIDATION_REPORT.md) — latest validation of the generated dataset
- [`docs/ML_METHODOLOGY.md`](docs/ML_METHODOLOGY.md) — demand prediction design, leakage prevention and evaluation
- [`docs/ML_REPORT.md`](docs/ML_REPORT.md) — latest model comparison (overall, per route, weekday/weekend)
- [`docs/OPTIMIZER_METHODOLOGY.md`](docs/OPTIMIZER_METHODOLOGY.md) — two-stage ILP, uneven-loading term, validation method
- [`docs/OPTIMIZER_REPORT.md`](docs/OPTIMIZER_REPORT.md) — latest recommendation preview and backtest against current practice
- [`docs/API.md`](docs/API.md) — REST API reference: endpoints, authentication, errors
- [`frontend/README.md`](frontend/README.md) — web interface: pages, how to run, build and test
- [`docs/TESTING.md`](docs/TESTING.md) — test layers, how to run every suite, end-to-end isolation, integration findings and fixes

## Running the tests

```bash
docker compose up -d
pip install -r db/tests/requirements.txt -r datagen/requirements.txt -r backend/requirements.txt
python -m pytest                    # database, generator, ML, optimizer and API tests

cd frontend && npm ci
npm test                            # Vitest unit and component tests
npm run build                       # type check + production build
BMTC_ADMIN_USER=<name> BMTC_ADMIN_PASSWORD=<pw> npm run smoke   # Playwright smoke test (API + `npm run dev` running)

cd ../e2e && npm ci && cd ..
python e2e/run.py                   # end-to-end: integration (pytest over HTTP) + browser (Playwright) suites
python db/demo/run_demo.py          # SQL demonstration script (changes are rolled back)
```

`python e2e/run.py` clones the databases into `bmtc_e2e`, builds the frontend, starts the API and
the production build, runs both suites and cleans up; the application data is never changed. It
needs the full dataset and models (steps above). Details: [`docs/TESTING.md`](docs/TESTING.md).

The database and API tests create and drop their own test databases (`bmtc_test`, `bmtc_api_test`);
application data is not touched. The generator, ML and optimizer tests need no database. Data validation: `python -m bmtc_datagen validate`
(from `datagen/`).

## Licence

The reference data in `reference/data/` is derived from an ODbL-licensed dataset and is
therefore available under the ODbL 1.0 (see [`reference/data/LICENSE.md`](reference/data/LICENSE.md)).

Apart from that, no open-source licence has been granted. The source is publicly visible for academic
evaluation; all rights are reserved by the authors.
