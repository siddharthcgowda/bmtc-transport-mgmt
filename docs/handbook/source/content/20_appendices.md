@part Appendices | Reference material | End-to-end trace; Glossary; Endpoints; Tables; Files; Answers; Commands

#! End-to-end trace: one planning day {#trace}

This appendix follows **1 December 2026** — the first day after the generated history — from raw data to an approved allocation, naming the file, function, table or document at every step. Read it with the repository open; it ties the whole book together.

## 1. History exists (Chapters 9–10)

- `reference/scripts/build_reference.py` produced `reference/data/*.csv` from the pinned bmtc-gtfs commit: 20 routes, 767 stops, 9,177 timetable departures.
- `python -m bmtc_datagen all` generated six months (1 Jun – 30 Nov 2026): 616,914 trips, 35.9 million boardings, 7.65 million ticket-aggregate rows, 1,759 maintenance records, 623 complaints.
- `load.py` bulk-loaded the CSVs with all triggers active; `trg_maintenance_ai` filled `bus_availability`, the allocation triggers filled `allocation_history`; `sp_refresh_daily_demand` filled `daily_route_demand` (one row per route per day: `total_boarded`, `standee_trips`, …).
- `validate` ran 39 checks (peak-band standee share 18.0 %; off-peak 0.8 %).

## 2. Forecast (Chapter 11)

- `python -m bmtc_ml train` reads `daily_route_demand`, builds 16 features per route-day in `features.build_features` (lags shifted so day *d* sees only *d−1* and earlier), tunes on October, evaluates once on November (RF test WAPE 7.25 %), refits on Jul–Oct, and deploys the Random Forest.
- It writes one `model_version` row per model, the test-month predictions to `demand_prediction`, one `ml_runs` document to MongoDB, and the model files to the git-ignored `ml/artifacts/`.
- `predict(2026-12-01)` uses observations up to 30 Nov and stores 20 rows in `demand_prediction` with `lower_bound` / `upper_bound` from the empirical interval [−10.0 %, +11.5 %]. The total forecast is 212,431 passengers.

## 3. Recommendation (Chapter 12)

An administrator presses **Generate** for 1 Dec (or runs `python -m bmtc_optim recommend --date 2026-12-01`):

1. `POST /api/admin/recommendations` → `@admin_required` → `RecommendationIn` validated → `services.recommendations.generate`.
2. `allocation_checksum()` records `COUNT(*)` and `SUM(CRC32(...))` of `daily_allocation`.
3. `build_problem` reads: predictions for the date from the deployed model (D24); available buses (`sp_available_buses`, i.e. no non-AVAILABLE row in `bus_availability`); `v_route_min_service`; `route_band_profile` refreshed over the 28 days before the date (D23); trip-load quantiles from the same window; the status-quo allocation (latest earlier day, limited to available buses).
4. `solve`: Stage 1 minimises minimum-service shortfall (×M) plus expected standee-trips; Stage 2 fixes standees at the optimum and minimises $(|A|+1)\cdot$changes + buses used. CBC solves both.
5. Result for 1 Dec: expected standee-trips 3,191 → 1,518; buses used 215 → 237; 27 changes. (The greedy heuristic also reaches 1,518.)
6. `persist` writes `allocation_recommendation` (status PENDING), `recommendation_line` (one row per bus), `recommendation_route_summary` (one per route), and the explanation to `optimization_runs`.
7. The checksum is compared again: unchanged. The API returns 201 with the new ID.

## 4. Review and edit (Chapters 13–14)

- The detail page loads `GET /admin/recommendations/<id>` (header, routes, lines, explanation) and `GET /admin/fleet?date=2026-12-01`.
- Suppose bus 120 breaks down: `POST /admin/maintenance` inserts a `maintenance_record`; `trg_maintenance_ai` writes a BREAKDOWN row in `bus_availability`; the page now flags bus 120's line.
- The administrator removes that line (`DELETE …/lines/120`; `trg_recommendation_line_bd` checks the recommendation is PENDING) and moves another bus in (`PATCH …/lines/<bus>`; `trg_recommendation_line_bi` runs `fn_allocation_error`, then stores `is_admin_edit = TRUE`).

## 5. Approval (Chapters 6–7)

