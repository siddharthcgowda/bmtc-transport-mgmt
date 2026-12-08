# Complete MySQL database schema {#schema}

The schema in `db/mysql/init/01_schema.sql` defines **27 InnoDB tables with 205 columns**. Every profile below was generated from `information_schema` on the running MySQL 8.4.13 server, so names, types, NULL rules, defaults, keys and indexes are the implemented ones. Row counts are those after the documented pipeline (Section 10). Each example record is the first real row of the table, except `app_user`, which is empty until an administrator is created.

**How to read a profile.** Columns are listed in table order, split into two halves side by side; column *N* says whether NULL is allowed (Y/N); the marker after a name is PK (primary key), FK (foreign key) or UQ (part of a UNIQUE constraint). The line under each table lists the composite PK, FKs (parent column named only when it differs), UNIQUE, CHECK (as declared) and secondary indexes; indexes that InnoDB creates for FKs carry the FK name and are not repeated. *Default*: `—` = NOT NULL without default; `generated` = stored generated column. Types are shown as MySQL reports them (BOOLEAN is `TINYINT(1)`). There is **no passenger table and no complaint table** in MySQL: passengers exist only as aggregated counts (`trip`, `trip_ticket_summary`), and complaints are MongoDB documents (Section 5).

## Policy and calendar

### `service_policy` — 3 rows, 9 columns

Operating policy per service type: maximum headway (used by the minimum-service rule N3), service hours and default reserve fraction. *Each record:* One service type (ORDINARY, VAJRA, VAYU_VAJRA).

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `service_type` **PK** | VARCHAR(20) | N | — | `service_end` | TIME | N | — |
| `display_name` **UQ** | VARCHAR(50) | N | — | `default_reserve_fraction` | DECIMAL(4,3) | N | 0.000 |
| `is_ac` | BOOLEAN | N | — | `provenance` | ENUM(verified, approximate, synthetic) | N | synthetic |
| `max_headway_min` | SMALLINT | N | — | `notes` | VARCHAR(255) | Y | NULL |
| `service_start` | TIME | N | — |  |  |  |  |

@small **UNIQUE** `uq_service_policy_name` (display_name) · **CHECK** `ck_sp_headway` max_headway_min BETWEEN 1 AND 240; `ck_sp_hours` service_end > service_start; `ck_sp_reserve` default_reserve_fraction BETWEEN 0 AND 0.5

@small *Example (actual row):* `service_type=ORDINARY; display_name=Ordinary; is_ac=0; max_headway_min=30; service_start=5:00:00; service_end=23:00:00; default_reserve_fraction=0.000; provenance=synthetic; notes=Synthetic operating …`

### `time_band` — 5 rows, 4 columns

The five bands of the day used only to describe demand and evaluate crowding (D1). Overlap is prevented by triggers. *Each record:* One time band (EARLY … LATE).

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `band_id` **PK** | TINYINT unsigned | N | — | `start_time` | TIME | N | — |
| `band_code` **UQ** | VARCHAR(20) | N | — | `end_time` | TIME | N | — |

@small **UNIQUE** `uq_time_band_code` (band_code) · **CHECK** `ck_tb_order` end_time > start_time

@small *Example (actual row):* `band_id=1; band_code=EARLY; start_time=0:00:00; end_time=7:00:00`

### `calendar_date` — 184 rows, 3 columns

Date dimension. Every dated fact references it; weekday and weekend are generated columns. No holidays (D11). *Each record:* One calendar day.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `cal_date` **PK** | DATE | N | — | `is_weekend` | BOOLEAN | Y | generated |
| `day_of_week` | TINYINT | Y | generated |  |  |  |  |

@small **Generated** `day_of_week` = `dayofweek(cal_date)`; `is_weekend` = `(dayofweek(cal_date) in (1,7))`

@small *Example (actual row):* `cal_date=2026-06-01; day_of_week=2; is_weekend=0`

## Routes, stops and fares (reference network)

### `stop` — 767 rows, 11 columns

Bus stops of the 20 reference routes (real GTFS data, provenance `verified`). Exactly one stop is the TTMC. *Each record:* One physical stop or merged station.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `stop_id` **PK** | INT unsigned | N | auto-inc. | `is_ttmc` | BOOLEAN | N | FALSE |
| `gtfs_stop_id` **UQ** | VARCHAR(40) | Y | NULL | `ttmc_marker` **UQ** | TINYINT | Y | generated |
| `stop_code` | VARCHAR(20) | Y | NULL | `provenance` | ENUM(verified, approximate, synthetic) | N | — |
| `stop_name` | VARCHAR(100) | N | — | `source_url` | VARCHAR(255) | Y | NULL |
| `latitude` | DECIMAL(9,6) | N | — | `accessed_on` | DATE | Y | NULL |
| `longitude` | DECIMAL(9,6) | N | — |  |  |  |  |

