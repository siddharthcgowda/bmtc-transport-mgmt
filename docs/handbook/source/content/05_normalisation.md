# Normalisation and design trade-offs {#normalisation}

The schema targets **Third Normal Form (3NF)** for every base table, with three documented exceptions. This chapter checks that claim table by table, using the definitions you know from your DBMS course, and then examines the exceptions and the other integrity mechanisms. The project's own notes are in `docs/NORMALIZATION.md`, and `db/tests/test_schema_structure.py` checks parts of it automatically.

## A quick reminder

- **1NF**: every attribute is atomic and every table has a key — no repeating groups or lists in a column.
- **2NF**: 1NF, and no non-key attribute depends on only *part* of a composite candidate key.
- **3NF**: 2NF, and no non-key attribute depends on another non-key attribute (no transitive dependency $K \to A \to B$ with $A$ not a key).
- **BCNF**: every determinant is a candidate key. 3NF and BCNF differ only in rare cases with overlapping candidate keys.

The tool for checking is the list of **functional dependencies** (FDs) $X \to Y$: whenever two rows agree on $X$ they agree on $Y$.

## First normal form

Every table has a primary key (tested). Every attribute is atomic. Wherever the domain naturally has a list, the schema uses a child table:

| A route has many… | modelled as |
|---|---|
| ordered stops per direction | `route_stop` |
| permitted bus types | `route_bus_type_compat` |
| scheduled departures | `timetable` |

| Other repeating groups | modelled as |
|---|---|
| a recommendation's bus assignments | `recommendation_line` |
| a trip's tickets by category and slab | `trip_ticket_summary` |
| a maintenance episode's days | `bus_availability` (written by trigger) |

Data whose structure genuinely varies — a complaint's category-specific details, an optimisation run's explanation — is **not** squeezed into relational columns such as `detail1`, `detail2`, or a JSON string. It goes to MongoDB (D5). This is the honest answer to "how do you keep 1NF with variable data?": put it in a store designed for documents.

## Second normal form

2NF only concerns tables with composite keys. For each, ask: does any non-key attribute depend on just part of the key?

| Table | Key | Why each non-key attribute needs the whole key |
|---|---|---|
| `route_stop` | (route_id, direction, stop_sequence) | The stop at a position, and its distance and time offset, describe one position of one direction of one route. A stop's name and coordinates depend on `stop_id` alone, so they live in `stop`. |
| `daily_allocation` | (cal_date, bus_id) | `route_id` and `source` describe the bus *on that day*. Bus attributes are in `bus`. |
| `bus_availability` | (cal_date, bus_id) | status is per bus per day. |
| `trip_ticket_summary` | (trip_id, fare_category, fare_slab_id) | count and revenue are per aggregate cell; the fare range belongs to the slab. |
| `recommendation_line` | (recommendation_id, bus_id) | the route for that bus in that recommendation; `target_date` depends on the recommendation alone, so it stays in the header table. |
| `demand_prediction` | (route_id, cal_date, model_version_id) | a prediction depends on all three. |
| `route_band_profile` | (route_id, band_id, direction) | $h$ and $\alpha$ are per route × band × direction. |

> [!WARN] A tempting 2NF violation
> It would be convenient to put `target_date` in `recommendation_line`, so that a line could be validated without a join. But `target_date` depends only on `recommendation_id`, part of the key: a 2NF violation. If an administrator could change a recommendation's date, every line would need updating. The trigger that validates lines looks the date up instead (`sp_check_recommendation_line`).

## Third normal form

The central FDs, and where each is stored exactly once:

| Functional dependency | Stored in | Not repeated in |
|---|---|---|
| bus_type_id → seating, rated, crush, fuel, AC | `bus_type` | `bus`, `trip` |
| bus_id → bus_type_id, depot, registration | `bus` | `trip`, `daily_allocation` |
| route_id → route_no, service type, terminals, distance, round trip | `route` | `trip`, `daily_allocation`, `route_stop` |
| service_type → max headway, service hours, reserve fraction | `service_policy` | `route` |
| stop_id → name, coordinates | `stop` | `route_stop` |
| cal_date → day_of_week, is_weekend | `calendar_date` (generated) | — |
| fare_slab_id → interval range, fare | `fare_slab` | `route`, `route_stop`, `trip_ticket_summary` |
| (route_id, direction, stop_id) → stop_sequence | `route_stop` | — |

### Case study: standing passengers

The number of standees on a trip is $\max(0, \texttt{max\_onboard} - \texttt{seating\_capacity})$. `max_onboard` is a fact about the trip, but `seating_capacity` is reached only through trip → bus → bus_type. Storing standees in `trip` would mean:

$$ \text{trip\_id} \to \text{bus\_id} \to \text{bus\_type\_id} \to \text{seating\_capacity} \quad\Rightarrow\quad \text{standees depends transitively on the key.} $$

