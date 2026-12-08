# Constraints, integrity and validation {#integrity}

## Mechanisms at a glance (counted on the live schema)

**Generated-column UNIQUE trick.** `approved_marker = IF(status = 'APPROVED', target_date, NULL)` with `UNIQUE (approved_marker)`. A unique index admits many NULLs but each date only once, so there can be **at most one APPROVED recommendation per date**, even if the application forgot to lock.

**Availability by exception.** `bus_availability` stores only non-available bus-days: 1,990 rows instead of 237 × 183 = 43,371. Readers use `NOT EXISTS` or `LEFT JOIN … COALESCE(status, 'AVAILABLE')`. The enum values `AVAILABLE` and `OFF_ROAD` are allowed but no code path in the repository writes them.

| {w:20,13,67} Mechanism | Count | Examples and purpose |
|---|---|---|
| PRIMARY KEY / FOREIGN KEY | 27 / 43 | Composite natural keys encode rules (`(cal_date, bus_id)`); 6 FKs CASCADE, the rest RESTRICT; one composite FK (`fk_trip_allocation`) |
| UNIQUE / CHECK | 15 / 38 | Natural keys, `uq_rs_stop_once`, two on generated columns; ranges, `seating < rated < crush`, state rules (`ck_ar_review`, `ck_da_source`), bcrypt format |
| NOT NULL / ENUM | 154 of 205 / 23 columns | NULL only for optional facts; direction, status, role, fare category, provenance… |
| Secondary indexes | 40 | e.g. `ix_trip_route_date (route_id, cal_date, direction)`, plus InnoDB-created FK indexes (e.g. `fk_trip_driver`) |
| Triggers | 17 | Allocation validation (2) and audit (3), append-only history (2), PENDING-only lines (3), maintenance → availability (1), no overlapping bands (2) or slabs (2), trip crew (2) |
| Views / functions / procedures | 7 / 4 / 11 | Read models; `fn_allocation_error` and fare functions; transactional procedures |

## The approval transaction (ACID in one procedure)

**ACID.** *Atomicity*: any error (unavailable bus, operated day, CHECK failure) reaches the EXIT HANDLER, which rolls back and re-signals, so the old allocation stays intact. *Consistency*: triggers re-validate every bus at approval time. *Isolation*: InnoDB REPEATABLE READ plus `FOR UPDATE`, with the `approved_marker` UNIQUE as a backstop. *Durability*: the InnoDB redo log. `sp_reject_recommendation` and `sp_swap_buses` follow the same pattern.

```sql
CREATE PROCEDURE sp_approve_recommendation(IN p_rec INT UNSIGNED, IN p_admin INT UNSIGNED) ...
  DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET @app_user_id = NULL; RESIGNAL; END;
  START TRANSACTION;
  SELECT target_date, status INTO v_date, v_status FROM allocation_recommendation
   WHERE recommendation_id = p_rec FOR UPDATE;                      -- lock: no double approval
  -- SIGNAL unless: exists, PENDING, approver is an active ADMIN, has lines
  SET @app_user_id = p_admin;                                        -- audit identity for triggers
  UPDATE allocation_recommendation SET status = 'SUPERSEDED'
   WHERE target_date = v_date AND recommendation_id <> p_rec AND status IN ('PENDING','APPROVED');
  DELETE FROM daily_allocation WHERE cal_date = v_date;              -- 1451 if trips already operated
  INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, recommendation_id, assigned_by)
  SELECT v_date, bus_id, route_id, 'RECOMMENDATION', p_rec, p_admin
    FROM recommendation_line WHERE recommendation_id = p_rec;       -- every row re-checked by trigger
  UPDATE allocation_recommendation SET status = 'APPROVED', reviewed_by = p_admin, reviewed_at = NOW()
   WHERE recommendation_id = p_rec;
  COMMIT;
```

## Rules verified at runtime (executed on the loaded database, then rolled back)

| Statement attempted | Database response |
|---|---|
| Allocate bus 30 on 2026-06-01 (scheduled maintenance) | `1644 Bus 30 is unavailable on 2026-06-01 (MAINTENANCE)` |
| Delete an allocation of 2026-06-01 (trips exist) | `1451 … CONSTRAINT fk_trip_allocation …` |
| Insert a trip on a route the bus was not allocated to | `1452 … CONSTRAINT fk_trip_allocation …` |
| Insert a trip whose driver is a conductor | `1644 driver_id must reference an active DRIVER` |
| `UPDATE allocation_history …` | `1644 allocation_history is append-only` |
| Bus type with seating 50 > rated 40 | `3819 Check constraint 'ck_bt_rated' is violated` |
| Mark a second stop as TTMC | `1062 Duplicate entry '1' for key 'stop.uq_stop_single_ttmc'` |
| APPROVED recommendation without reviewer | `3819 Check constraint 'ck_ar_review' is violated` |
| Fare for a reversed journey on route 1 | `1644 Destination must come after the boarding stop in this direction`. The forward journey from stop 2 to stop 10 (8 intervals) returns ₹20.00 |

## Validation pipeline

1. **During the load.** The defaults must match, every `LOAD DATA` warning is fatal, each row count must equal the manifest, and all triggers and FKs are active.
2. **`bmtc_datagen validate`: 39 checks, all passing in the verified build.** 15 row counts; passenger conservation (35,870,891 boarded = generated); realised/expected demand 1.0002; no over-crush trips and max_onboard ≤ 80; trip time and load consistency; ticket reconciliation, revenue rule and Shakti only on Ordinary; `v_allocation_conflicts` empty; every route served every day (3,660 route-days) with minimum service; no driver on two buses a day and no trips by unavailable buses; weekend/weekday ratios per profile (IT corridor 0.514 observed vs 0.511 configured); peak trips with standees 18.0 % vs 0.8 % midday/late; route crowding 2.1–14.9 %; profile shares sum to 1 and 0 < α ≤ 1; 623 complaints whose references resolve to MySQL trips.
3. **Automated tests**, re-run for this document and passing: **141 database tests** (`db/tests`, on a separate `bmtc_test` database: constraints, fares, triggers, procedures, views, transactions including atomic approval, rollback on breakdown or operated day and concurrent approval, MongoDB validators, defaults) and **14 generator tests** (determinism, conservation, schedule).
4. **Application level.** pydantic models with `extra="forbid"`, lengths, ranges and enums mirroring the DB; MySQL reference checks before MongoDB inserts; explicit 409 messages for operated days (D43).