@small **Generated** `ttmc_marker` = `if(is_ttmc,1,NULL)` · **UNIQUE** `uq_stop_gtfs` (gtfs_stop_id); `uq_stop_single_ttmc` (ttmc_marker) · **CHECK** `ck_stop_lat` latitude BETWEEN -90 AND 90; `ck_stop_lon` longitude BETWEEN -180 AND 180; `ck_stop_source` provenance <> 'verified' OR source_url IS NOT NULL · **Index** `ix_stop_name` (stop_name)

@small *Example (actual row):* `stop_id=1; gtfs_stop_id=01x746ou; stop_code=29967; stop_name=Depot-31 Gate; latitude=12.993110; longitude=77.521300; is_ttmc=0; ttmc_marker=NULL; provenance=verified; source_url=https://github.com/V…; accessed_on=2026-11-29`

### `route` — 20 rows, 13 columns

The 20 reference routes that start or end at Banashankari TTMC, with service type, terminals, distance and scheduled round-trip time. *Each record:* One BMTC route number.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK** | SMALLINT unsigned | N | auto-inc. | `round_trip_min` | DECIMAL(5,1) | N | — |
| `route_no` **UQ** | VARCHAR(20) | N | — | `layover_min` | DECIMAL(4,1) | N | 0.0 |
| `gtfs_route_id` | VARCHAR(40) | Y | NULL | `layover_provenance` | ENUM(verified, approximate, synthetic) | N | synthetic |
| `service_type` **FK** | VARCHAR(20) | N | — | `provenance` | ENUM(verified, approximate, synthetic) | N | — |
| `origin_stop_id` **FK** | INT unsigned | N | — | `source_url` | VARCHAR(255) | Y | NULL |
| `destination_stop_id` **FK** | INT unsigned | N | — | `accessed_on` | DATE | Y | NULL |
| `distance_km` | DECIMAL(5,2) | N | — |  |  |  |  |

@small **FK** `fk_route_dest` (destination_stop_id) → stop(stop_id); `fk_route_origin` (origin_stop_id) → stop(stop_id); `fk_route_service` (service_type) → service_policy · **UNIQUE** `uq_route_no` (route_no) · **CHECK** `ck_route_distance` distance_km > 0; `ck_route_ends` origin_stop_id <> destination_stop_id; `ck_route_layover` layover_min >= 0; `ck_route_rtt` round_trip_min > 0; `ck_route_source` provenance <> 'verified' OR source_url IS NOT NULL

@small *Example (actual row):* `route_id=1; route_no=375-D; gtfs_route_id=BMTC:f24361ed9448; service_type=ORDINARY; origin_stop_id=694; destination_stop_id=725; distance_km=12.42; round_trip_min=67.3; layover_min=10.0; layover_provenance=synthetic; provenance=verified; source_url=https://github.com/V…; accessed_on=2026-11-29`

### `route_stop` — 1,508 rows, 6 columns

Ordered stop pattern of each route and direction; drives the stop-count fare model and the passenger search (self-join). *Each record:* One position of one stop in one direction of one route.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK, FK, UQ** | SMALLINT unsigned | N | — | `stop_id` **FK, UQ** | INT unsigned | N | — |
| `direction` **PK, UQ** | ENUM(FROM_TTMC, TO_TTMC) | N | — | `distance_from_origin_km` | DECIMAL(6,3) | N | — |
| `stop_sequence` **PK** | SMALLINT unsigned | N | — | `scheduled_offset_min` | DECIMAL(5,1) | Y | NULL |

@small **PK** (route_id, direction, stop_sequence) · **FK** `fk_rs_route` (route_id) → route ON DELETE CASCADE; `fk_rs_stop` (stop_id) → stop · **UNIQUE** `uq_rs_stop_once` (route_id, direction, stop_id) · **CHECK** `ck_rs_dist` distance_from_origin_km >= 0; `ck_rs_seq` stop_sequence >= 1 · **Index** `ix_route_stop_stop` (stop_id)

