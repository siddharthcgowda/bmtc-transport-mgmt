# System Architecture — v1.0

Public Transport Management System for BMTC routes at Banashankari TTMC.
This document is the approved baseline design, updated for the **v1.0.0 release** (all milestones
implemented; §9 summarises how the implementation realises it). Changes are recorded in
[`DECISIONS.md`](DECISIONS.md); assumptions and limitations are in
[`LIMITATIONS.md`](LIMITATIONS.md); security in [`SECURITY.md`](SECURITY.md); tests in
[`TESTING.md`](TESTING.md).

---

## 1. Problem statement

Buses on routes serving Banashankari TTMC are overcrowded on some routes and some days,
partly because buses are not distributed across routes in proportion to demand. The system:

1. forecasts **total daily passenger demand per route** for a target date (ML), and
2. recommends **which individual available bus should serve which route for that entire day**
   so that expected standing passengers are minimised (optimization).

The recommendation is advisory. An administrator compares it with the current allocation,
may edit it, and approves or rejects it. **No automated component ever writes the official
allocation.**

### Scope

**Guiding principle.** This is an academic DBMS project. Its purpose is to demonstrate relational
design and normalization, keys, constraints and indexes, complex SQL, views, stored procedures,
triggers, transactions, MySQL–MongoDB integration, and a practical application of ML and
optimization. It does **not** attempt to reproduce BMTC's real database or operations. Real
reference data is used where readily available; otherwise consistency, reproducibility and
clearly stated assumptions take priority (see the decision register, D11 onwards).

- Routes that **originate from or terminate at** Banashankari TTMC; 15–25 routes (**20** implemented).
- One notional fleet pool dedicated to these routes (planned ~120–160 buses; the generated fleet has
  **237**: the buses the real weekday timetable needs plus 10 % spares, see `SYNTHETIC_DATA_DESIGN.md`).
- Six months of synthetic operational history, 1 Jun – 30 Nov 2026.
- One allocation per operating day; a bus serves one route all day.

### User roles

| Role | Authentication | Capabilities |
|---|---|---|
| Passenger | none | Browse routes, stops, timetables, typical crowding; file and track complaints |
| Administrator | JWT (HttpOnly cookie), bcrypt password hash | Fleet availability, maintenance and bus lifecycle; manual allocation; analytics; predictions; generate, edit, approve, reject recommendations; policy and fares; manage complaints |

---

## 2. Component architecture

```
┌──────────────────────────────────────────────────────────────┐
│ React + TypeScript (Vite, MUI, Recharts)                      │
│   /            passenger pages (public)                       │
│   /admin/*     admin pages (role = ADMIN)                     │
└───────────────────────────┬──────────────────────────────────┘
                            │ REST / JSON
┌───────────────────────────▼──────────────────────────────────┐
│ Flask API                                                     │
│  blueprints: auth · public · complaints · admin · ml ·        │
│              recommendations          (43 endpoints)         │
│  parameterised SQL (views, procedures) / PyMongo              │
│                ─► bmtc_ml.predict / bmtc_optim (solve)        │
└──────┬───────────────────────┬────────────────────┬──────────┘
       │                       │                    │
┌──────▼───────┐       ┌───────▼──────┐     ┌───────▼──────────────┐
│ MySQL 8.4    │       │ MongoDB 7    │     │ ml/     optim/       │
│ system of    │       │ complaints   │     │ pure-Python packages,│
│ record       │       │ run documents│     │ CLI-runnable and     │
│              │       │ event logs   │     │ unit-testable        │
└──────▲───────┘       └──────────────┘     └──────────────────────┘
       │ bulk load
┌──────┴──────────────────────────────────────────────┐
│ datagen/  (offline; config.yaml + one global seed)   │
│ reference/*.csv (with provenance) → generated CSVs  │
└─────────────────────────────────────────────────────┘
```

### Design principles

Endpoint reference: [`API.md`](API.md).