- The administrator ticks "I have reviewed…" and confirms. `POST /admin/recommendations/<id>/approve`.
- The API checks `day_operated(2026-12-01)` (no trips: false) and calls `db.call("sp_approve_recommendation", (id, uid), uid)`, which sets `@app_user_id`.
- Inside one transaction the procedure: locks the recommendation `FOR UPDATE`; checks PENDING, an active admin and at least one line; marks other PENDING recommendations for the date SUPERSEDED; deletes the day's `daily_allocation` (each delete audited by `trg_daily_allocation_ad`); inserts the lines with `source = 'RECOMMENDATION'` (each insert checked by `trg_daily_allocation_bi` → `fn_allocation_error`, audited by `trg_daily_allocation_ai`); sets status APPROVED with reviewer and time — `approved_marker` becomes the date, and its UNIQUE index guarantees no second approval for that day; commits.
- The API logs `recommendation.approved` to `event_logs` and returns the updated header.

## 6. The day operates

- From now on, any trip recorded for 1 Dec references `daily_allocation (cal_date, bus_id, route_id)` through the composite foreign key. Once a trip exists, the allocation for that bus and day can no longer be deleted or changed (error 1451, reported by the API as "Trips have already operated…").
- At the end of the day `sp_refresh_daily_demand` adds 1 Dec to `daily_route_demand`, and tomorrow's forecast can use it as `lag_1`.

The loop of the system's purpose is closed: history → forecast → recommendation → human decision → operation → new history.

#! Glossary {#glossary}

| Term | Meaning in this project |
|---|---|
| AM / PM peak | Time bands 07:00–10:30 and 16:30–20:00 (D17) |
| Allocation | Assignment of buses to routes for one day; official version in `daily_allocation` |
| α (critical-load ratio) | Peak-direction load in a band relative to the average load; from `route_band_profile` |
| Availability by exception | A bus is available unless a non-AVAILABLE `bus_availability` row exists |
| Backtest | Re-simulation of November with alternative allocations to measure real effect |
| Band, time band | One of five periods (EARLY, AM_PEAK, MIDDAY, PM_PEAK, LATE) used to evaluate crowding |
| bcrypt | Salted, deliberately slow password hash; cost 12 here |
| Big-M | A large constant that makes one objective term dominate another |
| Blueprint | Flask's grouping of routes under a URL prefix |
| CBC | COIN-OR Branch and Cut, the open-source ILP solver bundled with PuLP 2.9 |
| Carry-over boarding | Passengers who cannot board a full bus wait for the next one (D2) |
| Clustered index | InnoDB stores rows in primary-key order in the PK's B+-tree |
| Crush capacity | Maximum operational load, 80 (D12) |
| CSRF | Cross-site request forgery; prevented by SameSite cookies and a double-submit token |
| Cycle time $C$ | Round-trip time plus layover |
| Day operated | At least one trip recorded for the date; its allocation is then frozen |
| `deviation_1` | Yesterday's demand relative to the mean of the four previous same weekdays |
| Deployed model | The model named by the latest `ml_runs` document (currently Random Forest) |
| Direction | FROM_TTMC (away) or TO_TTMC (towards) |
| Exit handler | MySQL handler that rolls back and re-signals on any error inside a procedure |
| Generated column | Column computed from others; used for UNIQUE tricks and calendar attributes |
| GTFS | General Transit Feed Specification: zip of CSV tables describing a timetable |
| Headway | Time between consecutive departures in one direction |
| HttpOnly | Cookie attribute that hides the cookie from JavaScript |
| ILP | Integer linear program |
| JWT | JSON Web Token, signed; carries user ID and role |
| Layover | Time at a terminal between trips: max(10, round(0.1 × RT)) min (D17) |
| Leakage | Using information in training that would not be available at prediction time |
| Lexicographic optimisation | Optimise objectives in strict priority order (N2) |
| MAE / RMSE / WAPE / R² | Error metrics; WAPE = Σ|error| / Σ actual |
| Minimum service $m_r$ | $\max(1, \lceil C_r / H^{max} \rceil)$ buses (N3) |
| Optimistic concurrency | Update only if the state is still what was read; detect conflicts |
| PENDING / APPROVED / REJECTED / SUPERSEDED | Recommendation statuses |
| Provenance | Label `verified` / `approximate` / `synthetic` on every reference record |
| Rated capacity | Designed total load, 60 (D12) |
| Recommendation | Optimizer's proposed allocation; advisory until approved |
| Reserve floor ρ | Fraction of available buses held back (default 0) |
| Route factor $f_r$ | Synthetic multiplier creating a mismatch between planned supply and demand |
| SameSite=Lax | Cookie is not sent on cross-site POSTs |
| Seat-trip | One seat offered on one trip |
| SeedSequence | NumPy mechanism deriving independent random streams from a seed and keys |
| SIGNAL | MySQL statement raising an error (SQLSTATE 45000) with a message |
| Standee-trip | A trip on which at least one passenger stands (load > 40 at some point) |
| Status quo | The current allocation the optimizer compares against (D24) |
| Superkey | A key plus extra columns; `uq_da_trip_target` exists to be referenced by a FK |
| Synthetic | Generated data, not real BMTC operations |
| τ (trips per bus per band) | Band minutes inside service hours divided by $C$ |
| TTMC | Traffic and Transit Management Centre; here Banashankari (D15) |
| Uneven-loading term | Sample-average over J = 20 load quantiles (D22) |
| Validation month | October; used for tuning, selection and intervals |

