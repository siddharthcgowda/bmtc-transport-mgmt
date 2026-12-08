# Views, functions, procedures and triggers {#routines}

This chapter reads the stored programs line by line. They are where the database stops being a passive store and starts enforcing the business. If you understand this chapter you understand how the system keeps itself correct.

## A primer on MySQL stored programs

### DELIMITER

A stored program body contains semicolons, but the `mysql` client normally sends a statement to the server at every `;`. The `DELIMITER` command changes the client-side terminator so that the whole `CREATE … END` block is sent at once:

```sql
DELIMITER $$
CREATE PROCEDURE p()
BEGIN
    SELECT 1;          -- this ; no longer ends the CREATE statement
END$$
DELIMITER ;
```

`DELIMITER` is a feature of the command-line client, **not** SQL. Python drivers send one statement at a time and do not understand it, which is why the database test suite (`db/tests/conftest.py`) pipes the init scripts through the `mysql` client inside the container (`docker exec … mysql`) instead of executing them through the Python driver.

### Characteristics

Each routine declares what it does to data: `READS SQL DATA` (only reads), `MODIFIES SQL DATA` (writes), `NOT DETERMINISTIC` (may return different results for the same arguments because the data may change). With binary logging enabled, MySQL refuses to create functions unless it trusts them, which is why `docker-compose.yml` starts MySQL with `--log-bin-trust-function-creators=1`.

### Raising errors: SIGNAL

```sql
SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Bus 17 is unavailable on 2026-12-01 (MAINTENANCE)';
```

SQLSTATE `45000` means "unhandled user-defined exception". The statement that caused it fails. MySQL reports it to the client as **error number 1644** with the message text. The API recognises 1644 and turns it into HTTP 409 with the message, so the database's wording reaches the administrator's screen unchanged.

### Handlers, ROLLBACK and RESIGNAL

```sql
DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
```

This line, at the top of every writing procedure, means: if *any* error occurs in this block, roll back the transaction, then **re-raise the same error** to the caller (`RESIGNAL`) and exit. Without `RESIGNAL`, the handler would swallow the error and the caller would think the procedure had succeeded. Without `ROLLBACK`, a half-done transaction would be left open on the connection.

## Views

Views are named queries. The project uses seven, as stable read models that hide joins from the application.

### v_trip_load — deriving standees

```sql
CREATE OR REPLACE VIEW v_trip_load AS
SELECT  t.trip_id, t.cal_date, t.route_id, r.route_no, t.direction, t.bus_id,
        t.scheduled_departure, tb.band_id, tb.band_code,
        t.total_boarded, t.max_onboard, bt.seating_capacity, bt.crush_capacity,
        -- both operands cast: SIGNED - UNSIGNED is evaluated as UNSIGNED in MySQL
        GREATEST(0, CAST(t.max_onboard AS SIGNED) - CAST(bt.seating_capacity AS SIGNED))
                                                                         AS standing_passengers,
        ROUND(t.max_onboard / bt.seating_capacity, 3)                    AS seated_load_factor
FROM    trip t
JOIN    route r     ON r.route_id     = t.route_id
JOIN    bus b       ON b.bus_id       = t.bus_id
JOIN    bus_type bt ON bt.bus_type_id = b.bus_type_id
LEFT JOIN time_band tb ON t.scheduled_departure >= tb.start_time
                      AND t.scheduled_departure <  tb.end_time;
```

Three lessons are packed into this view.

**The UNSIGNED trap.** `max_onboard` and `seating_capacity` are `SMALLINT UNSIGNED`. In MySQL, subtracting two unsigned values produces an *unsigned* result; if the result would be negative, MySQL raises "BIGINT UNSIGNED value is out of range" (error 1690) instead of returning −12. So `GREATEST(0, t.max_onboard - bt.seating_capacity)` would fail for every trip with free seats. Casting **both** operands to `SIGNED` first makes the subtraction signed, and `GREATEST(0, …)` then clamps it.

> [!WARN] Unsigned arithmetic in MySQL
> `SELECT CAST(5 AS UNSIGNED) - CAST(7 AS UNSIGNED)` raises error 1690 under default settings. Whenever you subtract unsigned columns, cast to SIGNED first. The comment inside the view records the lesson for future maintainers.