- **SQL is visible.** The backend uses parameterised SQL through `mysql-connector-python`
  (a connection pool, no ORM), so joins, views and stored procedures are explicit and demonstrable.
- **ML and optimization are independent packages** with no Flask dependency. They are
  tested offline and invoked by the API.
- **MySQL is the system of record.** Whenever an operation touches both stores, MySQL
  commits first; the MongoDB document is then written under the same `run_id`, and that
  write is idempotent so it can be retried. There are no distributed transactions.
- **Reproducibility.** Data generation and model training are deterministic given the
  configuration and seed. Generated data and model binaries are not committed.

### Key data flows

| Flow | Steps |
|---|---|
| Forecast | Admin selects date → `bmtc_ml.predict(date)` reads `daily_route_demand` + calendar → writes `demand_prediction` (with `model_version_id`) → run document to Mongo `ml_runs` |
| Recommend | Admin requests recommendation → `sp_available_buses(date)`, compatibility, `service_policy`, `route_band_profile`, predictions → `bmtc_optim` (build_problem, solve) → `allocation_recommendation` + `recommendation_line` + `recommendation_route_summary` (MySQL) → explanation to Mongo `optimization_runs` |
| Approve | Admin edits lines → `sp_approve_recommendation(rec_id, admin_id)` validates and replaces `daily_allocation` for that date in **one transaction**; triggers enforce availability and compatibility and write `allocation_history` |
| Complaint | Passenger submits → validated against MySQL references → stored in Mongo `complaints` → tracking code returned |

---

## 3. Data model

### 3.1 MySQL (relational, target 3NF)

**Reference / master**

| Table | Purpose / key attributes |
|---|---|
| `bus_type` | model, length, fuel, is_ac, `seating_capacity` < `rated_capacity` < `crush_capacity`, provenance. The project fleet uses **one** common synthetic type with configurable capacities (D12) |
| `depot` | fleet base (single row initially) |
| `bus` | synthetic registration ID, `bus_type_id`, depot, commissioned date, operational status |
| `route` | route number, origin/destination stop, distance_km, round_trip_min, layover_min, service_type, provenance, source_url |
| `stop` | name, latitude, longitude, provenance, source_url |
| `route_stop` | PK (route_id, direction, sequence); UNIQUE (route_id, direction, stop_id); distance from origin, scheduled offset |
| `route_bus_type_compat` | many-to-many: which bus types may operate which routes |
| `staff` | role (driver / conductor), synthetic identity, licence attributes |
| `fare_slab` | network-wide synthetic stop-count fare slabs: min / max stop intervals → fare (D14) |

**Policy & calendar**

| Table | Purpose |
|---|---|
| `service_policy` | per service type: `max_headway_min`, service start/end, default reserve fraction ρ |
| `time_band` | band ID, start time, end time |
| `calendar_date` | date dimension: day of week, weekend (generated columns); no holiday attributes (D11) |
| `timetable` | route, day type, direction, scheduled departure |

**Operations**

| Table | Purpose |
|---|---|
| `bus_availability` | PK (date, bus_id): status and reason |
| `maintenance_record` | bus, start/end, type (scheduled/breakdown), cost, notes |
| `daily_allocation` | PK (date, bus_id) → route_id; source (manual/recommendation), recommendation_id |
| `allocation_history` | trigger-maintained audit of every allocation change |
| `trip` | date, route, bus, driver, conductor, direction, scheduled/actual times, `total_boarded`, `max_onboard` |
| `trip_ticket_summary` | trip × fare category (regular / Shakti / pass) × fare slab → ticket count, revenue charged |

**Derived summaries** (deliberate, documented denormalisation; refreshed by stored procedures)

| Table | Purpose |
|---|---|
| `daily_route_demand` | per route-day: boardings, trips, peak load, standee-trips |
| `route_band_profile` | per route × band × direction: historical demand share `h`, critical-load ratio `α` |

**ML & optimization**