#! API endpoint reference {#endpoints}

All paths are under `/api`. "Admin" means `@admin_required` (session cookie; CSRF header on mutations).

| # | Method | Path | Auth | Purpose |
|---|---|---|---|---|
| 1 | GET | `/health` | — | MySQL and MongoDB reachable |
| 2 | POST | `/auth/login` | — | Log in; sets cookies |
| 3 | POST | `/auth/logout` | — | Clear cookies |
| 4 | GET | `/auth/me` | Admin | Current user |
| 5 | GET | `/public/routes` | — | All routes |
| 6 | GET | `/public/routes/<route_no>` | — | Route with stop patterns |
| 7 | GET | `/public/routes/<route_no>/timetable` | — | Departures by day type |
| 8 | GET | `/public/routes/<route_no>/crowding` | — | Typical crowding (28 days) |
| 9 | GET | `/public/stops` | — | Stop search (`q`) |
| 10 | GET | `/public/search` | — | Routes between two stops |
| 11 | GET | `/public/fare` | — | Fare quote |
| 12 | POST | `/public/complaints` | — | Submit complaint |
| 13 | GET | `/public/complaints/<code>` | — | Track complaint |
| 14 | GET | `/admin/complaints` | Admin | List, filter, summary |
| 15 | GET | `/admin/complaints/<code>` | Admin | Full complaint |
| 16 | PATCH | `/admin/complaints/<code>` | Admin | Change status |
| 17 | GET | `/admin/dashboard` | Admin | KPIs for a date |
| 18 | GET | `/admin/fleet` | Admin | Fleet status for a date |
| 19 | GET | `/admin/allocations` | Admin | Allocation for a date |
| 20 | PUT | `/admin/allocations/<date>/<bus_id>` | Admin | Allocate or move a bus |
| 21 | DELETE | `/admin/allocations/<date>/<bus_id>` | Admin | Remove a bus |
| 22 | POST | `/admin/allocations/<date>/swap` | Admin | Swap two buses |
| 23 | GET | `/admin/allocation-history` | Admin | Audit trail |
| 24 | GET | `/admin/demand` | Admin | Daily route summary |
| 25 | GET | `/admin/overcrowding` | Admin | Standees per route; band profile |
| 26 | GET | `/admin/buses` | Admin | Bus list |
| 27 | PATCH | `/admin/buses/<bus_id>` | Admin | Retire / reactivate |
| 28 | GET | `/admin/maintenance` | Admin | Maintenance in a range |
| 29 | POST | `/admin/maintenance` | Admin | Record maintenance or breakdown |
| 30 | GET | `/admin/policy` | Admin | Policies, min service, bus types, slabs, bands |
| 31 | PATCH | `/admin/policy/<service_type>` | Admin | Max headway, reserve fraction |
| 32 | PATCH | `/admin/fare-slabs/<id>` | Admin | Change a fare |
| 33 | GET | `/admin/ml/models` | Admin | Model registry |
| 34 | GET | `/admin/ml/runs/latest` | Admin | Latest ML run document |
| 35 | GET | `/admin/ml/forecasts` | Admin | Predictions vs actuals |
| 36 | POST | `/admin/ml/forecasts` | Admin | Run one-day-ahead forecast |
| 37 | POST | `/admin/recommendations` | Admin | Generate (PENDING) |
| 38 | GET | `/admin/recommendations` | Admin | List |
| 39 | GET | `/admin/recommendations/<id>` | Admin | Detail + explanation |
| 40 | PATCH | `/admin/recommendations/<id>/lines/<bus_id>` | Admin | Edit a line |
| 41 | DELETE | `/admin/recommendations/<id>/lines/<bus_id>` | Admin | Remove a line |
| 42 | POST | `/admin/recommendations/<id>/approve` | Admin | Approve (one transaction) |
| 43 | POST | `/admin/recommendations/<id>/reject` | Admin | Reject with note |