**A range join.** Time bands are joined not by equality but by a range condition: the departure falls in `[start_time, end_time)`. The half-open interval (≥ start, < end) means a departure exactly at 07:00 belongs to AM_PEAK and not to EARLY. Because the triggers guarantee bands never overlap, each trip matches at most one band.

**LEFT JOIN for safety.** If a departure fell outside every band, an inner join would silently drop the trip from every crowding statistic; the LEFT JOIN keeps it with a NULL band, and downstream queries filter `band_id IS NOT NULL` explicitly.

### The other views

| View | Purpose | Notable technique |
|---|---|---|
| `v_route_daily_summary` | `daily_route_demand` joined with route and calendar attributes, plus `overcrowded_trip_share` | `NULLIF(trips, 0)` prevents division by zero |
| `v_fleet_status` | Every active bus on every date with availability and allocation | `CROSS JOIN` calendar × bus, then LEFT JOINs; `COALESCE(ba.status, 'AVAILABLE')` implements availability by exception |
| `v_route_stops_ordered` | Ordered stops per route and direction for passenger pages | plain join |
| `v_route_min_service` | $m_r = \max(1, \lceil C_r / H_{\max} \rceil)$ per route (N3) | `GREATEST(1, CEIL(...))` |
| `v_allocation_conflicts` | Allocations made invalid *after the fact* (e.g. a breakdown recorded after allocation) | `CASE` to classify the conflict |
| `v_trip_ticket_mismatch` | Trips whose ticket counts do not add up to `total_boarded` | `GROUP BY … HAVING` (used by validation) |

`v_fleet_status` deserves a second look. A `CROSS JOIN` of 183 dates and 237 buses has 43,371 rows; the view never materialises that, because the API always filters `WHERE cal_date = ?` and the optimizer pushes the predicate into the join. The view expresses *what* the fleet status is; MySQL decides *how* to compute it for one date.

`v_allocation_conflicts` exists because triggers validate a row only when it is written. If a bus is allocated on Monday and a breakdown for that day is recorded on Sunday night, the allocation was valid when written and is invalid now. The view finds such rows, and the dashboard shows their count.

## Functions

### fn_allocation_error — one rule, three callers

```sql
CREATE FUNCTION fn_allocation_error(p_date DATE, p_bus INT UNSIGNED, p_route SMALLINT UNSIGNED)
RETURNS VARCHAR(200)
READS SQL DATA
NOT DETERMINISTIC
BEGIN
    DECLARE v_lifecycle  VARCHAR(10);
    DECLARE v_commission DATE;
    DECLARE v_type       SMALLINT UNSIGNED;
    DECLARE v_status     VARCHAR(20);

    SELECT lifecycle, commissioned_on, bus_type_id
      INTO v_lifecycle, v_commission, v_type
      FROM bus WHERE bus_id = p_bus;

    IF v_lifecycle IS NULL THEN
        RETURN CONCAT('Bus ', p_bus, ' does not exist');
    END IF;
    IF v_lifecycle <> 'ACTIVE' THEN
        RETURN CONCAT('Bus ', p_bus, ' is retired');
    END IF;
    IF v_commission > p_date THEN
        RETURN CONCAT('Bus ', p_bus, ' is not commissioned on ', p_date);
    END IF;

    SELECT status INTO v_status
      FROM bus_availability WHERE cal_date = p_date AND bus_id = p_bus;
    IF v_status IS NOT NULL AND v_status <> 'AVAILABLE' THEN
        RETURN CONCAT('Bus ', p_bus, ' is unavailable on ', p_date, ' (', v_status, ')');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM route_bus_type_compat
                    WHERE route_id = p_route AND bus_type_id = v_type) THEN
        RETURN CONCAT('Bus ', p_bus, ' (type ', v_type, ') is not compatible with route ', p_route);
    END IF;

    RETURN NULL;
END$$
```

This function encodes the **allocation rule**: a bus may serve a route on a date only if it exists, is active, has been commissioned by that date, is not marked unavailable that day, and is of a type compatible with the route. It returns `NULL` if the allocation is valid and an explanatory message otherwise.