| Table | Purpose |
|---|---|
| `model_version` | algorithm, training window, headline metrics, artefact path |
| `demand_prediction` | (route, date, model_version) → predicted demand, optional interval |
| `allocation_recommendation` | target date, model version, status (PENDING / APPROVED / REJECTED / SUPERSEDED), objective values, created_by, reviewed_by |
| `recommendation_line` | recommendation, bus → route, admin-edited flag |
| `recommendation_route_summary` | per route: current vs recommended buses, predicted demand, expected standee-trips (current / recommended), minimum-service shortfall |

**Users:** `app_user` (role, bcrypt password hash).

Standing passengers are **never stored**; they are derived in the view `v_trip_load` as
`GREATEST(0, max_onboard − seating_capacity)` via `bus → bus_type`, avoiding a transitive
dependency.

### 3.2 DBMS concepts and where they are used

| Concept | Application feature |
|---|---|
| Views | `v_trip_load`, `v_route_daily_summary`, `v_fleet_status`, `v_route_stops_ordered` |
| Stored procedures | `sp_approve_recommendation`, `sp_refresh_daily_demand`, `sp_refresh_route_profiles`, `sp_available_buses`, `sp_min_service`, `sp_swap_buses`, `sp_quote_fare`, `sp_routes_between_stops` |
| Stored functions | `fn_allocation_error` (shared trigger rule); `fn_stop_intervals`, `fn_fare_slab_for`, `fn_journey_fare` (fare model) |
| Triggers | Reject allocation of unavailable/in-maintenance buses; reject incompatible bus types (cross-table rule a CHECK cannot express); audit allocation changes; mark bus unavailable on breakdown |
| Transactions | Recommendation approval; bus swap; demonstrated rollback on conflict |
| Complex joins | Stop-to-stop route search with fares (self-join on `route_stop`); overcrowding by route × band; current vs recommended comparison |
| Indexes | `trip(date, route_id)`, `trip(bus_id, date)`, `route_stop(stop_id)`; index use checked with `EXPLAIN` in `db/tests` |
| Constraints | PK/FK, UNIQUE route number, CHECK (`max_onboard ≤ total_boarded`, positive capacities), ENUM statuses |

### 3.2a Milestone 1 implementation refinements

All are additive refinements made while writing the DDL; none changes an approved entity,
relationship or optimization structure. Listed here so nothing changes silently.

| # | Refinement | Reason |
|---|---|---|
| 1 | `route_stop` key is (route_id, **direction**, stop_sequence) | Stop order differs by direction (announced in Milestone 0) |
| 2 | `route_stop.scheduled_offset_min` | Verified scheduled minutes from the first stop; enables "next departure at this stop" |
| 3 | Fare stages replaced by the stop-count fare model: `fare_slab`, fare functions, `UNIQUE (route_id, direction, stop_id)` on `route_stop`; `trip_ticket_summary` keyed by fare slab | Decision D14 (see §3.4) |
| 4 | `route.layover_provenance` | Layover is not published; it will be a labelled synthetic policy value |
| 5 | `bus.lifecycle` (ACTIVE / RETIRED) as the bus's only status | Day-level status lives only in `bus_availability`, avoiding redundancy |
| 6 | `bus_type` is not tied to a service type; capacities must satisfy seating < rated < crush | One common bus type serves all routes (D12) |
| 7 | `timetable` has a surrogate key and no uniqueness on departure time | The real timetable contains genuine same-minute duplicate departures |
| 8 | UNIQUE generated columns `stop.ttmc_marker`, `allocation_recommendation.approved_marker` | Enforce "one TTMC" and "one approved recommendation per date" declaratively |
| 9 | Composite FK `trip(cal_date, bus_id, route_id)` → `daily_allocation` | A trip must match the official allocation; operated days cannot be re-allocated |
| 10 | `daily_route_demand.overcrowded_trips`, `model_version.mongo_run_id` | Dashboard metric; cross-store link for ML runs |
| 11 | Availability semantics: a bus is available unless a non-AVAILABLE `bus_availability` row exists | Avoids ~29 k "AVAILABLE" rows; maintenance trigger writes the exceptions |
| 12 | Extra read models: `v_route_min_service`, `v_allocation_conflicts`, `v_trip_ticket_mismatch`; procedures `sp_reject_recommendation`, `sp_routes_between_stops`; function `fn_allocation_error` | Support approved features (N3, approval workflow, stop-to-stop search, data validation) |
| 13 | `staff` holds licence fields with a CHECK for drivers; trips allow a NULL conductor | Driver-only (e.g. electric) services issue tickets without a conductor |
| 14 | `05_synthetic_defaults.sql` holds the single bus type (40 / 60 / 80) and the fare slabs | One place to configure synthetic assumptions (D12, D14) |