Error body: `{"error": {"code", "message", "details"?}}`. Codes: 400 `bad_request`, 401 `unauthorized` / `session_expired` / `invalid_credentials`, 403 `forbidden`, 404 `not_found`, 409 `rule_violation` / `duplicate` / `in_use` / `invalid_transition` / `conflict` / `forecast_unavailable` / `missing_inputs` / `no_buses`, 413, 422 `validation_error` / `invalid_reference` / `constraint_violation`, 429 `too_many_attempts`, 500 `database_error` / `server_error`.

#! Database object reference {#tables}

## Tables (27)

| Table | Primary key | Holds | Filled by |
|---|---|---|---|
| `service_policy` | `service_type` | Max headway, reserve fraction per service type | synthetic defaults |
| `time_band` | `band_id` | Five half-open bands | synthetic defaults |
| `calendar_date` | `cal_date` | Date dimension with generated attributes | loader; API (D44) |
| `stop` | `stop_id` | 767 stops; one TTMC | reference |
| `depot` | `depot_id` | Notional depot | generator |
| `bus_type` | `bus_type_id` | Capacities 40/60/80 | synthetic defaults |
| `bus` | `bus_id` | 237 buses, lifecycle | generator |
| `route` | `route_id` | 20 routes, distances, round-trip time | reference |
| `route_stop` | `(route_id, direction, stop_sequence)` | Canonical patterns | reference |
| `route_bus_type_compat` | `(route_id, bus_type_id)` | Compatibility | generator |
| `fare_slab` | `fare_slab_id` | Stop-interval slabs → fare | synthetic defaults |
| `staff` | `staff_id` | 1,186 drivers and conductors | generator |
| `timetable` | `timetable_id` | 9,177 scheduled departures | reference |
| `app_user` | `user_id` | Administrators (bcrypt) | `backend.manage` |
| `bus_availability` | `(cal_date, bus_id)` | Exceptions only | `trg_maintenance_ai` |
| `maintenance_record` | `maintenance_id` | Maintenance and breakdowns | generator; API |
| `model_version` | `model_version_id` | ML model registry with metrics | ML |
| `demand_prediction` | `(route_id, cal_date, model_version_id)` | Forecasts with bounds | ML |
| `allocation_recommendation` | `recommendation_id` | Header, status, objective values | optimizer |
| `recommendation_line` | `(recommendation_id, bus_id)` | Proposed bus → route | optimizer; admin edits |
| `recommendation_route_summary` | `(recommendation_id, route_id)` | Current vs recommended per route | optimizer |
| `daily_allocation` | `(cal_date, bus_id)` | The official allocation | generator; approval; manual edits |
| `allocation_history` | `history_id` | Append-only audit | triggers |
| `trip` | `trip_id` | 616,914 operated trips with loads | generator |
| `trip_ticket_summary` | `(trip_id, fare_category, fare_slab_id)` | 7.65 M ticket aggregates | generator |
| `daily_route_demand` | `(route_id, cal_date)` | Daily summary (ML target) | `sp_refresh_daily_demand` |
| `route_band_profile` | `(route_id, band_id, direction)` | $h$, $\alpha$ per band | `sp_refresh_route_profiles` |

## Views (7)

`v_trip_load` (trip with seats, standing passengers, band) · `v_route_daily_summary` · `v_fleet_status` (availability and allocation per bus per date) · `v_route_stops_ordered` · `v_route_min_service` (N3) · `v_allocation_conflicts` (allocations made invalid by later maintenance) · `v_trip_ticket_mismatch` (tickets vs boardings check).