@small *Example (actual row):* `route_id=1; direction=FROM_TTMC; stop_sequence=1; stop_id=694; distance_from_origin_km=0.000; scheduled_offset_min=0.0`

### `timetable` — 9,177 rows, 6 columns

Scheduled departures from the GTFS feed, by direction and day type (passenger timetable pages). Not replayed by the simulator (D16). *Each record:* One scheduled departure.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `timetable_id` **PK** | INT unsigned | N | auto-inc. | `day_type` | ENUM(WEEKDAY, SATURDAY, SUNDAY) | N | — |
| `route_id` **FK** | SMALLINT unsigned | N | — | `departure_time` | TIME | N | — |
| `direction` | ENUM(FROM_TTMC, TO_TTMC) | N | — | `provenance` | ENUM(verified, approximate, synthetic) | N | — |

@small **FK** `fk_tt_route` (route_id) → route ON DELETE CASCADE · **Index** `ix_tt_lookup` (route_id, direction, day_type, departure_time)

@small *Example (actual row):* `timetable_id=1; route_id=9; direction=FROM_TTMC; day_type=SATURDAY; departure_time=6:00:00; provenance=verified`

### `fare_slab` — 6 rows, 5 columns

Network-wide synthetic stop-count fare slabs (D14), not BMTC fare rules. Overlap is prevented by triggers. *Each record:* One fare band: a range of stop intervals and its fare.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `fare_slab_id` **PK** | TINYINT unsigned | N | — | `fare_inr` | DECIMAL(7,2) | N | — |
| `min_intervals` **UQ** | SMALLINT unsigned | N | — | `provenance` | ENUM(verified, approximate, synthetic) | N | synthetic |
| `max_intervals` | SMALLINT unsigned | Y | NULL |  |  |  |  |

@small **UNIQUE** `uq_fare_slab_min` (min_intervals) · **CHECK** `ck_fs_fare` fare_inr >= 0; `ck_fs_min` min_intervals >= 1; `ck_fs_range` max_intervals IS NULL OR max_intervals >= min_intervals

@small *Example (actual row):* `fare_slab_id=1; min_intervals=1; max_intervals=3; fare_inr=10.00; provenance=synthetic`

## Fleet and staff

### `depot` — 1 rows, 3 columns

Fleet base; one notional depot in the current scope. *Each record:* One depot.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `depot_id` **PK** | SMALLINT unsigned | N | auto-inc. | `stop_id` **FK** | INT unsigned | Y | NULL |
| `name` **UQ** | VARCHAR(80) | N | — |  |  |  |  |

@small **FK** `fk_depot_stop` (stop_id) → stop · **UNIQUE** `uq_depot_name` (name)

@small *Example (actual row):* `depot_id=1; name=Banashankari TTMC no…; stop_id=694`

### `bus_type` — 1 rows, 10 columns

Bus model with its three capacities. The project fleet uses one synthetic type: seating 40 < rated 60 < crush 80 (D12). *Each record:* One bus model.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `bus_type_id` **PK** | SMALLINT unsigned | N | auto-inc. | `seating_capacity` | SMALLINT unsigned | N | — |
| `model_name` **UQ** | VARCHAR(80) | N | — | `rated_capacity` | SMALLINT unsigned | N | — |
| `length_m` | DECIMAL(4,1) | Y | NULL | `crush_capacity` | SMALLINT unsigned | N | — |
| `fuel` | ENUM(DIESEL, ELECTRIC, CNG) | N | — | `provenance` | ENUM(verified, approximate, synthetic) | N | — |
| `is_ac` | BOOLEAN | N | — | `source_url` | VARCHAR(255) | Y | NULL |

@small **UNIQUE** `uq_bus_type_model` (model_name) · **CHECK** `ck_bt_crush` crush_capacity > rated_capacity; `ck_bt_rated` rated_capacity > seating_capacity; `ck_bt_seats` seating_capacity > 0; `ck_bt_source` provenance <> 'verified' OR source_url IS NOT NULL

@small *Example (actual row):* `bus_type_id=1; model_name=Common city bus (syn…; length_m=12.0; fuel=DIESEL; is_ac=0; seating_capacity=40; rated_capacity=60; crush_capacity=80; provenance=synthetic; source_url=NULL`

### `bus` — 237 rows, 6 columns