Why a function that *returns* an error message, rather than one that raises it? Because it has several callers that react differently: the `daily_allocation` triggers raise it with `SIGNAL`; `sp_check_recommendation_line` raises it for recommendation lines; a reporting query could list all problems without failing. One definition of the rule, many uses — the **single source of truth** principle applied inside the database.

> [!NOTE] SELECT … INTO with no rows
> If `SELECT … INTO v_x FROM …` finds no row, MySQL leaves `v_x` unchanged (here NULL, its default) and raises only a warning ("No data"). The function relies on this: a missing bus leaves `v_lifecycle` NULL, and a missing availability row leaves `v_status` NULL — which, by the exception convention, means available.

### The fare functions

The stop-count fare model (D14) is three small functions that compose:

```sql
-- intervals travelled = seq(alight) - seq(board), on the same route and direction
CREATE FUNCTION fn_stop_intervals(p_route SMALLINT UNSIGNED, p_direction VARCHAR(10),
                                  p_board INT UNSIGNED, p_alight INT UNSIGNED)
RETURNS SMALLINT UNSIGNED ...
    SELECT stop_sequence INTO v_board FROM route_stop
     WHERE route_id = p_route AND direction = p_direction AND stop_id = p_board;
    SELECT stop_sequence INTO v_alight FROM route_stop
     WHERE route_id = p_route AND direction = p_direction AND stop_id = p_alight;
    IF v_board IS NULL THEN SIGNAL ... 'Boarding stop is not on this route and direction'
    IF v_alight IS NULL THEN SIGNAL ... 'Destination stop is not on this route and direction'
    IF v_alight <= v_board THEN SIGNAL ... 'Destination must come after the boarding stop ...'
    RETURN v_alight - v_board;

-- which slab covers n intervals
CREATE FUNCTION fn_fare_slab_for(p_intervals SMALLINT UNSIGNED) RETURNS TINYINT UNSIGNED ...
    SELECT fare_slab_id INTO v_slab FROM fare_slab
     WHERE p_intervals >= min_intervals
       AND (max_intervals IS NULL OR p_intervals <= max_intervals);

-- the fare in INR
CREATE FUNCTION fn_journey_fare(p_route, p_direction, p_board, p_alight) RETURNS DECIMAL(7,2) ...
    RETURN (SELECT fare_inr FROM fare_slab
             WHERE fare_slab_id = fn_fare_slab_for(fn_stop_intervals(p_route, p_direction, p_board, p_alight)));
```

The `uq_rs_stop_once` key is what makes the two `SELECT … INTO` statements return at most one row each. The fare depends only on the *difference* of sequence numbers, so boarding at stop 2 and alighting at stop 5 costs the same as stop 10 to stop 13 — three intervals, slab 1, ₹10.

> [!EX] A fare quote
> On route 375-D, direction FROM_TTMC, a passenger boards at sequence 3 and alights at sequence 12: $12 - 3 = 9$ intervals. Slab 3 covers 8–12 intervals, so the fare is ₹20. Travelling the whole pattern (23 stops, 22 intervals) falls in slab 5 (19–25), ₹30. The validation in `fn_stop_intervals` also rejects travelling "backwards" (alight before board) — direction matters.

| Slab | Intervals | Fare (synthetic) |
|---|---|---|
| 1 | 1–3 | ₹10 |
| 2 | 4–7 | ₹15 |
| 3 | 8–12 | ₹20 |
| 4 | 13–18 | ₹25 |
| 5 | 19–25 | ₹30 |
| 6 | 26 or more | ₹35 |

## Procedures

### Read procedures

`sp_available_buses(date)` returns buses that may be allocated on a date — active, commissioned, and with no non-AVAILABLE row — with their capacities. It is the optimizer's input for the fleet.

`sp_min_service(date)` returns each route's minimum buses and how many compatible buses are available, with an `individually_feasible` flag. The comment explains a subtle point: this checks each route *on its own*; whether all minima can be met *together* is a matching problem that the optimizer decides, because routes compete for the same buses.

### sp_routes_between_stops — a self-join