See also [`ER_DIAGRAM.md`](ER_DIAGRAM.md) and [`NORMALIZATION.md`](NORMALIZATION.md).

### 3.4 Stop-count fare model (D14)

The fare depends only on how many **stop intervals** a passenger travels on one route and
direction. It is an illustrative synthetic model, not BMTC's fare rules.

```
intervals = seq(destination) − seq(boarding)     using route_stop for that route AND direction
fare      = fare_slab.fare_inr  where  min_intervals ≤ intervals ≤ max_intervals (NULL = no limit)
```

- Each direction has its own ordered sequence, so return journeys are computed on the reverse
  pattern. A stop appears at most once per pattern (UNIQUE), so a stop identifies its position.
- Rejected: stops not on that route and direction; destination at or before the boarding stop.
- Example (stops 1–7): 2→5 and 4→7 are both 3 intervals and cost the same; 1→7 is 6 intervals.
- Slabs are network-wide (not repeated per route or stop), may not overlap (trigger), and the last
  slab is open-ended. Default slabs (synthetic, in `05_synthetic_defaults.sql`):

| Stop intervals | 1–3 | 4–7 | 8–12 | 13–18 | 19–25 | 26+ |
|---|---|---|---|---|---|---|
| Fare (₹) | 10 | 15 | 20 | 25 | 30 | 35 |

- Ticket aggregates are stored per trip × fare category × fare slab; `revenue_inr` records the
  amount charged, so later fare reconfiguration does not rewrite history.

### 3.3 MongoDB (document)

| Collection | Why a document store |
|---|---|
| `complaints` | Free text, category-specific fields, embedded status history and replies, optional attachments. References (`route_id`, `bus_id`, `trip_id`) validated by the backend against MySQL. |
| `ml_runs` | Hyperparameters, feature importances, per-segment metrics — schema varies across experiments. |
| `optimization_runs` | Full per-route/band explanations, solver statistics, what-if results — nested, read-mostly. |
| `event_logs` | Append-only operational/audit events with flexible payloads. |

Each collection has a JSON-schema validator and the indexes its queries need.

---

## 4. Synthetic data generation (implemented in Milestone 2)

Full design, parameters and ML-feature guidance: [`SYNTHETIC_DATA_DESIGN.md`](SYNTHETIC_DATA_DESIGN.md).
Latest validation: [`DATA_VALIDATION_REPORT.md`](DATA_VALIDATION_REPORT.md).

### 4.1 Principles

- `datagen/config.yaml` holds every generator parameter. One global seed; every random draw is
  keyed by (seed, stage, route, direction, day), so output is byte-identical regardless of
  processing order or number of workers.
- Bus capacities and fare slabs are read from `db/mysql/init/05_synthetic_defaults.sql` (the one
  configured source, D12 and D14). The loader checks that the database holds the same values.
- Real reference data (`reference/`) stays separate from generated data. Fleet registrations and
  staff are always synthetic and visibly so (e.g. `SYN-BUS-0001`).

### 4.2 Generation order

1. Reference network (routes, stops, stop patterns, timetable) and synthetic policy (service hours,
   headways, time bands, layover)
