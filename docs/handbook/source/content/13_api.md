@part Part V | The application | The Flask API; The React frontend; Security

# The Flask API {#api}

The API is the only way the outside world touches the databases. The passenger website and the administrator console both call it, and nothing else may write to MySQL or MongoDB except the offline tools (generator, trainer, optimizer CLI) run by an operator. This chapter reads the backend package file by file: how a request travels through it, how it talks to the databases, how it authenticates administrators, how it validates input and reports errors, and what each of its 43 endpoints does.

## The package at a glance

```text
backend/app/
  __init__.py        create_app(): config, CORS, error handlers, db, auth, blueprints, /api/health, security headers
  config.py          environment → settings; refuses weak secrets outside development/testing
  db.py              MySQL pool + MongoDB client; query/one/call/transaction/log_event
  auth.py            bcrypt login, JWT cookie, rate limiting, @admin_required
  errors.py          ApiError and the uniform JSON error body; MySQL error-number mapping
  schemas.py         pydantic request models (Strict: unknown fields rejected)
  routes/public.py   passenger read endpoints (routes, stops, timetable, crowding, search, fare)
  routes/complaints.py  passenger submit/track; admin list/view/update
  routes/admin.py    dashboard, fleet, allocations, history, demand, crowding, buses, maintenance, policy, fares
  routes/ml.py       model registry, latest run, forecasts
  routes/recommendations.py  generate, list, view, edit, approve, reject
  services/recommendations.py  the bridge to the optimizer package, with the allocation checksum
```

About 1,480 lines in total. The size is deliberate: the database does the heavy rule-checking (Chapter 6), the optimizer and the ML package are imported as libraries, and the API is a thin, carefully guarded layer in between.

> [!KEY] The API's job
> Translate HTTP into parameterised SQL and Mongo calls, decide *who* may do *what*, validate the *shape* of input, and translate database rule violations back into helpful HTTP errors. It does **not** re-implement business rules that the database already enforces — it only adds friendlier early checks in a few places.

## The application factory

Flask applications are usually built by a function called an **application factory**, rather than created at import time. The factory makes it possible to create several independent applications with different settings — the test suite creates one per test session against the `bmtc_api_test` database.

```python
def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.json_provider_class = JSONProvider
    app.json = JSONProvider(app)
    app.config.update(config.load(overrides))
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}}, supports_credentials=True)
    errors.register(app)
    db.init(app)
    auth.init(app)
    from .routes import admin, complaints, ml, public, recommendations
    for bp in (auth.bp, public.bp, complaints.bp, admin.bp, ml.bp, recommendations.bp):
        app.register_blueprint(bp)
    ...
```

Step by step:

1. **JSON provider.** A custom provider serialises `date` and `datetime` as ISO-8601 strings and `Decimal` (MySQL `DECIMAL` columns) as plain numbers, and keeps keys in the order the code wrote them (`sort_keys = False`).
2. **Configuration** comes from `config.load()` (below), optionally overridden by the caller (tests).
3. **CORS** (Cross-Origin Resource Sharing) allows the browser to call `/api/*` from the listed origins *with credentials*. In development the Vite dev server proxies `/api` to Flask, so requests are same-origin anyway; the CORS list matters only if the frontend is served from another origin.
4. **Error handlers** are registered before anything can fail.
5. **Database connections** are prepared: a MySQL connection pool and a MongoDB client.
6. **Authentication** (the JWT manager) is initialised.
7. **Blueprints** — Flask's unit of grouping routes under a URL prefix — are registered.

Two small additions complete the factory. `/api/health` runs `SELECT 1` on MySQL and `ping` on MongoDB, so a monitoring check fails if either store is down. An `after_request` hook adds four security headers to every response:

| Header | Effect |
|---|---|
| `X-Content-Type-Options: nosniff` | The browser must trust the declared content type and never "sniff" JSON as HTML or script |
| `X-Frame-Options: DENY` | No page may embed the API in a frame (clickjacking defence) |
| `Referrer-Policy: no-referrer` | URLs (which may contain tracking codes) are not leaked to other sites |
| `Cache-Control: no-store` | Admin data is never kept in shared or browser caches |

The factory also appends the `ml`, `optim` and `datagen` directories to `sys.path`, so the recommendation service can `import bmtc_optim` and `bmtc_ml` as ordinary packages.

## Configuration

`config.load()` reads a `.env` file at the repository root (never committed; `.env.example` is) and lets real environment variables override it. The important settings:

| Setting | Value | Why |
|---|---|---|
| `JWT_TOKEN_LOCATION` | `["cookies"]` | The token travels in a cookie, never in JavaScript-readable storage |
| `JWT_COOKIE_SAMESITE` | `Lax` | Cookies are not sent on cross-site POSTs |
| `JWT_COOKIE_CSRF_PROTECT` | `True` | Mutating requests must carry the CSRF header (double submit) |
| `JWT_ACCESS_TOKEN_EXPIRES` | 8 hours | One working shift; then log in again |
| `JWT_ACCESS_COOKIE_PATH` | `/api/` | The browser sends the cookie only to API paths |
| `JWT_COOKIE_SECURE` | from env, default false | Must be true behind HTTPS in production |
| `MAX_CONTENT_LENGTH` | 64 KiB | Bodies are small JSON; anything larger is refused with 413 |
| `LOGIN_MAX_ATTEMPTS` / `WINDOW` | 5 per 300 s | Brute-force throttling |
| `MYSQL_POOL_SIZE` | 8 | Concurrent DB connections per process |

The last lines are a **fail-safe default**:

```python
if cfg["ENV"] not in ("development", "testing"):
    for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
        if cfg[key] in PLACEHOLDERS or len(cfg[key]) < 32:
            raise RuntimeError(f"{key} must be set to a random value of at least 32 characters")
```

`FLASK_ENV` defaults to `production`. If someone deploys without setting secrets — or leaves the placeholder `replace_with_random_hex` from `.env.example` — the application refuses to start instead of signing tokens with a guessable key.

## The database layer: `db.py`

Every SQL statement in the API passes through five helper functions. Learning them is learning how the API talks to MySQL.

### The pool and the per-request connection

Opening a MySQL connection costs a TCP handshake, authentication and session setup — milliseconds that add up. A **connection pool** opens a fixed number of connections once and lends them out:

```python
app.extensions["mysql_pool"] = mysql.connector.pooling.MySQLConnectionPool(
    pool_name=f"bmtc_{id(app)}", pool_size=app.config["MYSQL_POOL_SIZE"], pool_reset_session=True,
    host=..., database=..., autocommit=False, charset="utf8mb4",
    collation="utf8mb4_0900_ai_ci", time_zone="+05:30")
```

Note the session settings: `autocommit=False` (every statement is inside a transaction that must be ended explicitly), `utf8mb4` (full Unicode, so any stop name or complaint text round-trips), and `time_zone="+05:30"` so `NOW()` is Indian Standard Time in triggers and defaults. `pool_reset_session=True` clears session state — including user variables like `@app_user_id` — when a connection is returned.

```python
def conn():
    if "mysql" not in g:
        g.mysql = current_app.extensions["mysql_pool"].get_connection()
    return g.mysql
```

`flask.g` is a per-request namespace. The first helper call in a request borrows a connection; later calls in the same request reuse it. The `teardown_appcontext` hook (shown in Chapter 7) rolls back and returns it when the request ends.

### Reading: `query` and `one`

```python
def query(sql: str, params: tuple | dict = ()) -> list[dict]:
    cur = conn().cursor()
    try:
        cur.execute(sql, params)
        return _rows(cur)
    finally:
        cur.close()
```

Two things to notice.