```sql
SELECT  r.route_no, r.service_type, a.direction,
        sa.stop_name AS board_at, sb.stop_name AS alight_at,
        b.stop_sequence - a.stop_sequence                       AS stop_intervals,
        ROUND(b.distance_from_origin_km - a.distance_from_origin_km, 2) AS distance_km,
        ROUND(b.scheduled_offset_min - a.scheduled_offset_min, 0)       AS scheduled_minutes,
        fn_journey_fare(a.route_id, a.direction, a.stop_id, b.stop_id)  AS fare_inr
FROM    route_stop a
JOIN    route_stop b ON b.route_id = a.route_id
                    AND b.direction = a.direction
                    AND b.stop_sequence > a.stop_sequence
JOIN    stop sa ON sa.stop_id = a.stop_id
JOIN    stop sb ON sb.stop_id = b.stop_id
JOIN    route r ON r.route_id = a.route_id
WHERE   sa.stop_name = p_from_name
  AND   sb.stop_name = p_to_name
ORDER BY scheduled_minutes, r.route_no;
```

`route_stop` is joined to **itself**: alias `a` is the boarding position and `b` the alighting position on the *same* route and direction, with `b` later than `a`. This answers "which routes take me from A to B?" in one query, with the fare computed per row. The `ix_route_stop_stop (stop_id)` index lets MySQL start from the few `route_stop` rows for the named stop rather than scanning all patterns.

### sp_refresh_daily_demand — a transactional rebuild

```sql
CREATE PROCEDURE sp_refresh_daily_demand(IN p_from DATE, IN p_to DATE)
MODIFIES SQL DATA
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
    IF p_from IS NULL OR p_to IS NULL OR p_from > p_to THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid date range';
    END IF;

    START TRANSACTION;
    DELETE FROM daily_route_demand WHERE cal_date BETWEEN p_from AND p_to;

    INSERT INTO daily_route_demand
           (route_id, cal_date, total_boarded, trips_operated, buses_allocated,
            peak_max_onboard, standee_trips, overcrowded_trips)
    SELECT  l.route_id, l.cal_date,
            SUM(l.total_boarded),
            COUNT(*),
            (SELECT COUNT(*) FROM daily_allocation da
              WHERE da.cal_date = l.cal_date AND da.route_id = l.route_id),
            MAX(l.max_onboard),
            SUM(l.standing_passengers),
            SUM(l.standing_passengers > 0)
    FROM    v_trip_load l
    WHERE   l.cal_date BETWEEN p_from AND p_to
    GROUP BY l.route_id, l.cal_date;
    COMMIT;
END$$
```

Points to notice:

- **Delete-then-insert inside one transaction** makes the refresh idempotent and atomic.
- **A correlated subquery** counts the buses allocated to each route-day.
- **`SUM(l.standing_passengers > 0)`** counts trips with at least one standee: in MySQL a comparison evaluates to 1 or 0, so summing it counts the true cases. (Portable SQL would write `SUM(CASE WHEN … THEN 1 ELSE 0 END)`.)
- It reads from the view `v_trip_load`, so the standee definition exists in exactly one place.

### sp_refresh_route_profiles — the optimizer's demand shape

For each route, band and direction it computes, over trips in a window:

$$ h_{r,b,\text{dir}} = \frac{\text{boardings in } (b, \text{dir})}{\text{all boardings on } r}, \qquad \alpha_{r,b,\text{dir}} = \frac{\sum \text{max\_onboard}}{\sum \text{total\_boarded}} \text{ within } (b, \text{dir}). $$

$h$ says what share of the day's passengers travel in that band and direction; $\alpha$ converts boardings into peak load (a passenger who boards and alights within a few stops frees the seat for someone else, so peak load is less than boardings). Chapter 12 uses them to turn a daily forecast into band loads. The SQL joins `v_trip_load` with a derived table of route totals and groups by route, band and direction.

### sp_approve_recommendation — the most important procedure