2. Planned buses per route from the real weekday timetable (at least the N3 minimum), fleet (+10 % spares), staff
3. Maintenance schedule and breakdowns → availability (derived by the DB trigger on load)
4. Latent daily demand per route (D11: weekday/weekend only)
5. Month by month: "current practice" allocation → trips → stop-level passenger simulation →
   planner adjusts next month towards the most crowded routes
6. Ticket aggregates per trip × fare category × fare slab (D4, D14); complaints (MongoDB)
7. Bulk load with triggers active → `sp_refresh_daily_demand`, `sp_refresh_route_profiles` → validation

### 4.3 Demand model

```
D[r,d] = Base[r] · DOW[profile(r), dow(d)] · exp(u[r,d])
u[r,d] = φ · u[r,d−1] + η,     η ~ N(0, σ_r²)
```

- Four synthetic route profiles (IT corridor, city, suburban, airport) with day-of-week
  multipliers (Friday uplift, lower weekends). No public holidays or seasonality (D11).
- A per-route factor creates a persistent mismatch between timetable and demand, and so
  persistent overcrowding on some routes. AR(1) noise gives day-to-day persistence.
- Within a day: a 50/50 direction split, and a base level plus morning and evening peaks (morning
  dominant away from the TTMC, evening dominant towards it; damped at weekends).

### 4.4 Trips and boarding simulation (decision D2)

- **Trips are generated from the allocation:** *n* buses on a route run round trips from 05:00 to
  23:00 at an even headway of `cycle / n` in each direction; buses that can start with a return
  trip begin the day at the far terminal (D27). The real timetable sizes
  the plan but its exact departure times are not replayed. This matches the optimizer's
  trips-per-bus assumption.
- Passengers arrive at each stop between bus passings and pick a destination further along the
  pattern. A bus boards up to its **crush capacity (80)**; anyone left behind **waits for the next
  bus** in the same direction.
- Per trip: `total_boarded` and `max_onboard`. Per route-day: Σ `total_boarded` = realised demand
  exactly, so the ML target is true demand. End-of-day over-crush cases: 0.

### 4.5 Validation (39 checks, all passing)

Row counts, passenger conservation, capacity, ticket and revenue reconciliation, Shakti only on
Ordinary services, allocation and crew consistency, minimum service, day-of-week ratios within
tolerance, plausible crowding by band and route, optimizer-input profiles, and MongoDB complaint
references. Byte-identical regeneration is covered by a unit test and a full 183-day rerun.

---

## 5. Demand forecasting (ML) — implemented in Milestone 3

Details: [`ML_METHODOLOGY.md`](ML_METHODOLOGY.md) · results: [`ML_REPORT.md`](ML_REPORT.md).

- **Target:** total daily boardings per route (`daily_route_demand.total_boarded`).
- **Forecast origin:** end of day d−1 for day d. Features come only from observations before d,
  computed on a complete daily grid per route; tests check this.
- **Features (16):** static route attributes; day of week and weekend; demand lags (1, 7, 14),
  same-weekday mean of the last 4 weeks, 7- and 28-day rolling means, yesterday's deviation from
  its usual weekday level; lagged crowding. Same-day operations and the day's allocation are
  **excluded**.
- **Split:** chronological. Train Jul–Sep (June supplies the 29 days of history needed),
  validate Oct (tuning, selection, intervals), test Nov (evaluated once). Final models are
  refitted on Jul–Oct.
- **Models:** Baseline A (same weekday last week), Baseline B (4-week same-weekday mean),
  Random Forest, HistGradientBoosting. The deployed model is chosen by **validation** MAE.
- **Metrics:** MAE, RMSE, R², WAPE, overall, per route and weekday vs weekend.
- **Integration:** every model is registered in `model_version`; predictions with empirical
  intervals go to `demand_prediction`; one MongoDB `ml_runs` document per run; models are saved
  in `ml/artifacts/` (git-ignored).
- **Framing:** results show the pipeline recovers structure built into the generator; they
  are not claims about real BMTC accuracy.

---

## 6. Allocation optimization — implemented in Milestone 4