The synthetic fleet (237 buses). Long-term lifecycle only; day-level availability is in `bus_availability`. *Each record:* One bus.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `bus_id` **PK** | INT unsigned | N | auto-inc. | `depot_id` **FK** | SMALLINT unsigned | N | — |
| `registration_no` **UQ** | VARCHAR(20) | N | — | `commissioned_on` | DATE | N | — |
| `bus_type_id` **FK** | SMALLINT unsigned | N | — | `lifecycle` | ENUM(ACTIVE, RETIRED) | N | ACTIVE |

@small **FK** `fk_bus_depot` (depot_id) → depot; `fk_bus_type` (bus_type_id) → bus_type · **UNIQUE** `uq_bus_registration` (registration_no)

@small *Example (actual row):* `bus_id=1; registration_no=SYN-BUS-0001; bus_type_id=1; depot_id=1; commissioned_on=2016-01-03; lifecycle=ACTIVE`

### `route_bus_type_compat` — 20 rows, 2 columns

Junction table: which bus types may operate which routes (M:N). Checked by `fn_allocation_error`. *Each record:* One permitted (route, bus type) pair.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK, FK** | SMALLINT unsigned | N | — | `bus_type_id` **PK, FK** | SMALLINT unsigned | N | — |

@small **PK** (route_id, bus_type_id) · **FK** `fk_rbtc_route` (route_id) → route ON DELETE CASCADE; `fk_rbtc_type` (bus_type_id) → bus_type · **Index** `ix_rbtc_type` (bus_type_id)

@small *Example (actual row):* `route_id=1; bus_type_id=1`

### `staff` — 1,186 rows, 9 columns

Synthetic drivers and conductors. A CHECK requires a licence for drivers; triggers require correct roles on trips. *Each record:* One employee.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `staff_id` **PK** | INT unsigned | N | auto-inc. | `licence_no` **UQ** | VARCHAR(30) | Y | NULL |
| `employee_code` **UQ** | VARCHAR(20) | N | — | `licence_valid_until` | DATE | Y | NULL |
| `full_name` | VARCHAR(80) | N | — | `hired_on` | DATE | N | — |
| `role` | ENUM(DRIVER, CONDUCTOR) | N | — | `is_active` | BOOLEAN | N | TRUE |
| `depot_id` **FK** | SMALLINT unsigned | N | — |  |  |  |  |

@small **FK** `fk_staff_depot` (depot_id) → depot · **UNIQUE** `uq_staff_code` (employee_code); `uq_staff_licence` (licence_no) · **CHECK** `ck_staff_driver_licence` role <> 'DRIVER' OR (licence_no IS NOT NULL AND licence_valid_until IS NOT NULL)

@small *Example (actual row):* `staff_id=1; employee_code=SYN-D-0001; full_name=Synthetic Driver 0001; role=DRIVER; depot_id=1; licence_no=SYN-LIC-00001; licence_valid_until=2033-11-23; hired_on=2011-02-03; is_active=1`

## Maintenance and availability

### `maintenance_record` — 1,759 rows, 7 columns

Scheduled services and breakdowns. The AFTER INSERT trigger marks the bus unavailable in `bus_availability` for every day of the period. *Each record:* One maintenance or breakdown event.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `maintenance_id` **PK** | INT unsigned | N | auto-inc. | `end_date` **FK** | DATE | N | — |
| `bus_id` **FK** | INT unsigned | N | — | `cost_inr` | DECIMAL(10,2) | Y | NULL |
| `maint_type` | ENUM(SCHEDULED, BREAKDOWN) | N | — | `notes` | VARCHAR(255) | Y | NULL |
| `start_date` **FK** | DATE | N | — |  |  |  |  |

@small **FK** `fk_maint_bus` (bus_id) → bus; `fk_maint_end` (end_date) → calendar_date(cal_date); `fk_maint_start` (start_date) → calendar_date(cal_date) · **CHECK** `ck_maint_cost` cost_inr IS NULL OR cost_inr >= 0; `ck_maint_dates` end_date >= start_date · **Index** `ix_maint_bus` (bus_id, start_date)

@small *Example (actual row):* `maintenance_id=1; bus_id=30; maint_type=SCHEDULED; start_date=2026-06-01; end_date=2026-06-01; cost_inr=8546.16; notes=Synthetic periodic s…`

### `bus_availability` — 1,990 rows, 4 columns

Day-level availability stored by exception: no row means available. Filled by the maintenance trigger. *Each record:* One bus that is not available on one day.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `cal_date` **PK, FK** | DATE | N | — | `status` | ENUM(AVAILABLE, MAINTENANCE, BREAKDOWN, OFF_ROAD) | N | — |
| `bus_id` **PK, FK** | INT unsigned | N | — | `reason` | VARCHAR(120) | Y | NULL |

