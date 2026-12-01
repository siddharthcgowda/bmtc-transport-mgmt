# Normalization Notes

Target: **Third Normal Form (3NF)** for all base tables, with three documented exceptions
(summary tables). Automated checks: `db/tests/test_schema_structure.py`.

## 1NF

- Every table has a primary key (tested).
- All attributes are atomic. Repeating groups are modelled as child tables:
  a route's stops → `route_stop`; a route's permitted bus types → `route_bus_type_compat`;
  a recommendation's assignments → `recommendation_line`; a trip's tickets → `trip_ticket_summary`.
- Variable-structure data (complaint details, run explanations) is **not** forced into relational
  columns; it lives in MongoDB (decision D5).

## 2NF (no partial dependency on a composite key)

| Table | Key | Non-key attributes depend on the whole key because… |
|---|---|---|
| `route_stop` | (route_id, direction, stop_sequence); also candidate key (route_id, direction, stop_id) | `stop_id`, distance and offset describe one position in one direction of one route. Stop name/coordinates depend on `stop_id` alone, so they are in `stop`, not here. |
| `daily_allocation` | (cal_date, bus_id) | `route_id`, `source` describe the bus *on that day*. Bus attributes are in `bus`. |
| `bus_availability` | (cal_date, bus_id) | status is per bus per day. |
| `trip_ticket_summary` | (trip_id, fare_category, fare_slab_id) | count and revenue are per aggregate cell; slab ranges and fares are facts about the slab, so they stay in `fare_slab`. |
| `recommendation_line` | (recommendation_id, bus_id) | `route_id` is the route for that bus in that recommendation; `target_date` is a fact about the recommendation, so it stays in `allocation_recommendation`. |
| `demand_prediction` | (route_id, cal_date, model_version_id) | the predicted value depends on all three. |
| `route_band_profile` | (route_id, band_id, direction) | `h` and `α` are per route × band × direction. |

## 3NF (no transitive dependency)

Key functional dependencies and where each is stored:

| Functional dependency | Stored in | Not duplicated in |
|---|---|---|
| bus_type_id → seating, rated, crush capacity, fuel, AC | `bus_type` | `bus`, `trip` |
| bus_id → bus_type_id, depot, registration | `bus` | `trip`, `daily_allocation` |
| route_id → route_no, service_type, terminals, distance, round trip | `route` | `trip`, `daily_allocation`, `route_stop` |
| service_type → max_headway, service hours, reserve fraction | `service_policy` | `route`, `bus_type` |
| stop_id → name, coordinates | `stop` | `route_stop` |
| cal_date → day_of_week, is_weekend | `calendar_date` (generated columns) | — |
| fare_slab_id → min/max intervals, fare | `fare_slab` (one network-wide table) | `route`, `route_stop`, `trip_ticket_summary` |
| (route_id, direction, stop_id) → stop_sequence | `route_stop` | — (journey intervals are computed, never stored) |

**Standing passengers** depend on `max_onboard` (trip) *and* `seating_capacity`, which is reached
only through `trip → bus → bus_type`. Storing it in `trip` would create a transitive dependency
and an update anomaly (changing a bus type's seats would leave stale values). It is therefore
**derived in the view `v_trip_load`**, never stored (tested: no base-table column named
`*standing*`).

**Journey fares** are not stored per route or per stop. The number of stop intervals between a
boarding and destination stop is a function of their two `route_stop` positions, and the fare is a
function of that count via `fare_slab`; both are computed by `fn_stop_intervals` /
`fn_journey_fare`. Storing fares per stop pair would duplicate the slab table across every route
and create update anomalies when a slab fare changes. `trip_ticket_summary.revenue_inr` is the
amount actually charged at the time (a historical fact), not a copy of the current slab fare.

**Generated columns** `calendar_date.day_of_week` / `is_weekend` are functions of the key; MySQL
computes them, so they cannot become inconsistent.

## Deliberate, documented denormalisation

| Table | Derived from | Why | Kept consistent by |
|---|---|---|---|
| `daily_route_demand` | `trip` ⋈ `bus` ⋈ `bus_type` | ML training and dashboards would otherwise aggregate ~200 k trips per request | `sp_refresh_daily_demand` (transactional, idempotent) |
| `route_band_profile` | `trip` ⋈ `time_band` | `h` and `α` are optimizer inputs computed over a window | `sp_refresh_route_profiles` |
| `recommendation_route_summary` | optimizer output | an immutable snapshot of what the admin was shown when deciding | written once per recommendation |

## Other integrity mechanisms

| Rule | Mechanism |
|---|---|
| At most one TTMC stop | UNIQUE on generated column `stop.ttmc_marker` |
| A stop appears once per route pattern | UNIQUE (route_id, direction, stop_id) on `route_stop` |
| Fare slabs do not overlap | triggers on `fare_slab` (NULL max treated as unbounded) |
| One common bus type, seating < rated < crush | CHECK constraints on `bus_type`; defaults in `05_synthetic_defaults.sql` |
| At most one APPROVED recommendation per date | UNIQUE on generated column `allocation_recommendation.approved_marker` |
| A trip's (date, bus, route) must match the official allocation | composite FK `trip → daily_allocation(cal_date, bus_id, route_id)` |
| Allocations only for available, active, commissioned, compatible buses | triggers via `fn_allocation_error` |
| Recommendations frozen once reviewed | triggers on `recommendation_line` |
| Time bands do not overlap | triggers on `time_band` |
| Driver/conductor roles on trips | triggers on `trip` |
| Audit trail is append-only | triggers on `allocation_history` |
