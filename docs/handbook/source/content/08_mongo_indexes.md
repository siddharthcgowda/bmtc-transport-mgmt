# MongoDB and indexing {#mongo}

## Why a document store, again

Chapter 3 gave the rule: MongoDB holds self-contained documents that are written once (or appended to) and read whole. The four collections fit that rule:

| Collection | One document is… | Written by | Read by |
|---|---|---|---|
| `complaints` | a passenger complaint or feedback with its status history | API (passengers), generator (623 synthetic) | API (tracking page, admin list) |
| `ml_runs` | one training run: metrics of every model, per route and segment, tuning grid, feature importances | `bmtc_ml train` | API (models page), optimizer (deployed model) |
| `optimization_runs` | the explanation of one recommendation: per route/band loads, capacities, marginal benefits, a what-if | optimizer | API (recommendation detail page) |
| `event_logs` | one audit event (login, approval, complaint status change…) | API | administrators (via database tools) |

## Validation with $jsonSchema

A schemaless store accepts anything — including typos. MongoDB lets you attach a **validator** to a collection; with `validationLevel: "strict"` and `validationAction: "error"`, every insert and update must satisfy it. The project defines validators in `db/mongo/init/01_collections.js`, which the MongoDB container runs on first start:

```js
function ensure(name, schema) {
  const opts = { validator: { $jsonSchema: schema }, validationLevel: "strict", validationAction: "error" };
  if (target.getCollectionNames().includes(name)) {
    target.runCommand(Object.assign({ collMod: name }, opts));   // update the validator
  } else {
    target.createCollection(name, opts);
  }
}
```

The `ensure` helper makes the script **idempotent**: on an existing database it updates the validator with `collMod` instead of failing.

The complaints validator, abridged:

```js
ensure("complaints", {
  bsonType: "object",
  required: ["tracking_code", "kind", "category", "description", "status", "status_history",
             "created_at", "data_origin"],
  properties: {
    tracking_code: { bsonType: "string", pattern: "^CMP-[0-9]{8}-[A-Z0-9]{6}$" },
    kind:          { enum: ["COMPLAINT", "FEEDBACK"] },
    category:      { enum: ["OVERCROWDING", "DELAY", "SKIPPED_STOP", "STAFF_BEHAVIOUR", "BUS_CONDITION",
                            "CLEANLINESS", "SAFETY", "FARE_TICKETING", "OTHER"] },
    description:   { bsonType: "string", minLength: 10, maxLength: 2000 },
    rating:        { bsonType: "int", minimum: 1, maximum: 5 },
    status:        { enum: ["OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED"] },
    refs: { bsonType: "object", additionalProperties: false,
            properties: { route_id: { bsonType: "int", minimum: 1 }, route_no: { bsonType: "string" },
                          bus_id: { bsonType: "int", minimum: 1 }, trip_id: { bsonType: ["int", "long"] },
                          stop_id: { bsonType: "int", minimum: 1 } } },
    contact: { bsonType: "object", additionalProperties: false,
               properties: { name: {...}, phone: { pattern: "^[0-9+ -]{7,20}$" },
                             email: { pattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$" } } },
    status_history: { bsonType: "array", minItems: 1,
                      items: { bsonType: "object", required: ["status", "at"], ... } },
    created_at:  { bsonType: "date" },
    data_origin: { enum: ["synthetic", "user_submitted"] }
  }
});
```

Points to notice:

- **Validation is layered.** The API validates requests with pydantic (Chapter 13) and the same regular expressions; MongoDB validates again. A bug in the API or a direct insert by another tool still cannot store an invalid document.
- **`additionalProperties: false` on sub-objects** (`refs`, `contact`) rejects unknown keys where the shape is fixed, while the top level stays open (`additionalProperties: true`) for category-specific `details`.
- **`data_origin`** separates the 623 synthetic complaints from real submissions made through the application — the same honesty principle as provenance labels in MySQL.
- **Dates are BSON dates**, not strings, so they sort and compare correctly; the API creates them as timezone-aware Python datetimes.

## Cross-store references

