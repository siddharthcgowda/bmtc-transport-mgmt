# Transactions and concurrency {#transactions}

A system with several administrators, a background optimizer and a stream of passengers has many things happening at once. This chapter explains how the project keeps concurrent activity correct: which operations are atomic, where locks are taken, which races are possible, and how each is closed.

## ACID in this project

| Property | Meaning | Where you see it |
|---|---|---|
| Atomicity | All statements of a transaction take effect, or none | `sp_approve_recommendation` replaces a whole day's allocation or nothing; `db.transaction()` in the API |
| Consistency | Every committed state satisfies the constraints | Keys, FKs, CHECKs and triggers are evaluated inside the transaction; a violation aborts it |
| Isolation | Concurrent transactions do not see each other's partial work | InnoDB REPEATABLE READ plus explicit `FOR UPDATE` locks |
| Durability | A committed transaction survives a crash | InnoDB's redo log (default settings) |

## How the API manages transactions

All API database access goes through `backend/app/db.py`. The pool is created with `autocommit=False`, so every statement runs inside a transaction that must be explicitly committed or rolled back.

```python
@contextmanager
def transaction(user_id: int | None = None):
    """Run several statements atomically: commit on success, roll back on any error."""
    cn = conn()
    cn.commit()                                   # start from a clean state
    cur = cn.cursor()
    try:
        cur.execute("SET @app_user_id = %s", (user_id,))
        yield cur
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    finally:
        try:
            cur.execute("SET @app_user_id = NULL")
        finally:
            cur.close()
```

A route handler uses it with a `with` block:

```python
with db.transaction(uid) as cur:
    ensure_calendar(cur, day, day)
    cur.execute("""INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, assigned_by)
                   VALUES (%s, %s, %s, 'MANUAL', %s) AS n
                   ON DUPLICATE KEY UPDATE route_id = n.route_id, source = 'MANUAL', ...""",
                (day, bus_id, body.route_id, uid))
```

Read the context manager carefully:

- **`cn.commit()` first.** Under REPEATABLE READ, a transaction's consistent snapshot is created by its first read. If earlier `SELECT`s in the same request (for example `day_operated(...)`) had already opened a transaction, the new work would run on that older snapshot. Committing first ends any implicit transaction and starts a fresh one.
- **`SET @app_user_id`** inside the transaction tells the audit triggers who is acting.
- **`yield cur`** hands the cursor to the `with` block. If the block raises — a Python error, a CHECK violation, a trigger `SIGNAL` — control goes to `except`, which rolls back and re-raises so the error handler can produce the right HTTP response.
- **`finally`** clears the session variable even on failure, because the connection goes back to a shared pool.

Procedures that manage their own transaction (approve, reject, swap) are called with `db.call()`, which follows the same commit-first / rollback-on-error / clear-variable pattern but lets the procedure's own `START TRANSACTION … COMMIT` define the boundaries.

Finally, when the request ends, Flask's `teardown_appcontext` hook runs:

```python
@app.teardown_appcontext
def _release(_exc):
    cn = g.pop("mysql", None)
    if cn is not None:
        try:
            cn.rollback()            # never leave an open transaction in the pool
        finally:
            cn.close()               # returns the connection to the pool
```

A read-only request never commits, so this rollback ends its implicit transaction and releases any snapshot before the connection is reused.

> [!KEY] One connection per request, transactions made explicit
> Each request takes one pooled connection on first use (`flask.g`), runs its statements, and returns the connection with nothing open. Writes are grouped with `transaction()` or done by a procedure. This makes "what is atomic?" visible in the code: exactly what is inside a `with db.transaction()` block or a procedure.

## Isolation and locking in InnoDB

InnoDB's default isolation level, **REPEATABLE READ**, gives each transaction a snapshot of the database taken at its first read. Plain `SELECT`s read from the snapshot without locking (**consistent non-locking reads**, implemented with multi-version concurrency control). This is why readers never block writers: the dashboard can aggregate while an approval runs.

But snapshots have a famous weakness: **check-then-act races**. Two transactions read the same snapshot value, both decide the action is allowed, and both act. The cure is a **locking read**:

