# Normalisation and design principles {#nf}

The stated target is **3NF for all base tables, with documented exceptions** (`docs/NORMALIZATION.md`). `db/tests/test_schema_structure.py` checks part of it automatically: every table has a PK and every FK is indexed; seven tables lack the columns that would be transitively dependent (e.g. `trip` has no `route_no`, `seating_capacity` or `standing_passengers`; `recommendation_line` has no `target_date`); no base table has a `*standing*` column; calendar attributes are generated; natural keys are unique. The analysis below, based on the implemented schema, confirms the target and makes two exceptions more precise.

## 1NF, 2NF, 3NF and BCNF in this schema

- **1NF.** All 27 tables have a PK and every column is atomic. Repeating groups are child tables: a route's stops → `route_stop`; permitted bus types → `route_bus_type_compat`; a recommendation's assignments → `recommendation_line`; a trip's tickets → `trip_ticket_summary`. Variable structures (complaint details, run explanations) are kept out of MySQL (Section 5).
- **2NF.** In every composite-key table each non-key attribute depends on the whole key: `daily_allocation (cal_date, bus_id) → route_id, source`; `route_stop (route_id, direction, stop_sequence) → stop_id, distance, offset` (a stop's name depends on `stop_id` alone, so it lives in `stop`); `trip_ticket_summary (trip_id, fare_category, fare_slab_id) → count, revenue` (a slab's fare lives in `fare_slab`); `demand_prediction (route_id, cal_date, model_version_id) → value, bounds`.
- **3NF.** The main functional dependencies are each stored once:

| Functional dependency | Stored only in |
|---|---|
| `bus_type_id → seating, rated, crush capacity` | `bus_type` (not in `bus`, not in `trip`) |
| `bus_id → bus_type_id, depot_id, registration_no` | `bus` |
| `route_id → route_no, service_type, terminals, distance` | `route` |
| `service_type → max_headway_min, service hours` | `service_policy` |
| `stop_id → stop_name, coordinates` | `stop` |
| `fare_slab_id → interval range, fare_inr` | `fare_slab` |

  `standing_passengers` depends on `max_onboard` and on the seating capacity, which is reached only through `trip → bus → bus_type`. Storing it would be a transitive dependency and would go stale if a type's seats changed. It is therefore derived in `v_trip_load`.
- **BCNF.** `route_stop` has two candidate keys, the PK and `UNIQUE (route_id, direction, stop_id)`. Both determinants are keys, so the table is in BCNF. `calendar_date` derives `day_of_week` and `is_weekend` from the key with generated columns, so they cannot be inconsistent.

## Deliberate, controlled redundancy

| Where | Redundant fact | Why it is acceptable |
|---|---|---|
| `trip.route_id` | `trip_id → (cal_date, bus_id) → route_id` is transitive | Route queries via `ix_trip_route_date`; consistency **enforced** by the composite FK to the superkey, so no update anomaly |
| `daily_route_demand` | Sums and maxima over `trip` ⋈ `bus_type` | ML target and dashboards; rebuilt by `sp_refresh_daily_demand` |
| `route_band_profile` | h and α over a trip window | Optimizer input; rebuilt by `sp_refresh_route_profiles` (28 days before the target) |
| `recommendation_route_summary`, `allocation_recommendation` totals | Optimizer figures shown to the admin | Immutable snapshot of the decision; line edits **not** re-scored (D36) |
| `stop.ttmc_marker`, `allocation_recommendation.approved_marker` | Generated from other columns | Exist only to carry a UNIQUE index (one TTMC; one APPROVED per date) |
| `trip_ticket_summary.revenue_inr` | Count × fare at the time | A historical fact, not a copy of the current fare |

**Key choices.** *Surrogate keys* (AUTO_INCREMENT INT) identify entities whose natural keys are long or may change; the natural keys stay UNIQUE (`route_no`, `registration_no`, `employee_code`, `gtfs_stop_id`). *Natural composite keys* express rules directly: `PRIMARY KEY (cal_date, bus_id)` *is* "one route per bus per day". *Domain tables*: `service_policy` uses the natural key `service_type`; `time_band` and `fare_slab` use small fixed ids.