```sql
CREATE PROCEDURE sp_approve_recommendation(IN p_rec INT UNSIGNED, IN p_admin INT UNSIGNED)
MODIFIES SQL DATA
BEGIN
    DECLARE v_date   DATE;
    DECLARE v_status VARCHAR(12);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET @app_user_id = NULL; RESIGNAL; END;

    START TRANSACTION;

    SELECT target_date, status INTO v_date, v_status
      FROM allocation_recommendation
     WHERE recommendation_id = p_rec
       FOR UPDATE;                                                        -- (1) lock

    IF v_date IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Recommendation not found';
    END IF;
    IF v_status <> 'PENDING' THEN                                          -- (2) checks
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be approved';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app_user WHERE user_id = p_admin AND is_active AND role = 'ADMIN') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Approver must be an active ADMIN';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM recommendation_line WHERE recommendation_id = p_rec) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Recommendation has no lines';
    END IF;

    SET @app_user_id = p_admin;                                            -- (3) audit identity

    UPDATE allocation_recommendation                                       -- (4) supersede others
       SET status = 'SUPERSEDED'
     WHERE target_date = v_date
       AND recommendation_id <> p_rec
       AND status IN ('PENDING', 'APPROVED');

    DELETE FROM daily_allocation WHERE cal_date = v_date;                  -- (5) replace allocation

    INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, recommendation_id, assigned_by)
    SELECT v_date, bus_id, route_id, 'RECOMMENDATION', p_rec, p_admin
      FROM recommendation_line
     WHERE recommendation_id = p_rec;

    UPDATE allocation_recommendation                                       -- (6) mark approved
       SET status = 'APPROVED', reviewed_by = p_admin, reviewed_at = NOW()
     WHERE recommendation_id = p_rec;

    COMMIT;
    SET @app_user_id = NULL;
END$$
```

Walk through it as the database would:

1. **Lock the recommendation row** with `SELECT … FOR UPDATE`. A second administrator approving the same recommendation at the same moment blocks here until the first transaction finishes, then reads status APPROVED and fails at step 2. Without the lock, both could pass the PENDING check (a classic check-then-act race).
2. **Validate** existence, status, approver and that there is something to approve. Each failure is a `SIGNAL`, which the handler turns into ROLLBACK + RESIGNAL.
3. **Set the audit identity** so the triggers on `daily_allocation` record who made the change.
4. **Supersede** any other pending or approved recommendation for the date. If the date already had an approved recommendation, it becomes SUPERSEDED *before* this one becomes APPROVED, so the unique `approved_marker` is never violated mid-transaction.
5. **Replace the allocation.** The DELETE fires `trg_daily_allocation_ad` once per row (audit "DELETE"); if trips have already run that day, the composite foreign key from `trip` blocks the delete with error 1451 and everything rolls back. The `INSERT … SELECT` copies the lines; `trg_daily_allocation_bi` re-validates **every** row with `fn_allocation_error`. If any bus broke down since the recommendation was generated, the insert fails with "Bus N is unavailable on … (BREAKDOWN)" and everything rolls back. Each successful row fires the audit trigger ("INSERT").
6. **Mark approved** with the reviewer and time, satisfying `ck_ar_review`; the generated `approved_marker` becomes the date.

Either all six steps take effect or none does. The administrator never sees a half-replaced day.

@fig seq_approve.png | Sequence of an approval, from the button click to COMMIT. Every arrow inside MySQL happens inside one transaction. | 1.0

> [!KEY] Why do the work in a stored procedure?
> The approval could be written as six statements sent from Python inside `db.transaction()`. Putting it in a procedure has three advantages: the whole operation is defined once, next to the data it protects; it can be called from any client (the API, the SQL demo, a test) with identical guarantees; and it runs in one round-trip, which shortens the time locks are held.

### sp_reject_recommendation and sp_swap_buses

`sp_reject_recommendation` follows the same pattern: lock, check PENDING, update status with reviewer, time and note.

`sp_swap_buses(date, bus_a, bus_b, admin)` exchanges the routes of two allocated buses. It locks **both** allocation rows with `FOR UPDATE`, checks they are allocated and on different routes, then performs two UPDATEs. Each UPDATE fires the BEFORE UPDATE trigger (validating the bus on its new route) and the AFTER UPDATE audit trigger. Why can it not simply update both rows in one statement? It could, with a `CASE`, but two clear updates inside one transaction are easier to read, and the transaction makes them atomic anyway.