- **Parameters are always separate from SQL.** The driver sends values as data, not as part of the SQL text, so a stop name like `'; DROP TABLE bus; --` is just a string that matches nothing. There is no string formatting of user input into SQL anywhere in the API (the one f-string in `update_policy` interpolates *column names taken from the pydantic model*, never client text).
- **`_rows` converts types for JSON.** `DECIMAL` → float, `DATE`/`DATETIME` → ISO string, `TIME` (which the driver returns as `timedelta`) → `"HH:MM:SS"`, bytes → str. Each row becomes a dictionary keyed by column name.

`one()` is `query()` returning the first row or `None`.

### Writing: `transaction` and `call`

These two were dissected in Chapter 7. To recap: both commit first (to discard any snapshot left by earlier reads), set `@app_user_id` so audit triggers know the acting administrator, commit on success, roll back and re-raise on failure, and always clear the variable. `transaction()` is a context manager for several statements the API writes itself; `call()` runs a stored procedure and collects its result sets with `cursor.stored_results()`.

### Event logging

```python
def log_event(event_type, actor_kind, user_id=None, payload=None) -> None:
    doc = {"event_type": event_type, "at": datetime.now().astimezone(),
           "actor": {"kind": actor_kind, **({"user_id": int(user_id)} if user_id is not None else {})},
           "payload": payload or {}}
    try:
        mongo().event_logs.insert_one(doc)
    except Exception:
        current_app.logger.warning("could not write event log %s", event_type)
```

Every meaningful action — login, failed login, allocation change, recommendation approval, complaint submission — appends a document to MongoDB `event_logs`. It is called **after** the MySQL transaction has committed, and failures are swallowed with a warning. This is the "MySQL first, Mongo second, best effort" ordering from decision D5: the event log is an operational record, and losing one entry must never undo or block a real business change. The authoritative audit trail of allocations is `allocation_history`, written by triggers *inside* the MySQL transaction.

> [!WARN] Two stores, no distributed transaction
> There is no two-phase commit between MySQL and MongoDB. If the process crashed between the MySQL commit and the Mongo insert, the change would stand and the event would be missing. The design accepts this because the event log is not a source of truth. The opposite order (Mongo first) would be worse: an event describing a change that then rolled back.

## Errors: one format for everything

Every error response, whatever its cause, has the same body:

```json
{"error": {"code": "rule_violation", "message": "Bus 120 is unavailable on 2026-12-01 (BREAKDOWN)", "details": null}}
```

The frontend therefore needs exactly one error parser. `errors.register()` installs five handlers, from most to least specific:

| Exception | Status | Code |
|---|---|---|
| `ApiError` (raised by route code) | as given | as given |
| `pydantic.ValidationError` | 422 | `validation_error`, with `details` = list of `{field, message}` |
| `mysql.connector.Error` | mapped (below) | mapped |
| Werkzeug `HTTPException` (404 for unknown URLs, 405, 413…) | its code | e.g. `not_found`, `request_entity_too_large` |
| any other `Exception` | 500 | `server_error` (logged with traceback, no internals in the body) |

The MySQL mapping is where the database's rules become user-facing messages:

| MySQL errno | Meaning | HTTP | Code | Message sent |
|---|---|---|---|---|
| 1644 | `SIGNAL SQLSTATE '45000'` from a trigger or procedure | 409 | `rule_violation` | **the trigger's own message** |
| 1062 | duplicate key | 409 | `duplicate` | generic |
| 1452 | child row references a missing parent | 422 | `invalid_reference` | generic |
| 1451 | parent row still referenced (e.g. trips exist) | 409 | `in_use` | generic |
| 3819 | CHECK constraint violated | 422 | `constraint_violation` | generic |
| anything else | — | 500 | `database_error` | generic, logged |

Only error 1644 passes the database's text through, because those messages were *written for users* ("Bus 120 is unavailable…", "Only PENDING recommendations can be approved"). Other driver messages may contain table and constraint names, so they are replaced by generic text.