@small **PK** (cal_date, bus_id) · **FK** `fk_ba_bus` (bus_id) → bus; `fk_ba_date` (cal_date) → calendar_date · **Index** `ix_ba_bus` (bus_id, cal_date)

@small *Example (actual row):* `cal_date=2026-06-01; bus_id=30; status=MAINTENANCE; reason=maintenance #1`

## Official daily allocation and audit

### `daily_allocation` — 39,345 rows, 7 columns

The **official** allocation: which route each bus serves on each day. Written only by admins (manual) or by `sp_approve_recommendation`; validated by triggers. *Each record:* One bus assigned to one route for one whole day.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `cal_date` **PK, FK, UQ** | DATE | N | — | `recommendation_id` **FK** | INT unsigned | Y | NULL |
| `bus_id` **PK, FK, UQ** | INT unsigned | N | — | `assigned_by` **FK** | INT unsigned | Y | NULL |
| `route_id` **FK, UQ** | SMALLINT unsigned | N | — | `assigned_at` | DATETIME | N | now() |
| `source` | ENUM(MANUAL, RECOMMENDATION) | N | — |  |  |  |  |

@small **PK** (cal_date, bus_id) · **FK** `fk_da_bus` (bus_id) → bus; `fk_da_date` (cal_date) → calendar_date; `fk_da_rec` (recommendation_id) → allocation_recommendation; `fk_da_route` (route_id) → route; `fk_da_user` (assigned_by) → app_user(user_id) · **UNIQUE** `uq_da_trip_target` (cal_date, bus_id, route_id) · **CHECK** `ck_da_source` (source = 'RECOMMENDATION' AND recommendation_id IS NOT NULL) OR (source = 'MANUAL' AND recommendation_id IS NULL) · **Index** `ix_da_route` (cal_date, route_id)

@small *Example (actual row):* `cal_date=2026-06-01; bus_id=1; route_id=1; source=MANUAL; recommendation_id=NULL; assigned_by=NULL; assigned_at=2026-12-09 00:05:59`

### `allocation_history` — 39,345 rows, 9 columns

Append-only audit trail of every allocation change, written by AFTER triggers. No foreign keys so history survives deletions. *Each record:* One INSERT, UPDATE or DELETE of an allocation row.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `history_id` **PK** | BIGINT unsigned | N | auto-inc. | `new_route_id` | SMALLINT unsigned | Y | NULL |
| `cal_date` | DATE | N | — | `source` | ENUM(MANUAL, RECOMMENDATION) | Y | NULL |
| `bus_id` | INT unsigned | N | — | `changed_by` | INT unsigned | Y | NULL |
| `action` | ENUM(INSERT, UPDATE, DELETE) | N | — | `changed_at` | DATETIME(3) | N | now() |
| `old_route_id` | SMALLINT unsigned | Y | NULL |  |  |  |  |

@small **Index** `ix_ah_date_bus` (cal_date, bus_id)

@small *Example (actual row):* `history_id=1; cal_date=2026-06-01; bus_id=1; action=INSERT; old_route_id=NULL; new_route_id=1; source=MANUAL; changed_by=NULL; changed_at=2026-12-09 00:05:59.…`

## Trips and aggregated tickets

### `trip` — 616,914 rows, 12 columns

Operated one-way trips with crew, times and load. Standing passengers are derived in `v_trip_load`, never stored. *Each record:* One one-way journey of one bus.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `trip_id` **PK** | BIGINT unsigned | N | auto-inc. | `conductor_id` **FK** | INT unsigned | Y | NULL |
| `cal_date` **FK** | DATE | N | — | `scheduled_departure` | TIME | N | — |
| `bus_id` **FK** | INT unsigned | N | — | `actual_departure` | DATETIME | Y | NULL |
| `route_id` **FK** | SMALLINT unsigned | N | — | `actual_arrival` | DATETIME | Y | NULL |
| `direction` | ENUM(FROM_TTMC, TO_TTMC) | N | — | `total_boarded` | SMALLINT unsigned | N | — |
| `driver_id` **FK** | INT unsigned | N | — | `max_onboard` | SMALLINT unsigned | N | — |

