# MongoDB database design {#mongo}

## Database, collections and validation

The database is named by `MONGO_DATABASE` (default **`bmtc_ttmc`**). `db/mongo/init/01_collections.js` creates four collections, each with a `$jsonSchema` validator in **strict / error** mode, so an invalid insert or update is rejected by the server.

| Collection | Documents* | Indexes (from the live server) | Written by |
|---|---|---|---|
| `complaints` | 623 | `tracking_code` **unique**; `{status, created_at:-1}`; `{refs.route_id, created_at:-1}`; `{category}` | loader (synthetic), API (`POST /public/complaints`), API status updates |
| `ml_runs` | 1 per training run | `run_id` **unique**; `{model_version_id}` | `bmtc_ml` after the MySQL commit |
| `optimization_runs` | 1 per recommendation | `run_id` **unique**; `{recommendation_id}`; `{target_date:-1}` | `bmtc_optim` after the MySQL commit |
| `event_logs` | 0 in the verified build | `{at:-1}`; `{event_type, at:-1}` | API `log_event()`: logins, admin actions, complaint events (best effort) |

\*After the pipeline in Section 10. `event_logs` fills only when the API is used.

## The `complaints` collection

| Field | BSON type and rule (validator) | Notes |
|---|---|---|
| `tracking_code` | string, `^CMP-[0-9]{8}-[A-Z0-9]{6}$`, **required**, unique index | date + 6 random characters; retried on collision |
| `kind` / `category` | enum COMPLAINT, FEEDBACK / 9 categories (OVERCROWDING, DELAY, SKIPPED_STOP, STAFF_BEHAVIOUR, BUS_CONDITION, CLEANLINESS, SAFETY, FARE_TICKETING, OTHER), **required** | — |
| `description` | string, 10–2000 characters, **required** | free text |
| `status` | enum OPEN, IN_PROGRESS, RESOLVED, REJECTED, **required** | current state |
| `status_history` | array (≥ 1) of `{status, at, by_user_id?, note?}`, **required** | embedded; grows per change |
| `refs` | object `{route_id, route_no, bus_id, trip_id, stop_id}`, no other keys | references into MySQL |
| `details` | object, free form | category-specific, e.g. `delay_minutes` |
| `contact` | `{name ≤ 80, phone (pattern), email (pattern)}` | optional; never returned publicly |
| `rating` | int 1–5 | optional (feedback) |
| `incident_at`, `created_at`, `updated_at` | date (`created_at` **required**) | — |
| `data_origin` | enum synthetic, user_submitted, **required** | loader replaces only synthetic docs |

```json
{ "tracking_code": "CMP-20260602-OTPUM0", "kind": "COMPLAINT", "category": "DELAY",
  "description": "The bus departed much later than scheduled and we waited a long time at the stop.",
  "status": "RESOLVED", "refs": {"route_id": 5, "route_no": "13", "bus_id": 87, "trip_id": 1519},
  "incident_at": ISODate("2026-06-01T05:57:56"), "details": {"delay_minutes": 11.3},
  "status_history": [ {"status": "OPEN",        "at": ISODate("2026-06-02T09:10:23.685")},
                      {"status": "IN_PROGRESS", "at": ISODate("2026-06-02T13:33:48.315")},
                      {"status": "RESOLVED",    "at": ISODate("2026-06-03T22:40:23.483"), "note": "Synthetic resolution"} ],
  "created_at": ISODate("2026-06-02T09:10:23.685"), "updated_at": ISODate("2026-06-03T22:40:23.483"),
  "data_origin": "synthetic" }
```

This is the first document in the verified database (`_id` omitted). Documents submitted through the API have `data_origin: "user_submitted"`. Their `refs` can hold `route_id` and `route_no`, `bus_id` and `stop_id`, and never a `trip_id`.

**How documents are written and read** (`backend/app/routes/complaints.py`). *Submit*: route number, bus registration and stop are looked up in MySQL first (unknown → 422), then `insert_one`; a `DuplicateKeyError` on the tracking code is retried up to 5 times. *Track (public)*: `find_one({tracking_code})` with a projection (code, kind, category, status, dates, `refs.route_no`, history status and dates); description and contact are never returned. *List (admin)*: filtered `find().sort(created_at:-1).skip().limit()` plus an `aggregate` `$group` by status and category. *Change status (admin)*: OPEN → IN_PROGRESS/RESOLVED/REJECTED, IN_PROGRESS → RESOLVED/REJECTED, as a **conditional** `update_one({tracking_code, status: <old>}, {$set, $push: status_history})`; if another admin changed it first, `modified_count = 0` and the API returns 409 (optimistic concurrency control).

## Why complaints are in MongoDB and not MySQL

- **Variable structure.** Each category carries different `details`. `contact`, `rating`, `refs` and `incident_at` are optional, and `status_history` is a growing list of events. In MySQL this needs a complaint table, a status-history child table and either many nullable columns or an entity-attribute-value table.
- **No transactional coupling.** Complaints never take part in the allocation transaction (D5), so MongoDB's single-document atomicity is enough. The status change and its history entry are one atomic document update.
- **Trade-off.** MongoDB cannot enforce a foreign key into MySQL, so the API checks references before inserting. For the synthetic data, the validator checks that every `refs.trip_id` resolves to a MySQL trip with the same route and bus (it passes).

## Run documents

**`ml_runs`** (required: `run_id` UUID, `algorithm`, `created_at`, `train_window {start, end}`, `metrics`). The verified document also holds `model_version_id`, `hyperparameters`, the 16 `features`, metrics per model (validation, test, by segment, by route, interval), `feature_importances`, `baselines`, `tuning`, `selection_rule` and `splits`. **`optimization_runs`** (required: `run_id`, `recommendation_id`, `target_date`, `created_at`, `solver {name, stage1_status, stage2_status}`, `routes[]` with `bands[] {band_id, direction, expected_load, seat_trips, standee_trips}` and `marginal_benefit_next_bus`), plus `parameters`, `totals` and `what_if`. **`event_logs`**: `{event_type: "a.b" pattern, at, actor {kind: admin|passenger|system, user_id?}, payload}`.