## Triggers

The project has 17 triggers. Grouped by purpose:

| Table | Triggers | Purpose |
|---|---|---|
| `daily_allocation` | BI, BU | Validate with `fn_allocation_error` |
| `daily_allocation` | AI, AU, AD | Write `allocation_history` with `@app_user_id` |
| `allocation_history` | BU, BD | Forbid updates and deletes (append-only) |
| `recommendation_line` | BI, BU, BD | Only while PENDING; validate the bus on the target date |
| `maintenance_record` | AI | Mark the bus unavailable for every day of the episode |
| `time_band` | BI, BU | No overlapping bands |
| `fare_slab` | BI, BU | No overlapping interval ranges |
| `trip` | BI, BU | Driver and conductor have the right roles and are active |

(BI = BEFORE INSERT, BU = BEFORE UPDATE, BD = BEFORE DELETE, AI/AU/AD = AFTER …)

### Validation triggers on daily_allocation

```sql
CREATE TRIGGER trg_daily_allocation_bu
BEFORE UPDATE ON daily_allocation FOR EACH ROW
BEGIN
    DECLARE v_err VARCHAR(200);
    IF NOT (NEW.cal_date <=> OLD.cal_date AND NEW.bus_id <=> OLD.bus_id AND NEW.route_id <=> OLD.route_id) THEN
        SET v_err = fn_allocation_error(NEW.cal_date, NEW.bus_id, NEW.route_id);
        IF v_err IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_err;
        END IF;
    END IF;
END$$
```

The update trigger re-validates only if the date, bus or route actually changed. `<=>` is MySQL's **NULL-safe equality**: `NULL <=> NULL` is true, whereas `NULL = NULL` is NULL. This matters in general (here the columns are NOT NULL, but the idiom is defensive). Why skip validation when only `assigned_at` changes? Because a bus that is now unavailable for a past date should not block correcting an unrelated column; `v_allocation_conflicts` reports such rows instead.

### Audit triggers

```sql
CREATE TRIGGER trg_daily_allocation_au
AFTER UPDATE ON daily_allocation FOR EACH ROW
    INSERT INTO allocation_history (cal_date, bus_id, action, old_route_id, new_route_id, source, changed_by)
    VALUES (NEW.cal_date, NEW.bus_id, 'UPDATE', OLD.route_id, NEW.route_id, NEW.source, @app_user_id)$$
```

AFTER triggers run only if the row change succeeded, and they run *inside the same transaction*: if the transaction rolls back, the history rows roll back with it. The audit trail can therefore never claim a change that did not happen.

> [!WARN] Session variables survive across requests
> `@app_user_id` belongs to the database *connection*, and the API reuses connections from a pool. If a request set it and did not clear it, the next request on that connection could be audited under the wrong administrator. The API clears it in a `finally` block after every call, the pool is created with `pool_reset_session=True`, and the procedures also clear it on both success and failure (`SET @app_user_id = NULL` in the handler).

### Recommendation lines: frozen after review

```sql
CREATE PROCEDURE sp_check_recommendation_line(p_rec INT UNSIGNED, p_bus INT UNSIGNED, p_route SMALLINT UNSIGNED)
READS SQL DATA
BEGIN
    DECLARE v_date   DATE;
    DECLARE v_status VARCHAR(12);
    DECLARE v_err    VARCHAR(200);
    SELECT target_date, status INTO v_date, v_status
      FROM allocation_recommendation WHERE recommendation_id = p_rec;
    IF v_status <> 'PENDING' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be edited';
    END IF;
    SET v_err = fn_allocation_error(v_date, p_bus, p_route);
    IF v_err IS NOT NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_err;
    END IF;
END$$

CREATE TRIGGER trg_recommendation_line_bi
BEFORE INSERT ON recommendation_line FOR EACH ROW
    CALL sp_check_recommendation_line(NEW.recommendation_id, NEW.bus_id, NEW.route_id)$$
```

A trigger can `CALL` a procedure, which is how one check is shared by the insert and update triggers. The effect: once a recommendation is approved, rejected or superseded, its lines can no longer change — the record of what the administrator approved is immutable. And an administrator editing a pending recommendation cannot put a broken-down bus on a route, because the same `fn_allocation_error` applies.