> [!TIP] 409 vs 422
> The project uses **422 Unprocessable Content** when the request itself is malformed or refers to things that do not exist, and **409 Conflict** when the request is well-formed but conflicts with the current state of the data (a bus is in maintenance, a recommendation is no longer pending, a day has operated). The distinction tells the client whether retrying with the same input could ever succeed.

## Validation with pydantic

Input validation happens in two layers. The **database** enforces meaning (does bus 120 exist, is it available, is the route compatible). **Pydantic models** in `schemas.py` enforce *shape* before any SQL runs: types, lengths, ranges, allowed values.

```python
class Strict(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)

class MaintenanceIn(Strict):
    bus_id: int = Field(ge=1)
    maint_type: Literal["SCHEDULED", "BREAKDOWN"]
    start_date: date
    end_date: date
    cost_inr: float | None = Field(default=None, ge=0)
    notes: str | None = Field(default=None, max_length=255)

    @field_validator("end_date")
    @classmethod
    def _order(cls, v, info):
        start = info.data.get("start_date")
        if start and v < start:
            raise ValueError("end_date must not be before start_date")
        if start and (v - start).days > 366:
            raise ValueError("a maintenance record may cover at most 366 days")
        return v
```

- **`extra="forbid"`** rejects unknown fields. A client that sends `{"route": 3}` instead of `{"route_id": 3}` gets a 422 naming the bad field, rather than having the typo silently ignored.
- **`str_strip_whitespace`** trims strings, so `" 375-D "` matches `375-D`.
- **`Literal[...]`** types mirror the database `ENUM`s, so invalid values fail early with a field-level message.
- **Validators** add cross-field rules. The 366-day cap exists because the maintenance trigger expands a record into one `bus_availability` row per day; an accidental 100-year record would insert 36,500 rows.
- **Aliases** let query parameters use natural names that are Python keywords: `SearchQuery.origin` is read from `?from=`.

`parse(model, data)` turns a missing body into a 400, and lets `ValidationError` propagate to the 422 handler.

## Authentication and authorisation

Chapter 15 analyses the security design; here we follow the code.

### Login

```python
@bp.post("/login")
def login():
    body = parse(LoginIn, request.get_json(silent=True))
    key = f"{body.username.lower()}|{request.remote_addr}"
    if _rate_limited(key):
        raise ApiError(429, "too_many_attempts", "Too many failed attempts; try again later")
    user = db.one("SELECT user_id, username, password_hash, full_name, role, is_active "
                  "FROM app_user WHERE username = %s", (body.username,))
    stored = user["password_hash"].encode() if user else _DUMMY_HASH
    ok = bcrypt.checkpw(body.password.encode(), stored) and bool(user) and bool(user["is_active"])
    if not ok:
        _record_failure(key)
        db.log_event("auth.login_failed", "system", payload={"username": body.username[:40]})
        raise ApiError(401, "invalid_credentials", "Invalid username or password")
    with db.transaction() as cur:
        cur.execute("UPDATE app_user SET last_login_at = NOW() WHERE user_id = %s", (user["user_id"],))
    token = create_access_token(identity=str(user["user_id"]), additional_claims={"role": user["role"]})
    resp = jsonify({"user": {...}})
    set_access_cookies(resp, token)
    db.log_event("auth.login", "admin", user["user_id"])
    return resp
```

@fig seq_login.png | The login sequence, and what every later administrator request carries: the HttpOnly JWT cookie, plus the CSRF value copied into a header. | 0.95

Points worth studying:

- **bcrypt with cost 12.** `bcrypt.checkpw` re-hashes the attempt with the stored salt and compares. Cost 12 means $2^{12}$ rounds of the expensive key schedule — roughly a quarter of a second — which is negligible for one login but makes offline guessing of a stolen hash very slow.
- **The dummy hash.** If the username does not exist, the code still runs `checkpw` against a fixed hash. Without it, unknown usernames would be rejected instantly and known ones after 250 ms, letting an attacker discover valid usernames by timing (*user enumeration*). The error message is identical in both cases.
- **The rate limiter** keeps, per `username|client-address`, a list of failure timestamps within the last 300 s, protected by a `threading.Lock` because Flask may serve requests on several threads. Five failures block that key until old ones age out. It is in-memory, so it resets on restart and is per process — adequate for a single-server student deployment and recorded as a limitation.
- **Disabled accounts** fail with the same message as a wrong password.
- **The token** is a JWT whose subject is the user ID and which carries the role as a claim. `set_access_cookies` sets two cookies: `access_token_cookie` (HttpOnly — JavaScript cannot read it) and `csrf_access_token` (readable, so the frontend can copy it into the header).

### Protecting routes: `@admin_required`

```python
def admin_required(fn):
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        if get_jwt().get("role") != "ADMIN":
            raise ApiError(403, "forbidden", "Administrator access required")
        user = db.one("SELECT user_id, is_active FROM app_user WHERE user_id = %s", (int(get_jwt_identity()),))
        if not user or not user["is_active"]:
            raise ApiError(403, "forbidden", "Account is disabled")
        return fn(*args, **kwargs)
    return wrapper
```

`verify_jwt_in_request()` does several checks at once: the cookie exists, its signature is valid under `JWT_SECRET_KEY`, it has not expired, and — for POST, PUT, PATCH and DELETE — the `X-CSRF-TOKEN` header equals the CSRF value embedded in the token. Failures are turned into 401 responses by the loaders registered in `auth.init` (`unauthorized`, `Invalid session`, `session_expired`).

The decorator then re-reads `is_active` from the database on **every** request. A JWT is valid until it expires; without this check, disabling an administrator would take up to eight hours to have effect. The extra primary-key lookup costs well under a millisecond.

> [!NOTE] Authentication vs authorisation
> *Authentication* establishes who you are (password → token). *Authorisation* decides what you may do (role = ADMIN, account active). The project has only one role, so authorisation is one check; but the role is still carried in the token and checked, so adding a second role later would not require changing the token format.

## The endpoint catalogue

The API has 43 endpoints. Appendix C lists them all in one table; here they are grouped by purpose, with the interesting ones explained.

### Passenger endpoints — no login (`/api/public`)

| Method and path | Backed by |
|---|---|
| `GET /routes` | `route` joined with `service_policy` and stops, with stop counts |
| `GET /routes/<route_no>` | route header + ordered stop patterns per direction |
| `GET /routes/<route_no>/timetable?day_type=` | `timetable` departures by direction for WEEKDAY, SATURDAY or SUNDAY |
| `GET /routes/<route_no>/crowding` | `v_trip_load` over the last 28 operated days: share of trips with standees per band and direction, labelled "often / sometimes crowded" or "usually seats available" |
| `GET /stops?q=` | stop-name search for autocomplete (at least 2 characters; `LIKE` with a bound parameter; top 20 by number of routes) |
| `GET /search?from=&to=` | `sp_routes_between_stops` |
| `GET /fare?route=&direction=&board=&alight=` | `sp_quote_fare` |

These are read-only, so they never call `transaction()`. Two of them call stored procedures through `db.call()`, which is how the API reuses the SQL logic written in Chapter 6 instead of duplicating it in Python. The fare response carries a note that the fare is illustrative and synthetic (D14).

### Complaints (`/api/public/complaints`, `/api/admin/complaints`)

| Method and path | Purpose |
|---|---|
| `POST /public/complaints` | submit; returns a tracking code |
| `GET /public/complaints/<code>` | track (public fields only) |
| `GET /admin/complaints` | list with filters, paging and a status × category summary |
| `GET /admin/complaints/<code>` | full document, including contact details |
| `PATCH /admin/complaints/<code>` | change status with a note (optimistic concurrency) |