## Functions (4) and procedures (11)

Functions: `fn_allocation_error`, `fn_stop_intervals`, `fn_fare_slab_for`, `fn_journey_fare`.

Procedures: `sp_check_recommendation_line`, `sp_check_trip_crew` (helpers called by triggers), `sp_available_buses`, `sp_min_service`, `sp_refresh_daily_demand`, `sp_refresh_route_profiles`, `sp_approve_recommendation`, `sp_reject_recommendation`, `sp_swap_buses`, `sp_quote_fare`, `sp_routes_between_stops`.

## Triggers (17)

| Table | Triggers | Rule |
|---|---|---|
| `daily_allocation` | `_bi`, `_bu` | bus available, compatible, active |
| `daily_allocation` | `_ai`, `_au`, `_ad` | write `allocation_history` with `@app_user_id` |
| `allocation_history` | `_bu`, `_bd` | append-only |
| `recommendation_line` | `_bi`, `_bu`, `_bd` | PENDING only; bus valid for the date |
| `maintenance_record` | `_ai` | mark the bus unavailable for each day |
| `time_band` | `_bi`, `_bu` | no overlapping bands |
| `fare_slab` | `_bi`, `_bu` | no overlapping slabs |
| `trip` | `_bi`, `_bu` | driver and conductor roles valid |

## MongoDB collections (4)

`complaints` (validator; unique `tracking_code`) · `ml_runs` (unique `run_id`) · `optimization_runs` (unique `run_id`; by `recommendation_id`, `target_date`) · `event_logs` (by `at`, `event_type`).

#! File index {#files}

| Path | What to read it for |
|---|---|
| `README.md` | Overview, getting started, results |
| `docker-compose.yml` | Database containers and their settings |
| `.env.example` | Every configuration variable |
| `db/mysql/init/01_schema.sql` | All 27 tables, keys, constraints, generated columns |
| `db/mysql/init/02_views.sql` | The 7 views |
| `db/mysql/init/03_triggers.sql` | Triggers and `fn_allocation_error` |
| `db/mysql/init/04_procedures.sql` | Procedures and fare functions |
| `db/mysql/init/05_synthetic_defaults.sql` | Policies, bus type, slabs, bands — one source of synthetic values |
| `db/mongo/init/01_collections.js` | Validators and indexes |
| `db/demo/sql_demo.sql` | The DBMS concepts demonstrated on real data |
| `db/tests/` | 141 database tests |
| `reference/scripts/build_reference.py` | GTFS → reference CSVs |
| `reference/SOURCES.md` | Source register and licences |
| `datagen/config.yaml` | Every generator parameter |
| `datagen/bmtc_datagen/` | `demand.py`, `planner.py`, `simulate.py`, `load.py`, `validate.py`, … |
| `ml/config.yaml`, `ml/bmtc_ml/features.py`, `pipeline.py`, `predict.py` | Forecasting |
| `optim/config.yaml`, `optim/bmtc_optim/data.py`, `model.py`, `store.py`, `backtest.py` | Optimizer |
| `backend/app/` | The API (Chapter 13) |
| `backend/manage.py` | Admin account CLI |
| `frontend/src/api/client.ts` | Fetch wrapper, CSRF |
| `frontend/src/pages/admin/RecommendationDetailPage.tsx` | Review and approval UI |
| `e2e/stack.py`, `e2e/run.py` | Isolated end-to-end stack |
| `docs/DECISIONS.md`, `docs/LIMITATIONS.md`, `docs/SECURITY.md`, `docs/TESTING.md` | Registers used in Part VI |
| `docs/ML_REPORT.md`, `docs/OPTIMIZER_REPORT.md` | Full result tables |
| `docs/DEMO_GUIDE.md`, `docs/USER_GUIDE_*.md` | Presenting and using the system |

#! Answers to the review questions {#answers}

Short model answers. If yours differs, re-read the section before deciding which is right.

