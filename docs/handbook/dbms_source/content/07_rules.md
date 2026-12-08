# Data generation rules and design decisions {#rules}

Every rule below is a **synthetic modelling assumption or a schema rule of this project**, not a BMTC operational policy, unless the table says otherwise. "Gen." means the rule is enforced by the generator; "DB" means the database refuses violating data, whoever writes it.

| {w:19,17,25,13,26} Rule (what) | Why | Where implemented | Affects | If violated |
|---|---|---|---|---|
| Seating 40 < rated 60 < crush 80, one bus type (D12) | No verifiable capacity data | `05_synthetic_defaults.sql`; `ck_bt_seats/rated/crush`; parsed by `common.py` | `bus_type`, simulation, optimizer | DB 3819; loader aborts if DB and generator differ |
| Standing = max(0, max_onboard − seating) | Derived, never stored (3NF) | View `v_trip_load` | summaries, ML, optimizer | Not storable (no column) |
| Board up to crush; others wait (D2) | Crowding without losing passengers; boardings = demand | `simulate.py` | `total_boarded`, `max_onboard` | Gen. `AssertionError`; validator: max_onboard ≤ 80 |
| max_onboard ≤ total_boarded; arrival after departure | Physical consistency | `ck_trip_load`, `ck_trip_times` | `trip` | DB 3819 |
| Demand = Base × DOW × e^AR(1) | Mismatch, weekly pattern, persistence | `demand.py`, `config.yaml` | ML target | Validator: weekend/weekday ratio ±6 % |
| Even headway C/n, 05:00–23:00 (D16, D27) | Consistent with allocation and optimizer | `simulate.bus_trips` | `trip` | Not DB-enforced (convention) |
| Trip matches its bus's allocation | One route per bus per day; frozen history | Composite FK `fk_trip_allocation` | `trip`, `daily_allocation` | DB 1452 on insert; 1451 on deleting an operated day |
| Valid crew roles; drivers licensed; driver ≠ conductor | Valid crew | `trg_trip_bi/bu` → `sp_check_trip_crew`; `ck_staff_driver_licence`, `ck_trip_crew` | `trip`, `staff` | DB 1644 "driver_id must reference an active DRIVER" |
| No double shift; weekly day off | Plausible roster | `fleet.roster_day`; validator | `trip` | Gen. `RuntimeError` if staff run out |
| Allocate only existing, ACTIVE, commissioned, available, compatible buses | No broken-down bus on a route | `fn_allocation_error` in allocation and recommendation-line triggers | `daily_allocation`, `recommendation_line` | DB 1644 with reason, e.g. "Bus 30 is unavailable…" |
| Maintenance ⇒ unavailable | One source of truth | `trg_maintenance_ai`; `ck_maint_dates`; date FKs | `bus_availability` | DB 3819 (end < start); 1452 (date outside calendar) |
| Minimum service m_r | No route left unserved | Planner; validator | `daily_allocation` | Optimizer: soft constraint, shortfall reported |
| Fare = slab of seq(alight) − seq(board) (D14) | Simple, normalised; **not** BMTC fares | `fare_slab`; 3 fare functions; overlap triggers | tickets, fare quote | DB 1644 "Destination must come after…"; overlap refused |
| Shakti/pass pay ₹0; Shakti only on Ordinary | Synthetic category mix | `config.yaml` `category_shares` | `trip_ticket_summary` | Validator revenue and AC checks (pass) |
| Tickets reconcile with boardings | Aggregates must add up | `v_trip_ticket_mismatch` | `trip`, tickets | Validator (0 trips) |
| Dates inside the calendar | One date dimension | FKs to `calendar_date`; generated weekday columns | all dated tables | DB 1452 |
| No duplicates | Natural identity | PKs; 15 UNIQUE; unique `tracking_code` | all | DB 1062 / Mongo E11000 |
| NULL only where meaningful | Optional facts only | 154/205 NOT NULL; `ck_ar_review`, `ck_da_source` | — | DB 1048 / 3819 |

> [!KEY] Aggregated ticket records instead of individual tickets (D4, refined by D14)
> **What is stored.** One row per trip × fare category × fare slab, holding `ticket_count` and `revenue_inr`. The result is **7,652,194 rows for 35,870,891 passengers**, about 4.7 passengers per row. One row per passenger would mean about 35.9 M rows (D4 estimated 10–15 M for an earlier, smaller model).
> **Why.** The analyses the project needs (revenue, category mix, slab distribution, reconciliation with boardings) only need counts per trip.
> **Consequences.** Individual journeys, stops and ticket times cannot be recovered. The composite key (trip_id, fare_category, fare_slab_id) prevents double counting; `revenue_inr` is the amount charged at the time, so later fare changes do not rewrite history; `v_trip_ticket_mismatch` checks reconciliation with `trip.total_boarded`. The end-to-end test clone omits this table because no API, ML or optimizer code reads it (D41).