### Maintenance → availability

```sql
CREATE TRIGGER trg_maintenance_ai
AFTER INSERT ON maintenance_record FOR EACH ROW
BEGIN
    DECLARE d DATE DEFAULT NEW.start_date;
    DECLARE v_status VARCHAR(20) DEFAULT IF(NEW.maint_type = 'BREAKDOWN', 'BREAKDOWN', 'MAINTENANCE');
    WHILE d <= NEW.end_date DO
        IF EXISTS (SELECT 1 FROM calendar_date WHERE cal_date = d) THEN
            INSERT INTO bus_availability (cal_date, bus_id, status, reason)
            VALUES (d, NEW.bus_id, v_status, CONCAT('maintenance #', NEW.maintenance_id)) AS n
            ON DUPLICATE KEY UPDATE status = n.status, reason = n.reason;
        END IF;
        SET d = d + INTERVAL 1 DAY;
    END WHILE;
END$$
```

This trigger turns one event row into one availability row per day — a loop inside a trigger. Two syntax points:

- `INSERT … VALUES (…) AS n ON DUPLICATE KEY UPDATE status = n.status` is MySQL 8's **upsert with a row alias**. If `(cal_date, bus_id)` already exists (say the bus was already marked OFF_ROAD), the row is updated instead of failing. The older form `VALUES(status)` is deprecated since MySQL 8.0.20; the alias form replaces it.
- `NEW.maintenance_id` is available in an AFTER INSERT trigger because the auto-increment value has been assigned by then. In a BEFORE INSERT trigger it would still be 0.

Days outside the calendar are skipped, which is why the API inserts any missing calendar days before recording maintenance for the future (D44).

### Non-overlap triggers

```sql
CREATE TRIGGER trg_fare_slab_bi
BEFORE INSERT ON fare_slab FOR EACH ROW
BEGIN
    IF EXISTS (SELECT 1 FROM fare_slab
                WHERE NEW.min_intervals <= COALESCE(max_intervals, 65535)
                  AND COALESCE(NEW.max_intervals, 65535) >= min_intervals) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Fare slab overlaps an existing slab';
    END IF;
END$$
```

Two closed intervals $[a_1, b_1]$ and $[a_2, b_2]$ overlap exactly when $a_1 \le b_2$ and $a_2 \le b_1$. An open-ended slab (`max_intervals IS NULL`) is treated as ending at 65,535, the largest `SMALLINT UNSIGNED`. The time-band trigger uses the half-open version, `NEW.start < end AND NEW.end > start`, because bands are half-open. The update triggers add `fare_slab_id <> OLD.fare_slab_id` so that a row does not conflict with its own previous version.

> [!WARN] Triggers cannot modify their own table
> A MySQL trigger on table T cannot read-modify T in a way that conflicts with the triggering statement (error 1442 "Can't update table … in stored function/trigger because it is already used by statement which invoked this stored function/trigger"). Reading T is allowed in a BEFORE trigger, which is all the overlap checks do. This restriction is one reason why the maintenance trigger writes a *different* table.

## Calling routines from Python

The API calls procedures through `mysql.connector`'s `callproc`, and reads their result sets with `stored_results()`:

```python
cur.execute("SET @app_user_id = %s", (user_id,))
cur.callproc("sp_approve_recommendation", (rec_id, uid))
rows = []
for res in cur.stored_results():
    rows += _rows(res)
```

Chapter 13 shows the full helper and its error handling.

> [!Q] Check your understanding
> 1. What would happen if the exit handler in `sp_approve_recommendation` omitted `RESIGNAL`?
> 2. Why is the PENDING check in `sp_approve_recommendation` safe only because of `FOR UPDATE`?
> 3. Two slabs are [1, 3] and [4, NULL]. Is a new slab [3, 3] rejected? Show the evaluation of the trigger's condition.
> 4. Why does `trg_maintenance_ai` use `ON DUPLICATE KEY UPDATE` instead of a plain INSERT?
> 5. A bus breaks down after a recommendation including it was generated. At which exact statement does approval fail, and what does the administrator see?