The concrete anomaly: if the project changed the synthetic seating capacity from 40 to 42 (it is configurable, D12), every stored standee value would silently become wrong. So standees are **derived** in the view `v_trip_load` and never stored. A test even checks that no base-table column name contains "standing".

### Case study: journey fares

Should the fare between every pair of stops be stored? On a route with 40 stops there are 780 ordered pairs per direction; across 20 routes, tens of thousands of fares, all copies of six slab values. Changing a slab's fare would require updating thousands of rows: an update anomaly. Instead:

- `(route, direction, stop) → stop_sequence` is stored once, in `route_stop`;
- `intervals = seq(alight) − seq(board)` is computed by `fn_stop_intervals`;
- `intervals → fare` is looked up in `fare_slab`.

The fare is therefore a *function* of stored facts, computed on demand. The only fare stored is `trip_ticket_summary.revenue_inr`, the amount actually charged at the time — a historical fact, not a copy of the current fare.

### Is the schema in BCNF?

Almost. BCNF fails only when a non-key attribute determines part of a key, which happens with overlapping candidate keys. `route_stop` has two overlapping candidate keys, `(route_id, direction, stop_sequence)` and `(route_id, direction, stop_id)`. Both FDs `(route, direction, sequence) → stop` and `(route, direction, stop) → sequence` have a candidate key as determinant, so `route_stop` is in BCNF too. The summary tables are the only intentional exceptions.

## Deliberate denormalisation

| Table | Derived from | Why it is stored | Kept consistent by |
|---|---|---|---|
| `daily_route_demand` | `trip` ⋈ `bus` ⋈ `bus_type` | ML training and dashboards would otherwise aggregate hundreds of thousands of trips per request | `sp_refresh_daily_demand` (transactional, idempotent) |
| `route_band_profile` | `trip` ⋈ `time_band` | $h$ and $\alpha$ are optimizer inputs over a window | `sp_refresh_route_profiles` |
| `recommendation_route_summary` | optimizer output | an immutable snapshot of what the administrator saw when deciding | written once per recommendation |

Denormalisation is acceptable when three conditions hold, and all three hold here:

1. **There is a measured reason** (performance, or a snapshot that must not change).
2. **There is exactly one writer**, which recomputes rather than incrementally edits — so the copy cannot drift through a missed update.
3. **The derivation is documented** (table comments, `docs/NORMALIZATION.md`) and the copy can be rebuilt from the base data at any time.

> [!NOTE] Idempotent refresh
> `sp_refresh_daily_demand(from, to)` deletes the range and re-inserts it from `v_trip_load` inside one transaction. Running it twice gives the same result as running it once — it is **idempotent**. This makes it safe to re-run after any correction, and means readers never see a half-refreshed range (they see either the old rows or the new ones).

## Integrity beyond normal forms

Normal forms remove redundancy; they do not say a bus may not be allocated while in the workshop. The schema uses a layered toolbox, choosing the *simplest* mechanism that can express each rule:

| Rule | Mechanism | Why this mechanism |
|---|---|---|
| One route per bus per day | PRIMARY KEY (cal_date, bus_id) | A key is the simplest possible guarantee |
| At most one TTMC stop | UNIQUE on generated `ttmc_marker` | Partial uniqueness without triggers |
| At most one APPROVED recommendation per date | UNIQUE on generated `approved_marker` | Same, and safe under concurrency |
| A stop appears once per pattern | UNIQUE (route_id, direction, stop_id) | Second candidate key |
| seating < rated < crush; end ≥ start; driver has licence | CHECK | Rules within one row |
| A trip matches the official allocation | Composite FK to a superkey | Cross-table equality without triggers |
| Operated days cannot be re-allocated | The same FK (ON DELETE RESTRICT) | History protected by referential integrity |
| Allocations use active, commissioned, available, compatible buses | Triggers via `fn_allocation_error` | Needs to look at other tables and dates |
| Recommendation lines frozen once reviewed | Triggers on `recommendation_line` | Depends on another table's status |
| Time bands and fare slabs do not overlap | Triggers | A rule across rows of the same table |
| Driver/conductor roles on trips | Triggers | A property of the referenced row |
| Audit trail append-only | Triggers that always SIGNAL | Forbid operations, not values |

> [!KEY] The mechanism ladder
> Prefer, in order: data type → NOT NULL → key/UNIQUE → foreign key → CHECK → generated column + UNIQUE → trigger → procedure → application code. Each step up is more powerful but harder to reason about and easier to bypass. The schema climbs only as high as each rule requires.

> [!Q] Check your understanding
> 1. Suppose `trip` had a column `route_no`. Which normal form would that violate, and through which dependency?
> 2. Why is it acceptable for `daily_route_demand` to duplicate information from `trip`, but not for `trip` to store `standing_passengers`?
> 3. Give an example of a rule in this schema that a CHECK constraint cannot express, and explain why.