Implementation details, the uneven-loading extension (D22) and validation: [`OPTIMIZER_METHODOLOGY.md`](OPTIMIZER_METHODOLOGY.md) · results: [`OPTIMIZER_REPORT.md`](OPTIMIZER_REPORT.md). The formulation below is the approved design; the implementation multiplies each band load by J = 20 trip-load quantiles ρ_j (`S[r,b,dir,j] ≥ ρ_j·L − capacity`, objective averaged over j), which equals this formulation when J = 1.

### 6.1 Notation

| Symbol | Meaning |
|---|---|
| `A` | buses available on the target date |
| `R`, `B` | routes; time bands |
| `dir` | direction: towards TTMC / away from TTMC |
| `C[r]` | cycle time = round-trip time + layover (one trip each direction) |
| `τ[r,b]` | (minutes of band b within service hours) / `C[r]` — average trips per bus per direction in band b |
| `D̂[r]` | forecast daily demand |
| `h[r,b,dir]` | historical share of daily demand in band b and direction dir |
| `α[r,b,dir]` | historical critical-load ratio = Σ max_onboard / Σ total_boarded |
| `L[r,b,dir]` | expected critical load = `D̂[r] · h[r,b,dir] · α[r,b,dir]` |
| `m[r]` | minimum buses = `max(1, ⌈C[r] / H_max[service_type(r)]⌉)` |
| `ρ` | reserve floor fraction (default 0) |

### 6.2 Variables

- `x[i,r] ∈ {0,1}` — bus i serves route r all day
- `S[r,b,dir] ≥ 0` — expected standee-trips
- `u[r] ≥ 0`, integer — minimum-service shortfall

### 6.3 Constraints

```
S[r,b,dir] ≥ L[r,b,dir] − Σ_i seats[i] · τ[r,b] · x[i,r]     ∀ r, b, dir   (seats[i] equal for all buses, D12)
Σ_r x[i,r] ≤ 1                                               ∀ i ∈ A
x[i,r] = 0                       if type(i) not compatible with r
Σ_i x[i,r] + u[r] ≥ m[r]                                     ∀ r
Σ_i Σ_r x[i,r] ≤ |A| − ⌈ρ · |A|⌉
```

### 6.4 Two-stage solve

1. **Stage 1:** minimise `M · Σ u[r] + Σ S[r,b,dir]` (M exceeds any attainable standee
   total) — meet minimum service first, then reduce standing.
2. **Stage 2:** constrain `Σ S ≤ S*(1 + ε_tol)` and `Σ u ≤ u*`; minimise changes versus the
   current allocation, then buses used. Buses that do not reduce standing remain in reserve.

`max(0, ·)` is linearised exactly because `S` is minimised. The release problem size (237 buses ×
20 routes binaries) solves in under a second with CBC.

### 6.5 Output to the administrator

Per route and band: forecast load, seat-trips provided, expected standee-trips; the current
allocation evaluated with the same formulas; residual standing and minimum-service
shortfalls; marginal benefit of one more bus per route; greedy-heuristic comparison; a
high-demand (upper forecast interval) what-if.

---

## 7. Application features

**Passenger:** route list/search; route detail with ordered stops; stop-to-stop search;
timetable and next departures; complaint submission and tracking. *Should:* typical-crowding
indicator by route and hour; stop-count fare quote (`sp_quote_fare`). *Could:* stop map.

**Administrator:** login; CRUD for buses, routes, stops, route stops, staff, maintenance;
fleet availability by date; demand history; predictions vs actuals; recommendation
generate → compare → edit → approve/reject; manual allocation editing; overcrowding
dashboard; complaint management. *Should:* model metrics; audit log; bus swap.
*Could:* DBMS showcase page.

**Delivered in v1.0** (user guides: [passenger](USER_GUIDE_PASSENGER.md), [administrator](USER_GUIDE_ADMIN.md)):