@small **FK** `fk_trip_allocation` (cal_date, bus_id, route_id) → daily_allocation; `fk_trip_conductor` (conductor_id) → staff(staff_id); `fk_trip_driver` (driver_id) → staff(staff_id) · **CHECK** `ck_trip_crew` conductor_id IS NULL OR conductor_id <> driver_id; `ck_trip_load` max_onboard <= total_boarded; `ck_trip_times` actual_arrival IS NULL OR actual_departure IS NULL OR actual_arrival > actual_departure · **Index** `ix_trip_bus_date` (bus_id, cal_date); `ix_trip_date_route` (cal_date, route_id); `ix_trip_route_date` (route_id, cal_date, direction)

@small *Example (actual row):* `trip_id=1; cal_date=2026-06-01; bus_id=1; route_id=1; direction=FROM_TTMC; driver_id=219; conductor_id=921; scheduled_departure=5:00:00; actual_departure=2026-06-01 05:01:53; actual_arrival=2026-06-01 05:36:02; total_boarded=140; max_onboard=56`

### `trip_ticket_summary` — 7,652,194 rows, 5 columns

Aggregated tickets (D4, D14): counts and revenue per trip × fare category × fare slab. No individual ticket rows exist. *Each record:* All tickets of one category and slab on one trip.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `trip_id` **PK, FK** | BIGINT unsigned | N | — | `ticket_count` | SMALLINT unsigned | N | — |
| `fare_category` **PK** | ENUM(REGULAR, SHAKTI, PASS) | N | — | `revenue_inr` | DECIMAL(10,2) | N | — |
| `fare_slab_id` **PK, FK** | TINYINT unsigned | N | — |  |  |  |  |

@small **PK** (trip_id, fare_category, fare_slab_id) · **FK** `fk_tts_slab` (fare_slab_id) → fare_slab; `fk_tts_trip` (trip_id) → trip ON DELETE CASCADE · **CHECK** `ck_tts_count` ticket_count > 0; `ck_tts_revenue` revenue_inr >= 0 · **Index** `ix_tts_slab` (fare_slab_id)

@small *Example (actual row):* `trip_id=1; fare_category=REGULAR; fare_slab_id=1; ticket_count=29; revenue_inr=290.00`

## ML predictions

### `model_version` — 4 rows, 11 columns

Registry of trained/baseline forecasting models with test-month metrics; links to the MongoDB `ml_runs` document. *Each record:* One model (baseline or learned).

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `model_version_id` **PK** | INT unsigned | N | auto-inc. | `wape` | DECIMAL(7,5) | Y | NULL |
| `algorithm` | VARCHAR(60) | N | — | `r2` | DECIMAL(7,5) | Y | NULL |
| `train_start` | DATE | N | — | `artifact_path` | VARCHAR(255) | N | — |
| `train_end` | DATE | N | — | `mongo_run_id` | CHAR(36) | Y | NULL |
| `mae` | DECIMAL(12,3) | Y | NULL | `created_at` | DATETIME | N | now() |
| `rmse` | DECIMAL(12,3) | Y | NULL |  |  |  |  |

@small **CHECK** `ck_mv_window` train_end >= train_start

@small *Example (actual row):* `model_version_id=1; algorithm=Baseline A: same wee…; train_start=2026-07-01; train_end=2026-10-31; mae=1137.887; rmse=1748.636; wape=0.11533; r2=0.93107; artifact_path=builtin:baseline_las…; mongo_run_id=051b19d4-5277-4eb7-9…; created_at=2026-12-09 00:08:12`

### `demand_prediction` — 2,420 rows, 7 columns

Predicted daily passengers per route and date, with an empirical 10–90 % interval, for each model version. *Each record:* One model's forecast for one route on one date.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK, FK** | SMALLINT unsigned | N | — | `lower_bound` | DECIMAL(10,1) | Y | NULL |
| `cal_date` **PK, FK** | DATE | N | — | `upper_bound` | DECIMAL(10,1) | Y | NULL |
| `model_version_id` **PK, FK** | INT unsigned | N | — | `created_at` | DATETIME | N | now() |
| `predicted_demand` | DECIMAL(10,1) | N | — |  |  |  |  |

@small **PK** (route_id, cal_date, model_version_id) · **FK** `fk_dp_date` (cal_date) → calendar_date; `fk_dp_model` (model_version_id) → model_version; `fk_dp_route` (route_id) → route · **CHECK** `ck_dp_interval` lower_bound IS NULL OR upper_bound IS NULL OR (lower_bound <= predicted_demand AND predicted_demand <= upper_bound); `ck_dp_value` predicted_demand >= 0 · **Index** `ix_dp_date` (cal_date)