- `SELECT … FOR UPDATE` reads the *latest committed* version and takes an exclusive lock on the rows it reads (and, for range conditions, the gaps between them). Another transaction that tries to lock the same rows waits until the first commits or rolls back.
- Writes (`UPDATE`, `DELETE`, `INSERT` into a unique index) take exclusive locks automatically.

## The races, and how each is closed

### Race 1: two administrators approve the same recommendation

Without locking:

| Time | Admin A | Admin B |
|---|---|---|
| t1 | reads status = PENDING | |
| t2 | | reads status = PENDING |
| t3 | replaces allocation, sets APPROVED, commits | |
| t4 | | replaces allocation again, sets APPROVED, commits |

The outcome would be harmless here (same lines) but the audit trail would show a duplicate replacement — and with *different* recommendations it would be wrong. `sp_approve_recommendation` begins with `SELECT … FOR UPDATE` on the recommendation row. B's locking read blocks at t2 until A commits, then sees status APPROVED and fails with "Only PENDING recommendations can be approved".

### Race 2: two administrators approve different recommendations for the same day

Recommendations 41 and 42 are both PENDING for 1 December. A locks row 41, B locks row 42 — different rows, so neither blocks the other at the first statement. Then:

- A's "supersede others" UPDATE needs to lock row 42 (held by B) — A waits.
- B's "supersede others" UPDATE needs to lock row 41 (held by A) — B waits.

This is a **deadlock**. InnoDB detects it immediately, chooses one transaction as the victim and rolls it back with error 1213. The procedure's exit handler re-raises the error, the API returns a 500-class database error for that request, and the administrator retries — at which point their recommendation has been superseded and the retry fails cleanly. If the timing is different (A finishes before B starts), B finds its recommendation SUPERSEDED and fails the PENDING check. Either way, **exactly one** recommendation for the day is APPROVED, and the schema guarantees it independently: the UNIQUE index on `approved_marker` would reject a second APPROVED row for the same date no matter what the procedure did.

> [!NOTE] Defence in depth
> The `FOR UPDATE` lock prevents the race in the procedure; the generated-column UNIQUE index makes the invariant hold even if some future code path forgot the lock. The test `test_second_session_cannot_approve_superseded_recommendation` exercises two sessions approving competing recommendations one after the other and asserts that exactly one APPROVED row remains.

### Race 3: an allocation is edited while a recommendation is generated

Generating a recommendation reads the current allocation (the status quo for Stage 2), solves for a few seconds, and writes recommendation rows. If an administrator changes the allocation meanwhile, the recommendation's "changes versus current" count may be slightly out of date. This is acceptable — the recommendation is a proposal, and approval revalidates every row — but the generator must never *write* the allocation. The service computes a checksum before and after:

```python
def allocation_checksum() -> tuple:
    row = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(CRC32(CONCAT_WS(',', cal_date, bus_id, route_id, source))), 0) AS h "
                 "FROM daily_allocation")
    return int(row["n"]), int(row["h"])
```

The sum of row CRCs is order-independent, so it does not depend on how rows are scanned. If it differs after generation, the request fails loudly with `RuntimeError("daily_allocation changed during recommendation generation")`. In a system with concurrent administrators this check could in principle fire because *someone else* edited an allocation; the project accepts that, because it prefers a false alarm to any chance that the optimizer wrote the official allocation (D26).

### Race 4: a bus breaks down between generation and approval

Not a race between transactions, but between *time* and a decision. A recommendation generated at 18:00 includes bus 120; at 19:00 a breakdown is recorded; at 20:00 the administrator approves. The approval's `INSERT … SELECT` fires `trg_daily_allocation_bi` for bus 120, `fn_allocation_error` finds the BREAKDOWN row, the trigger signals, and the whole approval rolls back with the message "Bus 120 is unavailable on 2026-12-01 (BREAKDOWN)". The frontend shows the message and flags the line; the administrator edits it (moving another bus in) and approves again. Re-validation at write time makes stale recommendations harmless.

### Race 5: two administrators change a complaint's status

Complaints live in MongoDB, which has no `FOR UPDATE` here. The API uses an **optimistic concurrency** technique: a *conditional update* that includes the expected current state in the filter.

