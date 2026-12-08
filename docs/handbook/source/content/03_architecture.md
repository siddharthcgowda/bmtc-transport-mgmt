# Architecture and repository tour {#architecture}

## The components

The system is made of six components. Two are databases, two are offline Python packages that the API also calls, and two make up the web application.

@fig architecture.png | Component architecture. The browser talks only to the Flask API. The API reaches MySQL with parameterised SQL and MongoDB with PyMongo, and imports the ML and optimizer packages as ordinary Python modules. | 0.98

| Component | Technology | Responsibility |
|---|---|---|
| MySQL database | MySQL 8.4, InnoDB | System of record: 27 tables, 7 views, 11 stored procedures, 4 stored functions, 17 triggers. All integrity-critical data and rules. |
| MongoDB database | MongoDB 7 | Four collections with `$jsonSchema` validators: `complaints`, `ml_runs`, `optimization_runs`, `event_logs`. Semi-structured documents only. |
| Data generator | Python, NumPy, pandas (`datagen/`) | Builds six months of synthetic operations from the reference data, loads them, validates them (39 checks). |
| Forecasting | scikit-learn (`ml/`) | Features, two baselines, Random Forest and Histogram Gradient Boosting; training, selection, registry, next-day prediction. |
| Optimizer | PuLP 2.9 + CBC (`optim/`) | Builds the allocation problem from the database, solves the two-stage ILP, stores PENDING recommendations and explanations, backtests. |
| REST API | Flask 3, mysql-connector, PyMongo, pydantic, flask-jwt-extended, bcrypt (`backend/`) | 43 endpoints for passengers and administrators; authentication; error mapping. |
| Frontend | React 18, TypeScript, Vite, MUI, Recharts, React Router 7 (`frontend/`) | Passenger pages and the administrator console. |

Docker Compose (`docker-compose.yml`) runs the two databases locally with their initialisation scripts; the Python packages and the web application run directly on the developer's machine.

## Why two databases?

The project's decision D5 is precise about the split: **MongoDB stores complaints, ML and optimisation run documents, and event logs; everything integrity-critical stays in MySQL.**

The reasoning is worth absorbing because it applies far beyond this project:

- **Allocations, recommendations, trips and fleet data have rigid structure and cross-table rules** (a trip must match an allocation, an allocation must use an available compatible bus, only one approved recommendation per day). These are exactly what foreign keys, unique constraints, triggers and transactions are for. Putting them in a document store would mean re-implementing those guarantees in application code.
- **Complaints have category-specific fields** (a delay complaint has a minutes-late value, an overcrowding complaint does not) and a growing status history — a natural document with an embedded array.
- **An ML training run** produces nested results: metrics per model, per route and per segment, hyperparameter grids, feature importances. Normalising that into tables would create a dozen tables that are written once and only ever read whole. As a document it is one insert and one read.
- **An optimisation run** stores the full explanation of a recommendation (per-route, per-band loads, capacities, marginal benefits, a what-if at the forecast's upper bound) for display.
- **Event logs** are append-only, schema-light audit events.

The two stores are linked by identifiers: `model_version.mongo_run_id` ↔ `ml_runs.run_id`, and `allocation_recommendation.mongo_run_id` ↔ `optimization_runs.run_id`. Because there is no distributed transaction across the two databases, the project follows a fixed rule: **write MySQL first, commit, then write MongoDB.** If the MongoDB write fails, the MySQL data is still consistent and only the explanation document is missing; the reverse order could leave an orphan document pointing at data that was rolled back.

> [!KEY] Polyglot persistence with a clear rule
> Use the relational database for anything whose correctness depends on relationships between records, and the document store only for self-contained documents. Link them with identifiers, and write the system of record first.

## Data flow through the system

Follow the data from the outside world to the screen:

1. `reference/scripts/build_reference.py` reads the GTFS feed and writes clean CSVs of 20 routes, 767 stops, ordered stop patterns and timetables to `reference/data/`.
2. `python -m bmtc_datagen generate` reads those CSVs plus `datagen/config.yaml` and the capacities and fare slabs in `db/mysql/init/05_synthetic_defaults.sql`, and writes synthetic CSVs and a JSON file of complaints to `datagen/output/`.
3. `python -m bmtc_datagen load` bulk-loads them into MySQL (`LOAD DATA LOCAL INFILE`) with all triggers active, inserts the complaints into MongoDB, and calls the refresh procedures that build `daily_route_demand`.
4. `python -m bmtc_datagen validate` runs 39 consistency checks against the loaded database.
5. `python -m bmtc_ml train` reads `daily_route_demand`, trains and selects models, and writes `model_version`, `demand_prediction` and a MongoDB `ml_runs` document. `python -m bmtc_ml predict --date 2026-12-01` writes the next-day forecast.
6. `python -m bmtc_optim recommend --date 2026-12-01` (or the API's `POST /api/admin/recommendations`) builds and solves the allocation problem and stores a PENDING recommendation.
7. The administrator reviews it in the browser; `POST …/approve` calls `sp_approve_recommendation`, which writes `daily_allocation`.

@fig datagen_flow.png | The offline pipeline that produces the database contents, from GTFS to a validated database. | 0.95

## Repository tour

The repository is a mono-repo: every component lives in one Git repository, in its own top-level folder.

```text
bmtc-transport-mgmt/
├── README.md                  Project overview and quick start
├── docker-compose.yml         MySQL 8.4 + MongoDB 7 for local development
├── .env.example               Template for secrets (copied to .env, never committed)
├── pytest.ini                 Test discovery for all Python test suites
├── reference/                 Real data from GTFS
│   ├── scripts/build_reference.py, validate_reference.py
│   ├── data/                  routes.csv, stops.csv, route_stops.csv, timetable.csv, ...
│   └── SOURCES.md             Provenance and licence (ODbL)
├── db/
│   ├── mysql/init/            01_schema.sql 02_views.sql 03_triggers.sql
│   │                          04_procedures.sql 05_synthetic_defaults.sql
│   ├── mongo/init/            01_collections.js (validators and indexes)
│   ├── demo/                  sql_demo.sql + run_demo.py (21-step SQL demonstration)
│   └── tests/                 141 database tests
├── datagen/                   Synthetic data generator (package bmtc_datagen)
│   ├── config.yaml            Every synthetic assumption
│   └── bmtc_datagen/          common demand fleet simulate generate load validate
├── ml/                        Demand forecasting (package bmtc_ml)
│   ├── config.yaml            Seed, splits, hyperparameter grids
│   └── bmtc_ml/               common features models pipeline predict report
├── optim/                     Allocation optimizer (package bmtc_optim)
│   ├── config.yaml            Reserve, profile window, quantiles, solver settings
│   └── bmtc_optim/            model data store backtest report
├── backend/                   Flask API (package backend.app)
│   ├── app/                   __init__ config db auth errors schemas
│   │   ├── routes/            public complaints admin ml recommendations
│   │   └── services/          recommendations.py
│   ├── manage.py              Create administrator accounts
│   └── tests/                 43 API tests
├── frontend/                  React + TypeScript single-page application
│   └── src/                   api/ auth/ components/ lib/ pages/public pages/admin test/
├── e2e/                       Integration (pytest over HTTP) and Playwright browser tests
└── docs/                      20 documents: architecture, decisions, reports, guides, screenshots
```

> [!TIP] Where to start reading the code
> If you only have an hour, read in this order: `db/mysql/init/01_schema.sql` (the data model), `db/mysql/init/03_triggers.sql` and `04_procedures.sql` (the rules), `optim/bmtc_optim/model.py` (the optimizer, 280 lines), `ml/bmtc_ml/features.py` (83 lines), `backend/app/routes/recommendations.py` (how approval works), and `frontend/src/pages/admin/RecommendationDetailPage.tsx` (what the administrator sees).

### Size of each component

| Component | Main source files | Approximate lines |
|---|---|---|
| SQL (schema, views, triggers, procedures, defaults) | 5 | 1,230 |
| MongoDB initialisation | 1 | 200 |
| Data generator | 9 | 1,310 |
| ML | 8 | 620 |
| Optimizer | 7 | 890 |
| Backend | 15 | 1,530 |
| Frontend (TypeScript/TSX) | 54 | 5,550 |

These are small numbers for a system of this scope. The reason is the design principle below.

## Design principles

Five principles recur in every chapter. Recognising them will help you predict how an unfamiliar part of the code works.

1. **The database enforces the rules.** If a rule can be expressed as a key, a constraint, a generated column, a trigger or a procedure, it lives in MySQL. The API cannot bypass it, nor can the data generator, a test, or an administrator using a SQL client. Python code checks rules only to produce friendlier error messages (for example D43), never as the only guard.
2. **Recommend, never decide.** The optimizer writes only PENDING recommendation tables. The official allocation changes only through explicit administrator actions. This is enforced three ways: by the code structure, by a checksum compared before and after each run, and by a test that scans the optimizer package for SQL that writes `daily_allocation` (D26, D30).
3. **Reproducibility.** Every random draw comes from a seeded generator whose seed is derived from a global seed and the purpose of the draw. Running the pipeline twice gives byte-identical data (checked by a SHA-256 manifest) and identical models.
4. **Honesty about data.** Every reference record has a provenance label, every synthetic figure is labelled in the interface, and every assumption is in a configuration file with a comment and a decision number.
5. **Thin glue, tested boundaries.** Each Python package exposes pure functions that take plain data (`solve(problem)`, `build_features(history, routes)`, `bus_trips(static, buses)`) and are unit-tested without a database; separate functions do the database input and output.

## How the components are wired at run time

The Flask application adds the `ml/`, `optim/` and `datagen/` folders to `sys.path` at start-up, so it can `import bmtc_optim` and `import bmtc_ml`. These imports happen *inside* the request handler that needs them (lazy imports), so the API starts quickly and passenger endpoints never load scikit-learn or PuLP.

```python
# backend/app/__init__.py
for _pkg in ("ml", "optim", "datagen"):
    _p = str(config.REPO / _pkg)
    if _p not in sys.path:
        sys.path.append(_p)
```

The ML and optimizer packages open their *own* database connections when run from the command line. When called from the API, the recommendation service passes the API's pooled MySQL connection to `build_problem`, so the whole generation runs on the request's connection.

In development the React app is served by Vite on port 5173 and calls `/api/...` on its own origin; Vite proxies these requests to Flask on port 5000 (D33). The browser therefore sees a single origin, cookies are first-party, and the CSRF cookie is readable by the page — exactly as it would be behind a production reverse proxy.

> [!Q] Check your understanding
> 1. Give two reasons why `daily_allocation` must be in MySQL rather than MongoDB.
> 2. The ML training run writes to both databases. In which order, and why?
> 3. Why does the API import `bmtc_optim` inside the request handler rather than at the top of the module?
