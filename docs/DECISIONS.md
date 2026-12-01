# Decision Register

Records each significant design decision, its status and the reasoning behind it.
Status values: **Approved** (agreed by the team), **Proposed** (awaiting approval),
**Superseded** (replaced by a later decision).

| ID | Decision | Status | Rationale |
|---|---|---|---|
| D1 | Time bands are used **only** to estimate how daily demand is distributed over the day and to evaluate overcrowding. Every bus serves exactly one route for the whole day; there is no intraday reassignment. | Approved | Standing is driven by peak-period loads; daily totals alone would hide peak overcrowding. |
| D2 | Passenger demand is generated independently of fleet supply. There is no `left_behind` field. Passengers who cannot board a full bus (crush limit) wait for the next service on the same route and direction; every passenger eventually boards. | Approved | Keeps daily boardings equal to daily demand (a clean ML target) while still producing overcrowding. Documented as a simulation assumption. |
| D3 | Scope: 15–25 routes that originate from or terminate at Banashankari TTMC, served by one notional fleet pool. Every reference record carries a source URL and a provenance label (`verified` / `approximate` / `synthetic`). No unverifiable BMTC fact is presented as real. | Approved | Manageable scope; academic honesty about data origin. |
| D4 | Tickets are stored only as aggregates per trip × fare stage pair × fare category. No individual ticket records. | Approved | Six months of individual tickets would be ~10–15 M rows with little analytical benefit. |
| D5 | MongoDB stores complaints, ML/optimization run documents and event logs. Recommendations, allocations and all integrity-critical data stay in MySQL. | Approved | Mongo is used only where documents are genuinely semi-structured; approval must be transactional. |
| D6 | The optimizer enforces compatibility, minimum service and reserve-bus rules. | Approved | Detailed in N2 and N3. |
| D7 | Drivers and conductors are operational records only; they are not part of the optimization. | Approved | Keeps the optimization focused and explainable. |
| D8 | Data period 1 Jun – 30 Nov 2026. Chronological split: train Jun–Sep, validate Oct, test Nov. | Approved | Six months of history; chronological split prevents leakage. |
| D9 | Build order: database → data → ML → optimizer → backend → frontend. | Approved | De-risks the novel components first and fixes the interfaces the backend wraps. |
| D10 | Passengers do not log in; complaints are tracked with a tracking code. Admins authenticate with JWT (HttpOnly cookie) and bcrypt-hashed passwords. | Approved | Minimises scope without compromising admin security. |
| N1 | Overcrowding is evaluated separately for each direction (towards TTMC and away from TTMC). | Approved | Peak flows are directional; a combined figure would understate peak-direction crowding. |
| N2 | Two-stage (lexicographic) optimization: Stage 1 minimises minimum-service shortfall then standee-trips; Stage 2 holds standing at its optimum and minimises changes versus the current allocation, then buses used. Reserve floor ρ defaults to 0 % and is configurable by the admin. | Approved | Avoids arbitrary objective weights; surplus buses stay in reserve rather than being assigned arbitrarily. |
| N3 | Minimum buses per route are derived from a configurable maximum-headway policy: `m[r] = max(1, ⌈C[r] / H_max[service_type]⌉)`. | Approved | Standard transit fleet-sizing relation; no hand-picked bus counts. |

| D11 | **Public holidays are out of scope.** No holiday calendar is researched or stored; `calendar_date` has no holiday attributes and there is no holiday-specific logic. Synthetic demand uses day-of-week (weekday/weekend, Friday and Saturday effects) and route-specific variation only. | Approved | Avoids an unverifiable dependency; keeps the calendar dimension and ML features simple. |
| D12 | **One common bus type** for the whole fleet with three distinct capacities: seating **40** (maximum seated) < rated **60** (designed total) < crush **80** (maximum operational load). Values are **synthetic assumptions**, not BMTC specifications, configured in one place (`db/mysql/init/05_synthetic_defaults.sql`, or one `bus_type` row at runtime). No other bus-type variations. | Approved | No verifiable capacity data; a single type keeps the optimizer and data explainable. Standing is measured against seating capacity. |
| D13 | Routes **500-A** and **V-500A** are excluded (each number maps to two GTFS routes with different service types). Not investigated further. They are distinct from the selected routes **500-CA** and **V-500CA**. | Approved | Avoids ambiguous identities in the reference dataset. |
| D14 | **Stop-count fare model.** Fare depends on the number of stop intervals between the boarding and destination stops on the same route and direction (`seq(destination) − seq(boarding)` from `route_stop`), mapped to a network-wide `fare_slab` (min / max intervals → fare). Slabs are illustrative **synthetic** values, configurable in `05_synthetic_defaults.sql`; not BMTC fare rules. Replaces the distance/fare-stage model (`fare_stage_fare`, `route_stop.fare_stage` removed). | Approved | Simple, explainable, normalized (no fares per route or stop), and exercises ordered joins, functions and validation. |
| D15 | **Terminal identity.** The GTFS stop/station named **"Banashankari Bus Station"** (`station:banashankari`, platforms 1–9 and three stand-alone stop IDs) is treated as **Banashankari TTMC**. The source name is preserved in the data; the equivalence and its evidence are documented in `reference/SOURCES.md`. | Approved | The source dataset never uses the name "TTMC". |