@small *Example (actual row):* `route_id=1; cal_date=2026-11-01; model_version_id=1; predicted_demand=20297.0; lower_bound=17325.2; upper_bound=23757.8; created_at=2026-12-09 00:08:12`

## Allocation recommendations

### `allocation_recommendation` — 1 rows, 17 columns

Header of an optimizer recommendation and its review state (PENDING → APPROVED / REJECTED / SUPERSEDED). *Each record:* One recommendation for one target date.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `recommendation_id` **PK** | INT unsigned | N | auto-inc. | `solver_status` | VARCHAR(30) | Y | NULL |
| `target_date` **FK** | DATE | N | — | `mongo_run_id` | CHAR(36) | Y | NULL |
| `model_version_id` **FK** | INT unsigned | Y | NULL | `created_by` **FK** | INT unsigned | Y | NULL |
| `status` | ENUM(PENDING, APPROVED, REJECTED, SUPERSEDED) | N | PENDING | `created_at` | DATETIME | N | now() |
| `reserve_fraction` | DECIMAL(4,3) | N | 0.000 | `reviewed_by` **FK** | INT unsigned | Y | NULL |
| `expected_standee_trips` | DECIMAL(12,1) | Y | NULL | `reviewed_at` | DATETIME | Y | NULL |
| `min_service_shortfall` | SMALLINT unsigned | Y | NULL | `review_note` | VARCHAR(255) | Y | NULL |
| `buses_used` | SMALLINT unsigned | Y | NULL | `approved_marker` **UQ** | DATE | Y | generated |
| `changes_vs_current` | SMALLINT unsigned | Y | NULL |  |  |  |  |

@small **Generated** `approved_marker` = `if((status = APPROVED),target_date,NULL)` · **FK** `fk_ar_creator` (created_by) → app_user(user_id); `fk_ar_date` (target_date) → calendar_date(cal_date); `fk_ar_model` (model_version_id) → model_version; `fk_ar_reviewer` (reviewed_by) → app_user(user_id) · **UNIQUE** `uq_ar_one_approved_per_date` (approved_marker) · **CHECK** `ck_ar_reserve` reserve_fraction BETWEEN 0 AND 0.5; `ck_ar_review` status IN ('PENDING','SUPERSEDED') OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL) · **Index** `ix_ar_date_status` (target_date, status)

@small *Example (actual row):* `recommendation_id=1; target_date=2026-12-01; model_version_id=3; status=PENDING; reserve_fraction=0.000; expected_standee_trips=1518.1; min_service_shortfall=0; buses_used=237; changes_vs_current=27; solver_status=Optimal/Optimal; mongo_run_id=15b2c4fc-2a78-4490-8…; created_by=NULL; created_at=2026-12-09 00:08:17; reviewed_by=NULL; reviewed_at=NULL; review_note=NULL; approved_marker=NULL`

### `recommendation_line` — 237 rows, 4 columns

Suggested route for each bus in a recommendation. Editable only while PENDING; re-validated by triggers. *Each record:* One bus → route suggestion.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `recommendation_id` **PK, FK** | INT unsigned | N | — | `route_id` **FK** | SMALLINT unsigned | N | — |
| `bus_id` **PK, FK** | INT unsigned | N | — | `is_admin_edit` | BOOLEAN | N | FALSE |

@small **PK** (recommendation_id, bus_id) · **FK** `fk_rl_bus` (bus_id) → bus; `fk_rl_rec` (recommendation_id) → allocation_recommendation ON DELETE CASCADE; `fk_rl_route` (route_id) → route · **Index** `ix_rl_route` (recommendation_id, route_id)

@small *Example (actual row):* `recommendation_id=1; bus_id=1; route_id=1; is_admin_edit=0`

### `recommendation_route_summary` — 20 rows, 9 columns

Per-route comparison of current vs recommended buses and expected standee-trips, as shown to the admin (snapshot). *Each record:* One route's figures in one recommendation.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `recommendation_id` **PK, FK** | INT unsigned | N | — | `recommended_buses` | SMALLINT unsigned | N | — |
| `route_id` **PK, FK** | SMALLINT unsigned | N | — | `current_standee_trips` | DECIMAL(12,1) | Y | NULL |
| `predicted_demand` | DECIMAL(10,1) | N | — | `recommended_standee_trips` | DECIMAL(12,1) | N | — |
| `min_service_buses` | SMALLINT unsigned | N | — | `min_service_shortfall` | SMALLINT unsigned | N | 0 |
| `current_buses` | SMALLINT unsigned | N | — |  |  |  |  |

