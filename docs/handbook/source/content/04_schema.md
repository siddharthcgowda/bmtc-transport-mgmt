@part Part II | The data layer | The relational schema; Normalisation and design trade-offs; Views, functions, procedures and triggers; Transactions and concurrency; MongoDB and indexing

# The relational schema {#schema}

The MySQL schema is the heart of the project. It is defined in five scripts in `db/mysql/init/`, which Docker runs in alphabetical order the first time the MySQL container starts on an empty volume:

| Script | Contents |
|---|---|
| `01_schema.sql` | 27 tables with primary keys, unique keys, foreign keys, CHECK constraints, generated columns and secondary indexes |
| `02_views.sql` | 7 views used as read models |
| `03_triggers.sql` | The shared rule function `fn_allocation_error`, 2 helper procedures and 17 triggers |
| `04_procedures.sql` | 9 stored procedures and 3 stored functions |
| `05_synthetic_defaults.sql` | The single bus type and the six fare slabs (the configurable synthetic assumptions) |

This chapter walks through the tables group by group. For each group it explains what the table represents, its keys, and the constraints that make bad data impossible.

## Conventions used in the schema

Before reading the DDL, learn its conventions; they are applied everywhere.

- **snake_case names**, singular table names (`bus`, not `buses`).
- **Surrogate integer keys** for entities (`bus_id INT UNSIGNED AUTO_INCREMENT`), sized to the data: `SMALLINT UNSIGNED` (max 65,535) for routes and bus types, `INT UNSIGNED` for buses and stops, `BIGINT UNSIGNED` for trips. Smaller keys make indexes smaller, and every foreign-key column copies the type of the key it references.
- **Natural keys are kept UNIQUE.** A bus has `bus_id` as its primary key but `registration_no` is also unique; a route has `route_id` but `route_no` is unique. The surrogate key is stable and compact for joins; the unique natural key prevents duplicates that a surrogate alone would allow.
- **Named constraints**: `pk_…`, `uq_…`, `fk_…`, `ck_…`, `ix_…`. When a constraint fails, MySQL reports its name, so errors are self-explanatory.
- **ENUM for closed domains** (`direction ENUM('FROM_TTMC','TO_TTMC')`, `status ENUM('PENDING','APPROVED','REJECTED','SUPERSEDED')`). An ENUM is stored as a 1–2 byte integer and rejects any value outside the list (in MySQL's default strict mode).
- **No derived values are stored**, with two documented exceptions (the summary tables `daily_route_demand` and `route_band_profile`). Standing passengers, for example, are computed in a view, never stored.
- **Every table uses InnoDB** (transactions, row locks, foreign keys) and `utf8mb4` (full Unicode).
- **Time zone `+05:30`** is fixed for the session so that `NOW()` and `CURRENT_TIMESTAMP` are Indian Standard Time.

@fig er_core.png | Core entities and relationships. Arrows go from the child (referencing) table to the parent (referenced) table. | 1.0

## Policy and calendar

### service_policy

One row per service type (`ORDINARY`, `VAJRA`, `VAYU_VAJRA`). It holds the operating policy that the rest of the system derives from: the maximum headway $H_{\max}$, the service hours, and a default reserve fraction $\rho$.

```sql
CREATE TABLE service_policy (
    service_type             VARCHAR(20)   NOT NULL,
    display_name             VARCHAR(50)   NOT NULL,
    is_ac                    BOOLEAN       NOT NULL,
    max_headway_min          SMALLINT      NOT NULL COMMENT 'H_max: policy maximum headway (N3)',
    service_start            TIME          NOT NULL,
    service_end              TIME          NOT NULL,
    default_reserve_fraction DECIMAL(4,3)  NOT NULL DEFAULT 0.000 COMMENT 'rho (N2), default 0',
    provenance               ENUM('verified','approximate','synthetic') NOT NULL DEFAULT 'synthetic',
    notes                    VARCHAR(255)  NULL,
    CONSTRAINT pk_service_policy PRIMARY KEY (service_type),
    CONSTRAINT uq_service_policy_name UNIQUE (display_name),
    CONSTRAINT ck_sp_headway CHECK (max_headway_min BETWEEN 1 AND 240),
    CONSTRAINT ck_sp_hours   CHECK (service_end > service_start),
    CONSTRAINT ck_sp_reserve CHECK (default_reserve_fraction BETWEEN 0 AND 0.5)
) ENGINE=InnoDB;
```

Note the natural primary key: `service_type` is a short code that never changes, so a surrogate would add nothing. The `CHECK` constraints catch nonsense such as a service that ends before it starts.

### time_band

Five rows (EARLY, AM_PEAK, MIDDAY, PM_PEAK, LATE), each a `[start_time, end_time)` interval. A `CHECK` guarantees `end_time > start_time`, but "bands must not overlap" involves *other rows*, which a `CHECK` cannot see. That rule is enforced by triggers (`trg_time_band_bi`/`_bu`, Chapter 6).

### calendar_date — a date dimension with generated columns

```sql
CREATE TABLE calendar_date (
    cal_date     DATE    NOT NULL,
    day_of_week  TINYINT GENERATED ALWAYS AS (DAYOFWEEK(cal_date)) STORED COMMENT '1=Sun .. 7=Sat',
    is_weekend   BOOLEAN GENERATED ALWAYS AS (DAYOFWEEK(cal_date) IN (1, 7)) STORED,
    CONSTRAINT pk_calendar_date PRIMARY KEY (cal_date)
) ENGINE=InnoDB;
```

A **date dimension** is a table with one row per day. It has two purposes. First, other tables reference it with foreign keys, so a date can only be used if it exists in the calendar — a mistyped or out-of-range date fails immediately. Second, it carries attributes of the date that queries need (`day_of_week`, `is_weekend`).

Here those attributes are **generated columns**: they cannot be inserted or updated, only computed from `cal_date`. You insert just the date (`INSERT INTO calendar_date (cal_date) VALUES ('2026-12-01')`) and the rest is always correct. A hand-maintained `is_weekend` column could disagree with the date; a generated one cannot.

> [!WARN] MySQL's DAYOFWEEK is 1-based and starts on Sunday
> `DAYOFWEEK('2026-06-01')` (a Monday) is 2; Sunday is 1 and Saturday 7. Python's `date.weekday()` is 0 for Monday and 6 for Sunday. The ML features use Python's convention; the database uses MySQL's. Mixing them up is an easy off-by-one bug — the code always converts at the boundary.

Public holidays are deliberately absent (decision D11).

## Reference data: stops, routes, patterns, timetables

### stop — and the "at most one TTMC" trick

```sql
CREATE TABLE stop (
    stop_id      INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    gtfs_stop_id VARCHAR(40)   NULL,
    stop_code    VARCHAR(20)   NULL,
    stop_name    VARCHAR(100)  NOT NULL,
    latitude     DECIMAL(9,6)  NOT NULL,
    longitude    DECIMAL(9,6)  NOT NULL,
    is_ttmc      BOOLEAN       NOT NULL DEFAULT FALSE,
    ttmc_marker  TINYINT       GENERATED ALWAYS AS (IF(is_ttmc, 1, NULL)) STORED,
    provenance   ENUM('verified','approximate','synthetic') NOT NULL,
    source_url   VARCHAR(255)  NULL,
    accessed_on  DATE          NULL,
    CONSTRAINT pk_stop PRIMARY KEY (stop_id),
    CONSTRAINT uq_stop_gtfs UNIQUE (gtfs_stop_id),
    CONSTRAINT uq_stop_single_ttmc UNIQUE (ttmc_marker),
    CONSTRAINT ck_stop_lat CHECK (latitude  BETWEEN -90 AND 90),
    CONSTRAINT ck_stop_lon CHECK (longitude BETWEEN -180 AND 180),
    CONSTRAINT ck_stop_source CHECK (provenance <> 'verified' OR source_url IS NOT NULL),
    INDEX ix_stop_name (stop_name)
) ENGINE=InnoDB;
```

The business rule is "**at most one** stop is the TTMC". How do you enforce a rule about *how many rows* have a property?

A `UNIQUE` index on `is_ttmc` would allow only one `TRUE` row — but also only one `FALSE` row, which is useless. The trick uses a fact about unique indexes in MySQL (and the SQL standard): **NULLs are never equal to each other, so a unique index allows any number of NULLs.** The generated column `ttmc_marker` is `1` for the TTMC and `NULL` for every other stop. A `UNIQUE` index on `ttmc_marker` then allows unlimited NULLs (ordinary stops) but only one `1`. Inserting a second TTMC fails with a duplicate-key error.

> [!KEY] Partial uniqueness with a generated column
> To make a value unique only among rows satisfying a condition, create a generated column that equals the value when the condition holds and NULL otherwise, and put a UNIQUE index on it. PostgreSQL has partial indexes (`CREATE UNIQUE INDEX … WHERE is_ttmc`); MySQL does not, and this is the idiomatic substitute. The project uses the same trick a second time, for "one approved recommendation per date".

`ck_stop_source` encodes an implication. "If the provenance is verified, then a source URL is present" is $P \Rightarrow Q$, which is logically $\neg P \lor Q$: `provenance <> 'verified' OR source_url IS NOT NULL`. You will see this pattern in several CHECK constraints.

Latitude and longitude are `DECIMAL(9,6)`: six decimal places is about 11 cm, and DECIMAL stores them exactly, unlike FLOAT.

### route

```sql
CREATE TABLE route (
    route_id            SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    route_no            VARCHAR(20)       NOT NULL,
    gtfs_route_id       VARCHAR(40)       NULL,
    service_type        VARCHAR(20)       NOT NULL,
    origin_stop_id      INT UNSIGNED      NOT NULL COMMENT 'TTMC end; FROM_TTMC runs origin -> destination',
    destination_stop_id INT UNSIGNED      NOT NULL COMMENT 'far terminal',
    distance_km         DECIMAL(5,2)      NOT NULL COMMENT 'one-way, mean of both directions',
    round_trip_min      DECIMAL(5,1)      NOT NULL COMMENT 'scheduled running time, both directions',
    layover_min         DECIMAL(4,1)      NOT NULL DEFAULT 0,
    ...
    CONSTRAINT fk_route_service FOREIGN KEY (service_type)        REFERENCES service_policy (service_type),
    CONSTRAINT fk_route_origin  FOREIGN KEY (origin_stop_id)      REFERENCES stop (stop_id),
    CONSTRAINT fk_route_dest    FOREIGN KEY (destination_stop_id) REFERENCES stop (stop_id),
    CONSTRAINT ck_route_ends     CHECK (origin_stop_id <> destination_stop_id),
    ...
```

`route` references `stop` **twice** (origin and destination). This is common and perfectly legal: two foreign keys on different columns to the same parent table. In queries you join `stop` twice with different aliases. The cycle time used everywhere is `round_trip_min + layover_min`.

### route_stop — ordered stop patterns

```sql
CREATE TABLE route_stop (
    route_id                SMALLINT UNSIGNED NOT NULL,
    direction               ENUM('FROM_TTMC','TO_TTMC') NOT NULL,
    stop_sequence           SMALLINT UNSIGNED NOT NULL,
    stop_id                 INT UNSIGNED      NOT NULL,
    distance_from_origin_km DECIMAL(6,3)      NOT NULL,
    scheduled_offset_min    DECIMAL(5,1)      NULL,
    CONSTRAINT pk_route_stop PRIMARY KEY (route_id, direction, stop_sequence),
    CONSTRAINT fk_rs_route FOREIGN KEY (route_id) REFERENCES route (route_id) ON DELETE CASCADE,
    CONSTRAINT fk_rs_stop  FOREIGN KEY (stop_id)  REFERENCES stop (stop_id),
    CONSTRAINT ck_rs_seq  CHECK (stop_sequence >= 1),
    CONSTRAINT uq_rs_stop_once UNIQUE (route_id, direction, stop_id),
    CONSTRAINT ck_rs_dist CHECK (distance_from_origin_km >= 0),
    INDEX ix_route_stop_stop (stop_id)
) ENGINE=InnoDB;
```

This is a **many-to-many association with an ordering attribute**: a route visits many stops and a stop is served by many routes. The table has two candidate keys:

- `(route_id, direction, stop_sequence)` — "the 5th stop of 375-D away from the TTMC" — chosen as the primary key;
- `(route_id, direction, stop_id)` — a stop appears at most once in a pattern — enforced as `uq_rs_stop_once`.

The second key is what makes the fare model work: given a route, a direction and a stop, there is exactly one sequence number, so "how many stops between A and B" is well defined (Chapter 6). It also lets the passenger search find "routes through stop A then stop B" with a self-join. `ON DELETE CASCADE` means deleting a route deletes its patterns automatically — a pattern has no meaning without its route.

`ix_route_stop_stop (stop_id)` supports the reverse lookup "which routes serve this stop?". InnoDB would create an index on the foreign-key column anyway, but declaring it makes the intent explicit.

### route_bus_type_compat, timetable, fare_slab, depot

- `route_bus_type_compat (route_id, bus_type_id)` lists which bus types may serve which routes — a pure association table whose primary key is both columns. With one bus type (D12) every route is compatible with it, but the optimizer and triggers are written for the general case, and tests exercise mixed fleets.
- `timetable` stores the real scheduled departures from GTFS (`route_id, direction, day_type, departure_time`). It has a surrogate key, *not* a unique key on its other columns, because the source timetable genuinely contains same-minute duplicate departures; the table comment says so.
- `fare_slab` maps a range of stop intervals to a fare. `min_intervals` is unique, and a CHECK ensures `max_intervals IS NULL OR max_intervals >= min_intervals`; `NULL` means "no upper limit". Non-overlap between rows is again a trigger.
- `depot` is a single notional depot (D3), referenced by `bus` and `staff`.

## The fleet and staff

### bus_type and bus

```sql
CREATE TABLE bus_type (
    bus_type_id      SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    model_name       VARCHAR(80)       NOT NULL,
    ...
    seating_capacity SMALLINT UNSIGNED NOT NULL,
    rated_capacity   SMALLINT UNSIGNED NOT NULL,
    crush_capacity   SMALLINT UNSIGNED NOT NULL,
    ...
    CONSTRAINT ck_bt_seats CHECK (seating_capacity > 0),
    CONSTRAINT ck_bt_rated CHECK (rated_capacity > seating_capacity),
    CONSTRAINT ck_bt_crush CHECK (crush_capacity > rated_capacity),
    ...
CREATE TABLE bus (
    bus_id          INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    registration_no VARCHAR(20)       NOT NULL COMMENT 'synthetic fleet identifier, e.g. SYN-BUS-0001',
    bus_type_id     SMALLINT UNSIGNED NOT NULL,
    depot_id        SMALLINT UNSIGNED NOT NULL,
    commissioned_on DATE              NOT NULL,
    lifecycle       ENUM('ACTIVE','RETIRED') NOT NULL DEFAULT 'ACTIVE',
    ...
```

Capacities belong to the *type*, not to each bus; `bus` only references its type. This is normalisation at work (Chapter 5): storing `seating_capacity` on every bus would repeat it 237 times and allow inconsistency. The chain of CHECK constraints guarantees `0 < seating < rated < crush`.

`bus.lifecycle` is the **long-term** status (in service or retired). Whether a bus can run **on a particular day** is a different fact with a different key, stored in `bus_availability`.

### staff

Drivers and conductors, with a role ENUM. One CHECK constraint captures a conditional rule — a driver must have a licence:

```sql
CONSTRAINT ck_staff_driver_licence CHECK (role <> 'DRIVER'
                                       OR (licence_no IS NOT NULL AND licence_valid_until IS NOT NULL))
```

Read it as "role is DRIVER ⇒ licence fields present". `licence_no` is UNIQUE (NULLs allowed for conductors, again because NULLs do not collide).

## Day-level operations

### bus_availability — availability by exception

```sql
CREATE TABLE bus_availability (
    cal_date DATE         NOT NULL,
    bus_id   INT UNSIGNED NOT NULL,
    status   ENUM('AVAILABLE','MAINTENANCE','BREAKDOWN','OFF_ROAD') NOT NULL,
    reason   VARCHAR(120) NULL,
    CONSTRAINT pk_bus_availability PRIMARY KEY (cal_date, bus_id),
    CONSTRAINT fk_ba_date FOREIGN KEY (cal_date) REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_ba_bus  FOREIGN KEY (bus_id)   REFERENCES bus (bus_id),
    INDEX ix_ba_bus (bus_id, cal_date)
) ENGINE=InnoDB COMMENT='A bus is available on a date unless a non-AVAILABLE row exists';
```

The obvious design — one row per bus per day saying whether it is available — would need $237 \times 183 \approx 43{,}000$ rows, almost all saying "AVAILABLE", and a new batch of rows every day. Instead the table records **exceptions only**: *no row means available*. Only days on which a bus is in maintenance, broken down or off the road have a row. Every query that needs availability therefore uses `COALESCE(ba.status, 'AVAILABLE')` after a LEFT JOIN, or `NOT EXISTS (… status <> 'AVAILABLE')`.

> [!KEY] Store exceptions, not the default
> When almost every (entity, day) pair has the same default value, store only the exceptions and treat a missing row as the default. It saves space, avoids daily bulk inserts, and makes "what was unusual?" a trivial query. The cost is that every reader must know the convention — which is why it is written in the table comment.

The primary key `(cal_date, bus_id)` serves queries "which buses are unavailable on this date?". The secondary index `ix_ba_bus (bus_id, cal_date)` serves the opposite direction, "this bus's history".

### maintenance_record

A maintenance or breakdown episode for a bus, from `start_date` to `end_date` (CHECK `end_date >= start_date`), with both dates referencing `calendar_date`. Inserting a record fires a trigger that writes the corresponding `bus_availability` rows for every day of the episode (Chapter 6). The two tables therefore hold the same information at different granularities — the record is the *event*, availability is its *effect per day* — and the trigger keeps them in step.

## Forecasting and optimisation tables

- **`model_version`**: one row per trained model (baselines included) with its training window and test metrics (MAE, RMSE, WAPE, R²), the path of its saved artifact, and `mongo_run_id` linking to the full run document.
- **`demand_prediction`**: `(route_id, cal_date, model_version_id) → predicted_demand, lower_bound, upper_bound`. The key includes the model version, so several models' predictions for the same day can coexist (the test month stores all four). CHECK `ck_dp_interval` ensures `lower ≤ predicted ≤ upper` when both bounds are present.
- **`allocation_recommendation`**: the header of a recommendation for a `target_date`, with its lifecycle status and summary figures from the optimizer.
- **`recommendation_line`**: `(recommendation_id, bus_id) → route_id` — the recommended route for each bus. The primary key makes "one route per bus per recommendation" structural. `is_admin_edit` marks lines changed by an administrator.
- **`recommendation_route_summary`**: per-route comparison (predicted demand, minimum buses, current vs recommended buses and standee-trips) for display.

### "At most one approved recommendation per date"

```sql
CREATE TABLE allocation_recommendation (
    recommendation_id     INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    target_date           DATE          NOT NULL,
    status                ENUM('PENDING','APPROVED','REJECTED','SUPERSEDED') NOT NULL DEFAULT 'PENDING',
    ...
    reviewed_by           INT UNSIGNED  NULL,
    reviewed_at           DATETIME      NULL,
    approved_marker       DATE GENERATED ALWAYS AS (IF(status = 'APPROVED', target_date, NULL)) STORED,
    CONSTRAINT uq_ar_one_approved_per_date UNIQUE (approved_marker),
    CONSTRAINT ck_ar_review   CHECK (status IN ('PENDING','SUPERSEDED')
                                     OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)),
    ...
```

This is the partial-uniqueness trick again. `approved_marker` equals the target date when the recommendation is approved and NULL otherwise. Its UNIQUE index allows many pending, rejected or superseded recommendations for a date but **only one approved**. Even if two administrators somehow approved two recommendations for the same day concurrently, the second commit would fail with a duplicate-key error. `ck_ar_review` adds: an approved or rejected recommendation must record who reviewed it and when.

@fig er_decision.png | The recommendation and allocation tables. A recommendation's lines become the official allocation only through sp_approve_recommendation. | 0.95

@fig states_rec.png | Lifecycle of a recommendation. Approving one recommendation supersedes every other pending or approved recommendation for the same date. | 0.85

## The official allocation, its history, and trips

### daily_allocation

```sql
CREATE TABLE daily_allocation (
    cal_date          DATE              NOT NULL,
    bus_id            INT UNSIGNED      NOT NULL,
    route_id          SMALLINT UNSIGNED NOT NULL,
    source            ENUM('MANUAL','RECOMMENDATION') NOT NULL,
    recommendation_id INT UNSIGNED      NULL,
    assigned_by       INT UNSIGNED      NULL,
    assigned_at       DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_daily_allocation PRIMARY KEY (cal_date, bus_id),
    CONSTRAINT uq_da_trip_target UNIQUE (cal_date, bus_id, route_id),
    CONSTRAINT fk_da_date  FOREIGN KEY (cal_date)          REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_da_bus   FOREIGN KEY (bus_id)            REFERENCES bus (bus_id),
    CONSTRAINT fk_da_route FOREIGN KEY (route_id)          REFERENCES route (route_id),
    CONSTRAINT fk_da_rec   FOREIGN KEY (recommendation_id) REFERENCES allocation_recommendation (recommendation_id),
    CONSTRAINT fk_da_user  FOREIGN KEY (assigned_by)       REFERENCES app_user (user_id),
    CONSTRAINT ck_da_source CHECK ((source = 'RECOMMENDATION' AND recommendation_id IS NOT NULL)
                                OR (source = 'MANUAL' AND recommendation_id IS NULL)),
    INDEX ix_da_route (cal_date, route_id)
) ENGINE=InnoDB;
```

This is the most important table in the system: **which bus serves which route on which day**. Three things deserve attention.

**1. The primary key is the rule.** `PRIMARY KEY (cal_date, bus_id)` means a bus can appear at most once per day, which *is* the rule "one route per bus per day" (D1). No trigger or application check is needed.

**2. A superkey that exists only to be referenced.** `uq_da_trip_target UNIQUE (cal_date, bus_id, route_id)` is logically redundant: since `(cal_date, bus_id)` is already unique, adding `route_id` cannot create duplicates. It is a **superkey** (a key plus an extra column). Why declare it? Because a foreign key in MySQL must reference columns that are indexed as a key, and the `trip` table wants to reference all three columns:

```sql
CONSTRAINT fk_trip_allocation FOREIGN KEY (cal_date, bus_id, route_id)
           REFERENCES daily_allocation (cal_date, bus_id, route_id),
```

With this **composite foreign key**, a trip can only be recorded for a bus on the route it was actually allocated to that day. A trip with bus 17 on route 3 on 1 July is rejected unless `daily_allocation` contains `(2026-07-01, 17, 3)`. A plain foreign key on `(cal_date, bus_id)` would only check that the bus was allocated *somewhere*; the superkey lets the database check the route too.

> [!KEY] Superkey + composite FK = cross-table consistency
> When a child row must agree with a parent row on a non-key attribute (here, the route), add a UNIQUE constraint on the parent's key plus that attribute, and point a composite foreign key at it. The database then guarantees the agreement with no triggers.

The same foreign key has a second, very useful effect. Because trips reference allocations with the default `ON DELETE RESTRICT` behaviour, **an allocation cannot be deleted or have its route changed once trips have run on it**. This is how the system guarantees that history is never rewritten: `sp_approve_recommendation` deletes and re-inserts a day's allocation, and that delete fails with MySQL error 1451 if the day has already operated. The API turns that into a 409 response (and, since decision D43, checks first to give a clearer message).

**3. A CHECK that ties two columns together.** `ck_da_source` says an allocation either came from a recommendation (and names it) or was manual (and names none) — never a mixture.

Finally, BEFORE INSERT and BEFORE UPDATE triggers validate every row against bus lifecycle, commissioning date, daily availability and route compatibility (Chapter 6). The table comment states the policy: *written only by admins (manual) or `sp_approve_recommendation`*.

### allocation_history — an append-only audit trail

```sql
CREATE TABLE allocation_history (
    history_id   BIGINT UNSIGNED   NOT NULL AUTO_INCREMENT,
    cal_date     DATE              NOT NULL,
    bus_id       INT UNSIGNED      NOT NULL,
    action       ENUM('INSERT','UPDATE','DELETE') NOT NULL,
    old_route_id SMALLINT UNSIGNED NULL,
    new_route_id SMALLINT UNSIGNED NULL,
    source       ENUM('MANUAL','RECOMMENDATION') NULL,
    changed_by   INT UNSIGNED      NULL COMMENT 'from session variable @app_user_id',
    changed_at   DATETIME(3)       NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    CONSTRAINT pk_allocation_history PRIMARY KEY (history_id),
    INDEX ix_ah_date_bus (cal_date, bus_id)
) ENGINE=InnoDB COMMENT='Append-only audit trail; maintained by triggers (no FKs so history survives deletes)';
```

Every insert, update and delete on `daily_allocation` writes a row here, through AFTER triggers. Notice what is *missing*: **foreign keys**. That is deliberate. An audit trail must outlive the data it describes; if `allocation_history.bus_id` referenced `bus`, you could never delete a bus that had ever been allocated, and an `ON DELETE CASCADE` would erase the history. Two more triggers make the table append-only by raising an error on any UPDATE or DELETE. `DATETIME(3)` stores milliseconds, so the order of changes within a single transaction is visible.

`changed_by` comes from the session variable `@app_user_id`, which the API sets before every write (Chapter 13). A trigger has no other way to know which application user caused a change, because all requests use the same database account.

### trip and trip_ticket_summary

`trip` is the largest table (616,914 rows): one row per one-way trip, with its direction, crew, scheduled and actual times, `total_boarded` (passengers who boarded) and `max_onboard` (the peak simultaneous load). CHECK constraints ensure `max_onboard <= total_boarded`, arrival after departure, and that the driver and conductor are different people. A trigger checks that the driver has the DRIVER role and the conductor the CONDUCTOR role — a rule about the *referenced* row, which a CHECK cannot express.

Note the comment *"Standing passengers are derived in `v_trip_load`, never stored"*. Standees depend on the bus's seating capacity, which is a fact about the bus type, not the trip. Storing it in `trip` would create a transitive dependency (trip → bus → bus_type → seats) and break if capacities were reconfigured.

`trip_ticket_summary` stores tickets **aggregated** per trip × fare category × fare slab (D4): `ticket_count` and `revenue_inr`. Six months of individual tickets would be over 35 million rows with no analytical benefit; the aggregate has 7.65 million. Fare categories are REGULAR (pays the slab fare), SHAKTI (free travel for women on Ordinary services) and PASS (pass holders). `revenue_inr` stores the amount actually charged, because fares are reconfigurable and history must not change when they do.

Three secondary indexes on `trip` match the three ways it is queried: by date and route (daily summaries), by bus and date (a bus's day), and by route, date and direction (crowding by direction).

## Users

`app_user` holds administrator accounts. `password_hash` has a CHECK that it starts with `$2` — the prefix of every bcrypt hash — so a plaintext password cannot be stored even by mistake. `role` is an ENUM with the single value `ADMIN`, which leaves room for future roles without changing the column type's meaning. Passengers have no accounts (D10).

## Derived summary tables

Two tables hold **derived** data — a deliberate, documented denormalisation:

- **`daily_route_demand`** `(route_id, cal_date)`: total boarded (the ML target), trips operated, buses allocated, peak load, standee-trips and overcrowded trips for each route-day. Computing these from 616,914 trips on every dashboard load or training run would be slow; storing them is a classic **materialised aggregate**. It is rebuilt by `sp_refresh_daily_demand(from, to)`.
- **`route_band_profile`** `(route_id, band_id, direction)`: the share of a route's daily boardings in each band and direction ($h$) and the ratio of peak load to boardings ($\alpha$), from a trailing window of history. It is rebuilt by `sp_refresh_route_profiles(from, to)` before each optimisation (Chapter 12).

Both have a `refreshed_at` timestamp, and the only code that writes them is their refresh procedure, which deletes and re-inserts the range in one transaction. Chapter 5 discusses why this is acceptable.

## Counting the schema

| Group | Tables |
|---|---|
| Policy and calendar | `service_policy`, `time_band`, `calendar_date` |
| Reference | `stop`, `depot`, `route`, `route_stop`, `route_bus_type_compat`, `fare_slab`, `timetable` |
| Fleet and people | `bus_type`, `bus`, `staff`, `app_user` |
| Day-level operations | `bus_availability`, `maintenance_record`, `daily_allocation`, `allocation_history`, `trip`, `trip_ticket_summary` |
| Forecasting and optimisation | `model_version`, `demand_prediction`, `allocation_recommendation`, `recommendation_line`, `recommendation_route_summary` |
| Derived summaries | `daily_route_demand`, `route_band_profile` |

That is 3 + 7 + 4 + 6 + 5 + 2 = 27 tables.

> [!Q] Check your understanding
> 1. Why does `uq_stop_single_ttmc` allow 766 ordinary stops but only one TTMC?
> 2. `uq_da_trip_target` can never be violated on its own. Why is it in the schema?
> 3. What would break if `allocation_history.bus_id` had a foreign key to `bus` with `ON DELETE CASCADE`?
> 4. Write the query "buses unavailable on 2026-08-15" using the availability-by-exception convention.
> 5. Why is `trip.standing_passengers` not a column?