**Chapter 1.** (1) The forecast and the crowding model are approximations; a human must stay accountable for operations, and approval re-checks every rule at write time. (2) Real: routes, stops, stop order, distances, timetables (bmtc-gtfs). Generated: buses, staff, trips, loads, tickets, maintenance, complaints. (3) Demand has a strong weekly pattern; yesterday may be a Sunday. Baseline A (yesterday's demand) has test WAPE 11.5 % against 7.25 % for the forest.

**Chapter 2.** (1) $\lceil 177.8 / 30 \rceil = \lceil 5.93 \rceil = 6$ buses. (2) Minimisation pushes $S$ down until a constraint binds: to $L - c$ if positive, else to 0 — exactly the max. Maximising would make $S$ unbounded. (3) Yes: the window includes day *d* itself. Use `y.shift(1).rolling(7).mean()`. (4) The same-origin policy forbids a page from reading another origin's cookies.

**Chapter 3.** (1) It needs foreign keys to bus, route and calendar, and approval replaces many rows atomically together with triggers that validate each — multi-row ACID transactions and referential integrity. (2) MySQL first (model rows, predictions), then the MongoDB run document; a missing document is less harmful than a document describing rows that do not exist. (3) Lazy import keeps start-up fast and lets the rest of the API work if the heavy optimizer or ML dependencies are unavailable.

**Chapter 4.** (1) The generated column is NULL for ordinary stops and 1 for the TTMC; a unique index allows many NULLs but only one 1. (2) It is a superkey that the composite foreign key from `trip` must reference. (3) Deleting a bus would silently delete its audit history, defeating the purpose of an audit trail (the table intentionally has no FKs). (4) `SELECT bus_id, status FROM bus_availability WHERE cal_date = '2026-08-15' AND status <> 'AVAILABLE';` (5) It is derivable as `max_onboard − seats` (when positive); storing it would create an update anomaly. It is computed in `v_trip_load`.

**Chapter 5.** (1) 3NF, through the transitive dependency `trip_id → route_id → route_no`. (2) `daily_route_demand` is a declared summary refreshed by a procedure, used for performance and as the ML input; `standing_passengers` would be a per-row derived value with no benefit and a risk of inconsistency. (3) "The bus must be available on the allocation date": it needs another table (`bus_availability`), and CHECK constraints can only see the current row — so a trigger is used.

**Chapter 6.** (1) The error would be swallowed: the caller would see success although everything was rolled back. (2) Without the lock, two sessions could both read PENDING from their snapshots and both proceed (check-then-act race); `FOR UPDATE` reads the latest committed version and blocks the second session. (3) Yes. Against $[1,3]$: $3 \le 3$ and $1 \le 3$, so the intervals overlap and the trigger signals. (Against $[4, \text{NULL}]$, treated as $[4, 65535]$, it does not overlap, since $4 \le 3$ is false — but one overlap is enough.) (4) A day may already have a row (e.g. an earlier record covering the same day); the upsert keeps the newest status instead of failing with a duplicate key. (5) At the `INSERT … SELECT` of the lines into `daily_allocation`: `trg_daily_allocation_bi` calls `fn_allocation_error`, which returns the BREAKDOWN message; the handler rolls back and re-signals; the API returns 409 with "Bus N is unavailable on … (BREAKDOWN)", shown in the dialog.

**Chapter 7.** (1) To end any implicit transaction from earlier reads, so the work runs on a fresh snapshot. (2) The UNIQUE index on the generated column `approved_marker`. (3) The human "think time" is long and conflicts are rare; holding a lock that long would block others, and MongoDB offers atomic single-document conditional updates. (4) A becomes SUPERSEDED (when B is approved), B is APPROVED; the allocation equals B's lines.

**Chapter 8.** (1) To display it without a cross-store join, and to keep it meaningful even if IDs changed; it is denormalised for reads. (2) `{"refs.route_id": 1, created_at: -1}`; `{status: 1, created_at: -1}` (prefix `status`). (3) No: `cal_date` is not the leftmost column; `ix_trip_date_route (cal_date, route_id)` serves that query.

**Chapter 9.** (1) GTFS stores individual trips with their stop times; different trips of a route may call at different stops. The canonical pattern is the most frequent sequence. (2) The median is robust to a few malformed or exceptional trips. (3) That the value was derived from the pinned bmtc-gtfs commit (itself derived from the official app), with the source URL recorded — not that it was checked against BMTC directly.

**Chapter 10.** (1) The numbers each worker draws would depend on scheduling order and the number of workers; per-task `SeedSequence` streams make each route-day independent of who simulates it. (2) It creates a mismatch between planned supply and demand; with $f_r = 1$ everywhere the historical plan would roughly match demand and the optimizer would find little to improve. (3) Real boarding at a crowded stop is not first-come-first-served by destination; a random subset without replacement preserves the mix of destinations among those who board, and the result stays reproducible. (4) With an odd number of buses, departures alternated between gaps of about 4 and 12 minutes instead of an even headway; a check of departure gaps per route and direction (all within a small tolerance of $C/n$) would have caught it — such a test now exists.

**Chapter 11.** (1) `shift` moves by rows, not days; if a day is missing, `shift(1)` would return the value from two days ago as "yesterday". Example: rows for 1 and 3 Aug only; `lag_1` on 3 Aug would be 1 Aug's demand. Reindexing inserts a NaN row for 2 Aug. (2) On a complete grid they are identical (both average $d-7 \ldots d-1$); the shift-first form makes the intent obvious and is safer if the window or the shift is later changed. (3) No: choosing by test would turn the test month into a validation set and make the reported result optimistic; the 6-passenger difference is also within noise. (4) Overall R² mostly measures separating busy routes from quiet ones; within 375-D the day-to-day variation is largely random noise the features cannot predict. (5) `lag_1` mixes the weekly pattern with the persistent deviation; dividing by the weekday level isolates "unusually busy for its weekday", which persists into tomorrow.

**Chapter 12.** (1) $\tau = 210 / 62.6 = 3.35$ trips per bus. (2) Any feasible solution's standee term is at most $\sum_{r,b}\max_j(\rho_j)L_{r,b}$ (even with zero buses); $M$ exceeds it by 1, so one unit of shortfall always costs more than all standees. (3) Buses of the same type are interchangeable for the objective; only the number per route matters, and Stage 2 then chooses which buses. Counting also removes symmetric duplicate solutions. (4) Buses used can differ by at most $|A|$; a weight of $|A|+1$ guarantees one change always outweighs any difference in buses used — a weight of 2 would let the solver trade one change for two buses. (5) A large bus fits routes A and B, a small bus only A. Greedy gives the large bus to A (largest marginal benefit), then the small bus can only go to A too, leaving B with nothing; the optimum is small→A, large→B. (6) Fractional trips per band and fixed cycle times; load quantiles measured under the old allocation; bunching from delays; static band shares.

**Chapter 13.** (1) The log must never describe a change that was then rolled back, and a logging failure must never undo a committed business change. (2) Only 1644 (SIGNAL from triggers and procedures), because those messages were written for users; other driver messages may reveal table and constraint names. (3) Which usernames exist: unknown names would fail instantly, real ones after a bcrypt check. (4) To refuse disabled accounts immediately rather than when the token expires. (5) The `trg_recommendation_line_b*` triggers refuse changes to lines of non-PENDING recommendations.

**Chapter 14.** (1) The JWT is in an HttpOnly cookie invisible to JavaScript; the SPA calls `GET /api/auth/me`. (2) Select date A, then quickly date B; B's response arrives first and A's second; without `seq` the page would show A's data under B. With `seq`, A's response is ignored. (3) Passenger pages need no session; checking would add a request and could show spurious 401 behaviour. (4) It survives reloads, can be bookmarked and shared, and persists across pages. (5) It states the consequence (replaces the official allocation for that date); disables confirm until the review box is ticked; disables both buttons and dismissal while busy; shows any refusal inside the dialog.

**Chapter 15.** (1) Any injected script can read `localStorage` and exfiltrate the token; cookies are attached automatically by the browser, so a foreign site can trigger authenticated requests. (2) SameSite=Lax stops the cookie on cross-site POSTs; the attacker cannot read the CSRF cookie to produce the header (and the custom header would need a CORS pre-flight the API refuses). (3) Accidentally storing a plaintext password (or anything not a bcrypt hash). (4) On the next request after 10:00: `@admin_required` re-reads `is_active` from `app_user` on every call. (5) Even a valid account or buggy code cannot create invalid states; rules hold regardless of the caller.

**Chapter 16.** (1) A partial rollback (e.g. delete kept, insert undone) would still raise the exception; only asserting the state proves atomicity. (2) It checks a relation between two runs (features unchanged when the future changes) rather than a known answer; it would catch any feature that reads day *d* or later. (3) Roles and names are what users and assistive technology perceive; class names change with styling, and role-based queries double as accessibility checks. (4) Nothing under test reads it, and cloning millions of rows would slow every run. (5) A database test (`test_fares.py`): the rule lives in SQL functions and a slab table; it is fast and needs no API or browser.

**Chapter 17.** (1) Init scripts run only on an empty volume; run `docker compose down -v && docker compose up -d` and repeat the data steps (or apply an `ALTER TABLE` by hand). (2) `LOAD DATA LOCAL INFILE` reads files from the client machine, which the server must allow; the second lets a non-SUPER user create functions and triggers while binary logging is on. (3) The cookies belong to the API's origin, so the page on port 8080 cannot read `csrf_access_token` and sends no `X-CSRF-TOKEN` header; mutating requests fail CSRF verification. (4) `python -m bmtc_optim recommend --date <date> --dry-run`.

**Chapter 18.** (1) Open-ended; e.g. D16 (generated trips) — replaying the real timetable would make trips independent of the allocation, breaking the link between buses allocated and service offered. (2) If boardings depended on supply, the target would mix demand with past allocation decisions; a model trained on it would partly learn the old allocation. (3) Each stage has a plain meaning and no arbitrary trade-off constant needs justifying. (4) `bus_type` rows and compatibility data; generator capacities per bus; `v_trip_load` seats per bus (already per type); optimizer counts per type $y_{c,r}$ and capacity per type; the crowding model's seat term; UI showing types.

**Chapter 19.** (1) The model learns structure the generator put in; good accuracy shows the pipeline works and is leak-free, which is necessary before real data arrives. (2) In favour: the baseline "current practice" is deliberately imperfect (D18). Against: the optimizer's crowding estimate under-counts standees (81 % captured), so it may under-allocate busy routes. (3) The page shows old expected standee-trips that no longer describe what is being approved, so the administrator may approve a worse plan believing it is good. (4) Intraday reassignment: allocation keyed by date would need a time dimension (bus, route, time period), changing keys, triggers, the trip FK and every query.

#! Command cheat sheet {#commands}

## Setup

```bash
cp .env.example .env                                   # then edit passwords and keys
python -c "import secrets; print(secrets.token_hex(32))"
docker compose up -d && docker compose ps
pip install -r datagen/requirements.txt -r ml/requirements.txt -r optim/requirements.txt \
            -r backend/requirements.txt -r db/tests/requirements.txt
```

## Data, models, recommendation

```bash
(cd datagen && python -m bmtc_datagen all)                         # generate + load + validate
(cd datagen && python -m bmtc_datagen generate --days 7 --workers 4)
(cd datagen && python -m bmtc_datagen validate)
(cd ml && python -m bmtc_ml train)
(cd ml && python -m bmtc_ml predict --date 2026-12-01)
(cd optim && python -m bmtc_optim recommend --date 2026-12-01 [--reserve 0.05] [--forecast] [--dry-run])
(cd optim && python -m bmtc_optim backtest)
python reference/scripts/validate_reference.py
```

## Application

```bash
python -m backend.manage create-admin --username <u> --full-name "<Name>"
python -m backend.manage set-password --username <u>
python -m backend.manage deactivate --username <u>
flask --app backend.app run --port 5000
(cd frontend && npm ci && npm run dev)             # http://127.0.0.1:5173
(cd frontend && npm run build && npm run preview)  # production bundle on :4173
```

## Tests

```bash
python -m pytest                                  # 232
python -m pytest db/tests/test_transactions.py -v
(cd frontend && npm test)                         # 43
(cd e2e && npm ci) && python e2e/run.py           # 19 + 15
python e2e/run.py --only api | --only browser | --skip-build | --keep
python db/demo/run_demo.py
```

## Databases

```bash
docker exec -it bmtc-mysql mysql -u bmtc_app -p bmtc_ttmc
docker exec -it bmtc-mongo mongosh -u bmtc_admin -p --authenticationDatabase admin bmtc_ttmc
docker compose down -v                            # full reset (deletes data)
```