@small **PK** (recommendation_id, route_id) · **FK** `fk_rrs_rec` (recommendation_id) → allocation_recommendation ON DELETE CASCADE; `fk_rrs_route` (route_id) → route

@small *Example (actual row):* `recommendation_id=1; route_id=1; predicted_demand=25227.8; min_service_buses=3; current_buses=17; recommended_buses=20; current_standee_trips=281.7; recommended_standee_trips=90.1; min_service_shortfall=0`

## Derived summaries

### `daily_route_demand` — 3,660 rows, 9 columns

Documented summary of `trip` per route and day; the ML target (`total_boarded`). Rebuilt by `sp_refresh_daily_demand`. *Each record:* One route on one day.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK, FK** | SMALLINT unsigned | N | — | `peak_max_onboard` | SMALLINT unsigned | N | — |
| `cal_date` **PK, FK** | DATE | N | — | `standee_trips` | INT unsigned | N | — |
| `total_boarded` | INT unsigned | N | — | `overcrowded_trips` | SMALLINT unsigned | N | — |
| `trips_operated` | SMALLINT unsigned | N | — | `refreshed_at` | DATETIME | N | now() |
| `buses_allocated` | SMALLINT unsigned | N | — |  |  |  |  |

@small **PK** (route_id, cal_date) · **FK** `fk_drd_date` (cal_date) → calendar_date; `fk_drd_route` (route_id) → route · **Index** `ix_drd_date` (cal_date)

@small *Example (actual row):* `route_id=1; cal_date=2026-06-01; total_boarded=24933; trips_operated=460; buses_allocated=17; peak_max_onboard=66; standee_trips=352; overcrowded_trips=45; refreshed_at=2026-12-09 00:07:03`

### `route_band_profile` — 200 rows, 9 columns

Optimizer input: each band's demand share h and peak-load ratio α per route and direction over a window. Rebuilt by `sp_refresh_route_profiles`. *Each record:* One route × band × direction.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `route_id` **PK, FK** | SMALLINT unsigned | N | — | `sample_days` | SMALLINT unsigned | N | — |
| `band_id` **PK, FK** | TINYINT unsigned | N | — | `window_start` | DATE | N | — |
| `direction` **PK** | ENUM(FROM_TTMC, TO_TTMC) | N | — | `window_end` | DATE | N | — |
| `demand_share` | DECIMAL(7,6) | N | — | `refreshed_at` | DATETIME | N | now() |
| `critical_load_ratio` | DECIMAL(7,5) | N | — |  |  |  |  |

@small **PK** (route_id, band_id, direction) · **FK** `fk_rbp_band` (band_id) → time_band; `fk_rbp_route` (route_id) → route · **CHECK** `ck_rbp_alpha` critical_load_ratio BETWEEN 0 AND 1; `ck_rbp_share` demand_share BETWEEN 0 AND 1

@small *Example (actual row):* `route_id=1; band_id=1; direction=FROM_TTMC; demand_share=0.066309; critical_load_ratio=0.50190; sample_days=28; window_start=2026-11-03; window_end=2026-11-30; refreshed_at=2026-12-09 00:08:15`

## Administrator accounts

### `app_user` — 0 rows, 8 columns

Administrator accounts (passengers do not log in, D10). bcrypt hashes only, enforced by a CHECK. *Each record:* One administrator.

| {w:16.6,19.4,2.6,7.4,16.6,19.4,2.6,7.4} Column | Type | N | Default | Column | Type | N | Default |
|---|---|---|---|---|---|---|---|
| `user_id` **PK** | INT unsigned | N | auto-inc. | `role` | ENUM(ADMIN) | N | ADMIN |
| `username` **UQ** | VARCHAR(40) | N | — | `is_active` | BOOLEAN | N | TRUE |
| `password_hash` | VARCHAR(255) | N | — | `created_at` | DATETIME | N | now() |
| `full_name` | VARCHAR(80) | N | — | `last_login_at` | DATETIME | Y | NULL |

@small **UNIQUE** `uq_app_user_username` (username) · **CHECK** `ck_app_user_hash` password_hash LIKE '$2%'

@small *Example (illustrative; the table is empty until `python -m backend.manage create-admin` is run):* `user_id=1; username=admin1; password_hash=$2b$12$…; full_name=Demo Admin; role=ADMIN; is_active=1; created_at=2026-12-01 09:00:00; last_login_at=NULL`