A complaint can reference a route, bus or stop by its MySQL id. MongoDB cannot enforce a foreign key into MySQL, so the API checks each reference before inserting:

```python
if body.route_no:
    r = db.one("SELECT route_id, route_no FROM route WHERE route_no = %s", (body.route_no,))
    if not r:
        raise ApiError(422, "invalid_reference", "Unknown route number")
    refs.update(route_id=int(r["route_id"]), route_no=r["route_no"])
```

It also **denormalises** `route_no` into the document. That is deliberate: the complaint should still display the route number it was filed against even if the route were later renamed, and listing complaints by route then needs no cross-database join.

> [!WARN] No referential integrity across databases
> A check at insert time is not a foreign key: if a route were deleted later, the complaint would keep a dangling `route_id`. The project accepts this because reference data is not deleted in normal operation, and documents it as a limitation.

## The complaint lifecycle

@fig states_complaint.png | Complaint status transitions. RESOLVED and REJECTED are final. | 0.8

The allowed transitions are a small state machine in the API:

```python
TRANSITIONS = {"OPEN": {"IN_PROGRESS", "RESOLVED", "REJECTED"}, "IN_PROGRESS": {"RESOLVED", "REJECTED"},
               "RESOLVED": set(), "REJECTED": set()}
```

Each change appends `{status, at, by_user_id, note}` to `status_history` with `$push`, so the history is embedded in the document and the current `status` is denormalised at the top level for indexing. The tracking code `CMP-YYYYMMDD-XXXXXX` uses six characters from a 36-character alphabet drawn with Python's `secrets` module (a cryptographically secure generator): $36^6 \approx 2.2$ billion codes per day, so a tracking code cannot be guessed, and the unique index catches the astronomically rare collision (the API retries up to five times).

The public tracking endpoint uses a **projection** that returns only safe fields — never the description or contact details:

```python
PUBLIC_FIELDS = {"_id": 0, "tracking_code": 1, "kind": 1, "category": 1, "status": 1, "created_at": 1,
                 "updated_at": 1, "refs.route_no": 1, "status_history.status": 1, "status_history.at": 1}
```

## The run documents

An `ml_runs` document (abridged) looks like this:

```json
{
  "run_id": "9c0e…",                       // links to model_version.mongo_run_id
  "model_version_id": 3,                    // the deployed (selected) model
  "algorithm": "RandomForestRegressor",
  "created_at": ISODate("…"),
  "train_window": {"start": ISODate("2026-07-01"), "end": ISODate("2026-10-31")},
  "hyperparameters": {"random_forest": {"max_features": 0.5, "min_samples_leaf": 5, "n_estimators": 400}, …},
  "features": ["route_id", "service_code", …],
  "metrics": {"random_forest": {"validation": {"mae": 626.1, …}, "test": {…},
                                "test_by_route": [ … 20 entries … ], "test_by_segment": [ … ],
                                "interval": {"rel_lower": -0.100, "rel_upper": 0.115}}, …},
  "feature_importances": [{"feature": "same_weekday_mean_4w", "importance": 3255.6}, …],
  "tuning": {"random_forest": [ … 6 trials … ], "gradient_boosting": [ … 4 trials … ]},
  "selection_rule": "lowest validation MAE among learned models"
}
```

This nested structure is exactly what would need many relational tables. The optimizer finds the **deployed model** by reading the most recent `ml_runs` document (`sort created_at descending, limit 1`), and the Models page renders the whole document.

An `optimization_runs` document stores, per route, the predicted demand, minimum buses, current and recommended buses, per band and direction the expected load, seat capacity and expected standees, the marginal benefit of one more bus, and a what-if at the forecast's upper bound. Chapter 12 shows how it is produced and Chapter 14 how it is displayed.

## Indexes in MongoDB