| D16 | **Trips are generated from the daily allocation**: *n* buses on a route run staggered round trips (`cycle / n` apart, half starting at each terminal) from 05:00 to 23:00. The real GTFS timetable sizes the planned fleet per route but is not replayed trip by trip. | Implemented (M2) — for review | Keeps trips consistent with the allocation and with the optimizer's trips-per-bus assumption. |
| D17 | **Synthetic operating policy** in `datagen/config.yaml`: service 05:00–23:00; maximum headway Ordinary 30, Vajra 40, Vayu Vajra 60 min; layover = max(10 min, 10 % of round trip); five time bands (EARLY, AM_PEAK, MIDDAY, PM_PEAK, LATE). | Implemented (M2) — for review | These values are not published by BMTC; they are explicit, labelled assumptions. |
| D18 | **Historical ("current practice") allocation**: buses keep a home route, spares replace unavailable buses, and each month up to 2 buses move from the least to the most crowded route. | Implemented (M2) — for review | A plausible, deliberately imperfect baseline that leaves room for the optimizer to improve. |

| D19 | **ML forecasting setup.** One-day-ahead forecast (origin d−1). 16 features from route attributes, calendar, lagged demand and lagged crowding only. Chronological splits Jul–Sep / Oct / Nov (June is history). Final models refitted on Jul–Oct. "Gradient Boosting" is scikit-learn's `HistGradientBoostingRegressor`. | Implemented (M3) — for review | Leakage-safe and simple; fits the approved split (D8) once 29 days of lag history are reserved. |
| D20 | **Model selection by validation MAE only.** The deployed model (currently Random Forest) is the learned model with the lowest validation MAE; the test month is evaluated once, afterwards. | Implemented (M3) — for review | Avoids optimistic, test-tuned results. |
| D21 | **Storage of ML outputs.** Every model (baselines included) is a `model_version` row; test-month predictions of all models and the deployed model's next-day forecast go to `demand_prediction` with empirical 10–90 % bounds from validation errors; one MongoDB `ml_runs` document per run; model files in git-ignored `ml/artifacts/` with a `registry.json` naming the deployed version. | Implemented (M3) — for review | Uses the approved tables without schema changes; MySQL first, then MongoDB (architecture §2). |

### Consequences of D11, D12 and D14

- `calendar_date.is_holiday` / `holiday_name` and their CHECK constraint were removed; `bus_type.service_type` was removed (a single type is not built for one service class); capacities must satisfy seating < rated < crush.
- `route_bus_type_compat` and the compatibility triggers are **kept** as a schema mechanism (and tested with a second, test-only type), but in project data every route is compatible with the single type.
- Because all buses are identical, the optimizer's choice is effectively *how many* buses each route gets; Stage 2 (minimise changes versus the current allocation) decides *which* buses, so individual assignments stay meaningful and stable.
- The route's service type (Ordinary / Vajra / Vayu Vajra) remains verified reference data and still selects the maximum-headway policy (N3).
- Fare model: new `fare_slab` table, functions `fn_stop_intervals`, `fn_fare_slab_for`, `fn_journey_fare`, procedure `sp_quote_fare`; `route_stop` gains UNIQUE (route_id, direction, stop_id); `trip_ticket_summary` is aggregated per trip × fare category × fare slab.

## Process decisions

| ID | Decision | Status |
|---|---|---|
| P1 | Milestone-based commits. Each milestone is tested, reviewed by the team and approved before it is committed and pushed. | Approved |
| P2 | `main` is kept stable. Substantial modules (Milestones 2–6) are developed on `feature/<module>` branches and merged after approval. No pull requests unless requested. | Approved |
| P3 | Generated datasets, trained model binaries and database dumps are not committed; they are reproducible from code + seed. Dumps may be attached to a GitHub Release. | Approved |
| P4 | Secrets live only in `.env` (git-ignored). `.env.example` contains placeholders. | Approved |