**Submission** illustrates cross-store integrity. MongoDB cannot enforce a foreign key to MySQL, so the API checks references itself before inserting: an unknown route number, bus registration or stop ID is a 422. The stored document keeps both the MySQL ID and the human-readable value (`refs.route_id` and `refs.route_no`), so later reads do not need a join across stores.

The **tracking code** is `CMP-YYYYMMDD-` followed by six characters drawn with `secrets.choice` from A–Z and 0–9: $36^6 \approx 2.2$ billion possibilities per day. `secrets` (not `random`) is used because the code is the *only* credential needed to view a complaint's status; it must not be predictable. A unique index on `tracking_code` turns a collision into a `DuplicateKeyError`, and the code retries up to five times.

**Tracking** uses a projection, `PUBLIC_FIELDS`, which returns category, status, dates, route number and the status history's statuses and timestamps — never the description, notes, contact details or who handled it. Even a guessed code reveals nothing personal.

**Status updates** follow the transition table

```python
TRANSITIONS = {"OPEN": {"IN_PROGRESS", "RESOLVED", "REJECTED"}, "IN_PROGRESS": {"RESOLVED", "REJECTED"},
               "RESOLVED": set(), "REJECTED": set()}
```

(Chapter 8's state diagram) and the conditional `update_one` from Chapter 7, Race 5.

### Administrator operations (`/api/admin`)

| Method and path | Purpose |
|---|---|
| `GET /dashboard?date=` | KPIs for a date: fleet by availability, passengers and standee-trips, the five most crowded routes, pending recommendations, allocation conflicts, complaints by status |
| `GET /fleet?date=` | `v_fleet_status` for a date |
| `GET /allocations?date=` | the day's allocation plus per-route counts vs minimum service |
| `PUT /allocations/<date>/<bus_id>` | allocate or move one bus (upsert) |
| `DELETE /allocations/<date>/<bus_id>` | remove one bus from the day |
| `POST /allocations/<date>/swap` | `sp_swap_buses` |
| `GET /allocation-history` | the trigger-written audit trail |
| `GET /demand?from=&to=&route_no=` | `v_route_daily_summary` |
| `GET /overcrowding?from=&to=` | per-route standee totals + band profile |
| `GET /buses`, `PATCH /buses/<id>` | list buses; retire or reactivate |
| `GET /maintenance`, `POST /maintenance` | list; record maintenance or a breakdown |
| `GET /policy`, `PATCH /policy/<service_type>` | service policies, min service, bus types, fare slabs, time bands; edit headway or reserve |
| `PATCH /fare-slabs/<id>` | change one fare |

Three helper functions in `admin.py` deserve attention.

**`ensure_calendar(cur, start, end)`** inserts missing days into `calendar_date` with `INSERT IGNORE`. The generated data covers June–November 2026, but administrators plan December. Because allocations, availability and maintenance all reference the calendar by foreign key, the API extends the date dimension on demand, inside the same transaction as the write that needs it.

**`day_operated(day, bus_ids)`** asks `SELECT EXISTS (SELECT 1 FROM trip WHERE cal_date = %s …)`. It gives the clear message "Bus 7 has already operated trips on 2026-11-30; the allocation of an operated day cannot be changed" *before* attempting a write that the composite foreign key would reject anyway with the less specific error 1451 (D43).

**`fleet_rows(d)`** handles a subtle case: for a future planning day that is not yet in `calendar_date`, the view `v_fleet_status` returns nothing (it is driven by the calendar). Rather than show an empty fleet, the function returns every active, commissioned bus as available and unallocated — which is exactly true, since nothing can yet have been recorded for that day.

The manual allocation upsert is worth reading as SQL:

```sql
INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, assigned_by)
VALUES (%s, %s, %s, 'MANUAL', %s) AS n
ON DUPLICATE KEY UPDATE route_id = n.route_id, source = 'MANUAL', recommendation_id = NULL,
                        assigned_by = n.assigned_by, assigned_at = NOW();
```

The primary key is `(cal_date, bus_id)`, so a second PUT for the same bus and day *moves* it. The `AS n` row alias (MySQL 8.0.19+) replaces the deprecated `VALUES()` function in the update clause. Whichever branch runs, the BEFORE trigger validates availability and compatibility, and the AFTER trigger writes `allocation_history` with `@app_user_id`. Setting `recommendation_id = NULL` records that the line no longer comes from an approved recommendation.

**Recording maintenance** returns, alongside the new ID, the rows of `v_allocation_conflicts` for that bus and period: allocations that the new maintenance has just made invalid. The database does *not* delete those allocations automatically — a human must decide which bus replaces the broken one — but the API tells the administrator immediately.

### Machine learning (`/api/admin/ml`)

| Method and path | Purpose |
|---|---|
| `GET /models` | `model_version` registry rows with metrics |
| `GET /runs/latest` | the latest `ml_runs` document (feature importance, intervals, tuning) |
| `GET /forecasts?date=` | predictions for a date, with actuals where they exist |
| `POST /forecasts` | run the one-day-ahead forecast for a date |

`bmtc_ml` is imported **inside** the handler. Importing scikit-learn and pandas takes a noticeable fraction of a second and memory; lazy import keeps start-up fast and lets the API run (for passengers) even where the ML dependencies are broken. `InsufficientHistory` (observations missing up to the day before the target, or fewer than 29 days of history) and a missing model file become 409s with explanatory messages.

### Recommendations (`/api/admin/recommendations`)

| Method and path | Purpose |
|---|---|
| `POST /` | run the optimizer for a date; store a PENDING recommendation (201) |
| `GET /` | list, filter by status and date, paged |
| `GET /<id>` | header, per-route summary, lines, and the Mongo explanation |
| `PATCH /<id>/lines/<bus_id>` | edit a PENDING line (move or add a bus) |
| `DELETE /<id>/lines/<bus_id>` | remove a bus from a PENDING recommendation |
| `POST /<id>/approve` | `sp_approve_recommendation` |
| `POST /<id>/reject` | `sp_reject_recommendation` with an optional note |

The approve handler is short because the procedure does the work:

```python
@bp.post("/<int:rec_id>/approve")
@admin_required
def approve(rec_id: int):
    h = _header(rec_id)
    target = date.fromisoformat(h["target_date"])
    if h["status"] == "PENDING" and day_operated(target):
        raise ApiError(409, "in_use", f"Trips have already operated on {target.isoformat()}; "
                                      "its allocation can no longer be replaced")
    uid = current_user_id()
    db.call("sp_approve_recommendation", (rec_id, uid), uid)
    db.log_event("recommendation.approved", "admin", uid, {"recommendation_id": rec_id})
    return jsonify({"recommendation": _header(rec_id)})
```

@fig seq_approve.png | Approving a recommendation, from the click to the response. Every check that matters runs inside one MySQL transaction; any SIGNAL rolls everything back and surfaces as a 409 with the trigger's message. | 0.98

Line edits are an `INSERT … ON DUPLICATE KEY UPDATE` with `is_admin_edit = TRUE`. The API does not check that the recommendation is PENDING: the `trg_recommendation_line_b*` triggers refuse edits to non-pending recommendations and re-run `fn_allocation_error` for the bus, so the API inherits those rules.

## The recommendation service

`services/recommendations.py` is the only place where the web application invokes the optimizer.

```python
def generate(target, reserve_fraction, user_id, run_forecast=False) -> dict:
    from bmtc_optim.data import build_problem, load_config
    from bmtc_optim.model import solve
    from bmtc_optim.store import explain, persist
    cfg = load_config()
    if run_forecast:
        ...predict(target, database=mysql_db)        # 409 forecast_unavailable on failure
    before = allocation_checksum()
    cn = db.conn(); cn.commit()
    try:
        problem, ctx = build_problem(cn, target, reserve_fraction, database=mongo_db, ...)
    except LookupError as e:
        raise ApiError(409, "missing_inputs", str(e))
    if not problem.buses:
        raise ApiError(409, "no_buses", f"No buses are available on {target}")
    sol = solve(problem, cfg["solver"]["time_limit_s"], cfg["solver"]["stage2_tolerance"])
    expl = explain(problem, ctx, sol)
    ids = persist(cn, db.mongo(), problem, ctx, sol, expl, created_by=user_id)
    if allocation_checksum() != before:
        raise RuntimeError("daily_allocation changed during recommendation generation")
    return {**ids, "totals": expl["totals"], "solver_status": "/".join(sol.status), "runtime_s": sol.runtime_s}
```

It is the same code path as the command-line `python -m bmtc_optim recommend`, passed the request's connection. `build_problem` reads predictions, availability, compatibility, policies and band profiles (Chapter 12); `solve` runs the two ILP stages with CBC; `explain` builds the per-route explanation; `persist` writes the PENDING header, lines and route summaries to MySQL and the explanation to MongoDB `optimization_runs`. The checksum comparison (Chapter 7, Race 3) guards the one invariant that matters most: generation never writes the official allocation.

The request is **synchronous**: the browser waits a few seconds while CBC solves. For 20 routes and about 240 buses that is acceptable; a larger network would need a job queue, which is listed among the limitations.

## Life of a request, end to end

Put together, a request such as `PUT /api/admin/allocations/2026-12-01/120` with body `{"route_id": 3}` goes through:

1. Werkzeug parses HTTP; Flask matches the URL to `admin.set_allocation`; `MAX_CONTENT_LENGTH` is enforced.
2. `@admin_required`: JWT cookie verified, CSRF header compared, role checked, `is_active` re-read (this borrows the pooled connection into `g`).
3. `_day("2026-12-01")` parses the date or returns 422.
4. `parse(AllocationIn, …)` validates the body (`route_id ≥ 1`, no extra fields) or returns 422 with field details.
5. `_refuse_if_operated` checks for trips on that day by bus 120 → 409 if any.
6. `with db.transaction(uid)`: commit, `SET @app_user_id`, `ensure_calendar`, the upsert. The BEFORE trigger calls `fn_allocation_error`; if the bus is in maintenance the trigger signals → error 1644 → rollback → handler → **409 rule_violation** with the trigger's message. Otherwise the AFTER trigger writes `allocation_history`, and the context manager commits.
7. `log_event("allocation.manual_set", …)` appends to MongoDB.
8. `jsonify({"ok": True})`; the `after_request` hook adds the security headers.
9. Teardown: rollback (nothing open), connection returned to the pool.

> [!EX] Try it with curl
> With the stack running and an admin logged in through the browser, copy the two cookies from the developer tools, then:
> `curl -i -X PUT http://127.0.0.1:5000/api/admin/allocations/2026-12-01/120 -H 'Content-Type: application/json' -H 'X-CSRF-TOKEN: <csrf>' -b 'access_token_cookie=<jwt>' -d '{"route_id": 3}'`
> Repeat without the `X-CSRF-TOKEN` header and observe the 401; send `{"route": 3}` and observe the 422 naming the unknown field.

> [!Q] Check your understanding
> 1. Why is `log_event` called after the MySQL transaction commits rather than inside it?
> 2. Which MySQL error numbers have their message text passed through to the client, and why only those?
> 3. What would an attacker learn from response times if the dummy bcrypt hash were removed?
> 4. Why does `@admin_required` query `app_user` on every request, when the JWT already says the role is ADMIN?
> 5. The edit-line endpoint does not check that the recommendation is PENDING. Why is it nevertheless impossible to edit an APPROVED recommendation through it?