| Feature | Status |
|---|---|
| Passenger: route list/search, ordered stops, stop-to-stop search, timetable and next departures, complaints and tracking | ✅ |
| Passenger *should*: typical crowding by time band, stop-count fare quote | ✅ |
| Passenger *could*: stop map | — not built (future scope) |
| Admin: login, fleet availability, maintenance, bus retire/reactivate, demand history, predictions vs actuals, recommendation workflow, manual allocation, overcrowding dashboard, complaint management | ✅ |
| Admin: create/edit/delete of routes, stops, route stops and staff | — not built: no API endpoints (D40); master data is loaded from the reference data and generator |
| Admin *should*: model metrics, bus swap | ✅ |
| Admin *should*: audit log | ✅ allocation history page (database audit trail); the MongoDB `event_logs` have no viewer |
| Admin *could*: DBMS showcase page | ✅ as a script: `db/demo/sql_demo.sql` (D46) |
| Policy and fare-slab settings | ✅ |

---

## 8. Security

- Secrets only in `.env` (git-ignored); `.env.example` holds placeholders.
- Passwords hashed with bcrypt; JWT in HttpOnly, SameSite=Lax cookies with double-submit CSRF
  protection on state-changing requests; role and active-account checks on every admin endpoint;
  login rate limiting; admin accounts only created through the `backend.manage` CLI (no defaults).
- The application refuses placeholder or short secrets outside development and testing.
- All SQL parameterised; database ports bound to localhost in Docker Compose.
- The application uses a dedicated MySQL user, not `root` (its privileges cover the whole
  application database; tighter grants and a non-root MongoDB user are listed in `SECURITY.md`).

Full list of measures and what a deployment would still need: [`SECURITY.md`](SECURITY.md).

---

## 9. Implementation summary (v1.0.0)

| Component | Implementation | Documentation |
|---|---|---|
| MySQL 8.4 | 27 tables, 7 views, 11 stored procedures, 4 functions, 17 triggers (`db/mysql/init`) | [`ER_DIAGRAM.md`](ER_DIAGRAM.md), [`NORMALIZATION.md`](NORMALIZATION.md), [`db/README.md`](../db/README.md) |
| MongoDB 7 | 4 collections with `$jsonSchema` validators and indexes (`db/mongo/init`) | §3.3 |
| Reference data | 20 real routes, stops, stop order and timetables from bmtc-gtfs (ODbL) | [`reference/SOURCES.md`](../reference/SOURCES.md) |
| Synthetic data | `datagen/`: six months, 237 buses, ~617 k trips, 623 complaints; 39 validation checks | [`SYNTHETIC_DATA_DESIGN.md`](SYNTHETIC_DATA_DESIGN.md), [`DATA_VALIDATION_REPORT.md`](DATA_VALIDATION_REPORT.md) |
| ML | `ml/` (`bmtc_ml`): baselines, Random Forest (deployed), HistGradientBoosting; one-day-ahead forecast | [`ML_METHODOLOGY.md`](ML_METHODOLOGY.md), [`ML_REPORT.md`](ML_REPORT.md) |
| Optimizer | `optim/` (`bmtc_optim`): two-stage ILP (PuLP 2.9 + CBC) with the uneven-loading term (D22) | [`OPTIMIZER_METHODOLOGY.md`](OPTIMIZER_METHODOLOGY.md), [`OPTIMIZER_REPORT.md`](OPTIMIZER_REPORT.md) |
| API | `backend/`: Flask, 43 endpoints, JWT cookie + CSRF | [`API.md`](API.md) |
| Web interface | `frontend/`: React 18 + TypeScript, Vite, MUI, Recharts | [`frontend/README.md`](../frontend/README.md), user guides |
| Tests | 232 pytest, 43 Vitest, 19 integration + 15 browser end-to-end tests | [`TESTING.md`](TESTING.md) |

Deviations from the baseline design are all recorded in the decision register; the most important
are the uneven-loading term in the optimizer (D22, for review), the stop-count fare model (D14), the
operated-day and planning-day API behaviour found during integration (D43–D44), and the features not
built listed in §7.