```js
target.complaints.createIndex({ tracking_code: 1 }, { unique: true });
target.complaints.createIndex({ status: 1, created_at: -1 });
target.complaints.createIndex({ "refs.route_id": 1, created_at: -1 });
target.complaints.createIndex({ category: 1 });
target.ml_runs.createIndex({ run_id: 1 }, { unique: true });
target.ml_runs.createIndex({ model_version_id: 1 });
target.optimization_runs.createIndex({ run_id: 1 }, { unique: true });
target.optimization_runs.createIndex({ recommendation_id: 1 });
target.optimization_runs.createIndex({ target_date: -1 });
target.event_logs.createIndex({ at: -1 });
target.event_logs.createIndex({ event_type: 1, at: -1 });
```

`{status: 1, created_at: -1}` is a **compound index** that serves the admin query "complaints with status X, newest first" without an in-memory sort: MongoDB walks the index for `status = X` and reads entries already in `created_at` descending order. The unique indexes on `tracking_code` and `run_id` play the role of primary keys.

## Indexes in MySQL

Every primary key in InnoDB is a **clustered index**: the table's rows are stored in the B+-tree of the primary key, in key order. Secondary indexes store the indexed columns plus the primary key, and a lookup through a secondary index then fetches the row from the clustered index. Three consequences guide the schema:

1. **Choose the primary key for the most common access path.** `daily_allocation`'s key `(cal_date, bus_id)` clusters each day's allocation together: "the allocation on 1 December" reads one contiguous range. `trip`'s key is a surrogate, so the three secondary indexes provide the date/route/bus access paths.
2. **The leftmost-prefix rule.** A composite index `(a, b, c)` can serve conditions on `a`, on `a, b`, or on `a, b, c`, but not on `b` alone. `ix_trip_route_date (route_id, cal_date, direction)` serves "this route over a date range" and "this route, these dates, this direction"; `ix_trip_date_route (cal_date, route_id)` serves "all routes on these dates", the access path of the daily refresh.
3. **Covering indexes.** If an index contains every column a query needs, MySQL answers from the index alone (EXPLAIN shows "Using index"). The secondary index `ix_ba_bus (bus_id, cal_date)` on `bus_availability` covers "days this bus was unavailable", because the primary key columns are included implicitly.

| Table | Index | Serves |
|---|---|---|
| `trip` | PK `trip_id` | ticket summary FK, single-trip lookup |
| `trip` | `ix_trip_date_route (cal_date, route_id)` | daily refresh, dashboard, profile window |
| `trip` | `ix_trip_bus_date (bus_id, cal_date)` | "what did this bus do", FK to allocation |
| `trip` | `ix_trip_route_date (route_id, cal_date, direction)` | route crowding pages, backtests |
| `daily_allocation` | PK `(cal_date, bus_id)` | a day's allocation; one route per bus |
| `daily_allocation` | `ix_da_route (cal_date, route_id)` | buses per route per day |
| `daily_route_demand` | PK `(route_id, cal_date)`, `ix_drd_date (cal_date)` | ML history per route; dashboard per day |
| `bus_availability` | PK `(cal_date, bus_id)`, `ix_ba_bus (bus_id, cal_date)` | availability on a day; a bus's history |
| `demand_prediction` | PK `(route_id, cal_date, model_version_id)`, `ix_dp_date (cal_date)` | predictions for a date (optimizer) |
| `allocation_recommendation` | `ix_ar_date_status (target_date, status)` | "pending recommendations for this date" |
| `route_stop` | `ix_route_stop_stop (stop_id)` | routes through a stop (search) |
| `stop` | `ix_stop_name (stop_name)` | search by name (autocomplete) |

> [!TIP] Seeing the plan
> Prefix any query with `EXPLAIN` (or `EXPLAIN ANALYZE` in MySQL 8 for actual timings) to see which index is used. For example, `EXPLAIN SELECT * FROM trip WHERE cal_date = '2026-08-01' AND route_id = 3;` should show `key: ix_trip_date_route` and a small `rows` estimate. Try it in the MySQL shell described in Chapter 17.

> [!Q] Check your understanding
> 1. Why is `route_no` copied into a complaint's `refs` even though `route_id` is there too?
> 2. Which index serves "complaints for route 3, newest first"? Which serves "all OPEN complaints"?
> 3. Can `ix_trip_route_date (route_id, cal_date, direction)` serve `WHERE cal_date = '2026-08-01'` alone? Why not?