```python
doc = col.find_one({"tracking_code": code}, {"status": 1})          # e.g. OPEN
if body.status not in TRANSITIONS[doc["status"]]:
    raise ApiError(409, "invalid_transition", ...)
res = col.update_one({"tracking_code": code, "status": doc["status"]},   # only if still OPEN
                     {"$set": {"status": body.status, "updated_at": now},
                      "$push": {"status_history": entry}})
if res.modified_count != 1:
    raise ApiError(409, "conflict", "The complaint was updated by someone else; reload and retry")
```

A single-document update in MongoDB is atomic. If admin B changed the status after A read it, A's filter no longer matches, nothing is modified, and A gets a 409 asking them to reload. No lock is held while a human thinks.

> [!KEY] Pessimistic vs optimistic concurrency
> **Pessimistic**: lock first, then check and act (`SELECT … FOR UPDATE` in the approval procedure). Best for short operations inside the database. **Optimistic**: act only if the state is still what you read, and detect conflicts (the complaint update). Best when conflicts are rare and the "think time" is long. The project uses each where it fits.

### Race 6: the day operates while an approval runs

`trip` references `daily_allocation` with a composite foreign key. Inserting a trip takes a shared lock on the referenced allocation row; deleting that row in an approval needs an exclusive lock. Whichever comes first wins: if trips are being recorded for the day, the approval's DELETE waits and then fails with error 1451 (the trip exists); if the approval commits first, the trips must reference the new allocation. Referential integrity, enforced with locks by InnoDB, decides — no application code is involved. Since decision D43 the API also checks `day_operated()` before calling the procedure, to give the specific message "Trips have already operated on …; its allocation can no longer be replaced". That check is advisory; the foreign key is the guarantee.

## Atomicity of bulk loading

The data generator loads 616,914 trips and 7.65 million ticket rows with `LOAD DATA LOCAL INFILE`, **with all triggers active**. The loader (`datagen/bmtc_datagen/load.py`) first empties every operational table (with `FOREIGN_KEY_CHECKS = 0` only for the `TRUNCATE`s), then loads the CSV files in foreign-key order — calendar, time bands, stops, depot, routes, patterns, compatibility, timetable, buses, staff, maintenance, allocations, trips, tickets — so every row's parent already exists. After each file it checks `SHOW WARNINGS` and compares the loaded row count with the generator's manifest, and commits. A single `LOAD DATA` statement on InnoDB is atomic: if one row violates a constraint or a trigger signals, the whole file is rejected.

Two tables are never loaded from files at all: `bus_availability` is filled by the maintenance trigger as `maintenance_record` loads, and `allocation_history` by the audit triggers as `daily_allocation` loads. The database itself re-derives and re-checks the generated data. Finally the loader calls `sp_refresh_daily_demand` and `sp_refresh_route_profiles` for the whole period.

## Summary of guarantees

| Guarantee | Enforced by |
|---|---|
| An approval replaces the whole day or nothing | One transaction in `sp_approve_recommendation`, EXIT HANDLER with ROLLBACK |
| No double approval of one recommendation | `SELECT … FOR UPDATE` + PENDING check |
| At most one approved recommendation per day | UNIQUE on `approved_marker` |
| Approved allocations use only valid buses at approval time | BEFORE INSERT trigger with `fn_allocation_error` |
| Operated days are never re-allocated | Composite FK `trip → daily_allocation` (RESTRICT) |
| Every allocation change is audited, and audit rows match committed changes | AFTER triggers in the same transaction |
| The optimizer never writes the allocation | Code structure + checksum + static test |
| Concurrent complaint updates do not overwrite each other | Conditional `update_one` |

> [!Q] Check your understanding
> 1. Why does `transaction()` call `cn.commit()` *before* doing any work?
> 2. In Race 2, which mechanism would still prevent two approved recommendations if the procedure had no `FOR UPDATE`?
> 3. Why is the optimistic approach better than a lock for complaint updates?
> 4. A test approves recommendation A for a day, then approves recommendation B for the same day. What are the final statuses of A and B?
