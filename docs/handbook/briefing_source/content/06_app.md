# Application, security and testing {#app}

## Flask API (43 endpoints)

| Group | Count | Examples |
|---|---|---|
| Auth | 3 | `POST /auth/login`, `/logout`, `GET /auth/me` |
| Public (no login) | 7 | routes, route detail, timetable, crowding, stop search, `search` (`sp_routes_between_stops`), `fare` (`sp_quote_fare`) |
| Complaints | 5 | submit + track (public); list, view, change status (admin) |
| Admin operations | 16 | dashboard, fleet, allocations (PUT/DELETE/swap), history, demand, overcrowding, buses, maintenance, policy, fare slabs |
| ML | 4 | models, latest run, forecasts (GET/POST) |
| Recommendations | 7 | generate, list, detail, edit/remove line, **approve**, reject |
| Health | 1 | pings MySQL and MongoDB |

Points to mention:

- **All SQL parameterised** through a connection pool (`autocommit=False`); `db.transaction()` commits on success and rolls back on any error; `db.call()` runs procedures that manage their own transaction.
- **Reuse of database logic:** the API calls views and procedures instead of re-implementing rules in Python.
- **Error mapping:** MySQL `SIGNAL` (errno 1644) → **409** with the trigger's own message ("Bus 120 is unavailable on 2026-12-01 (BREAKDOWN)"); 1062 duplicate → 409; 1452 missing parent → 422; 1451 parent in use → 409; 3819 CHECK → 422. Uniform body `{"error": {code, message, details}}`.
- **Validation:** pydantic models with `extra="forbid"` (unknown fields rejected), lengths, ranges, enums mirroring the DB.
- **Event log:** every admin action and login is written to MongoDB `event_logs` **after** the MySQL commit (best effort).
- **Planning days:** the API inserts missing `calendar_date` rows for December (D44) and refuses changes to operated days with a clear 409 (D43).

## React frontend

- **Passenger site:** routes with ordered stops, timetable by day type, typical crowding, stop-to-stop search with fares, fare quote, complaint form and tracking by code.
- **Admin console:** dashboard, fleet, allocations editor, allocation history, maintenance, demand and crowding, ML models and forecasts vs actuals, recommendations, complaints, settings (policy and fares).
- **Recommendation review (D36):** Generate calls only `POST /admin/recommendations`; the detail page compares current vs recommended per route and flags buses that became unavailable; **Approve** opens a dialog that says the day's official allocation will be replaced, and stays disabled until "I have reviewed…" is ticked; any 409 appears inside the dialog.
- **Provenance chips** on every page ("Reference data (bmtc-gtfs, ODbL)", "Synthetic data", "Synthetic fare").

## Security (D29)

| Threat | Defence |
|---|---|
| Password theft / guessing | **bcrypt** cost 12 (+ CHECK constraint that the column holds a bcrypt hash); rate limit **5 failed logins / 5 min** per user+IP; same message and comparable timing for unknown user and wrong password (dummy hash) |
| Token theft via XSS | JWT in an **HttpOnly** cookie (JavaScript cannot read it), 8 h expiry, path `/api/`; React escapes all output |
| CSRF | **SameSite=Lax** cookie + **double-submit token**: mutating requests must copy the `csrf_access_token` cookie into the `X-CSRF-TOKEN` header |
| Unauthorised access | `@admin_required` checks signature, role and **`is_active` on every request** |
| SQL injection | parameterised queries only |
| Weak deployment | no default accounts (created with `python -m backend.manage`); placeholder or < 32-char secrets refused outside development; DB ports bound to 127.0.0.1; security headers (nosniff, X-Frame-Options DENY, no-referrer, no-store) |
| Misuse by a valid admin | database triggers and constraints still refuse invalid states; append-only audit trail |

## Testing (309 automated tests)

| Layer | Count | What it proves |
|---|---|---|
| Database (`db/tests`) | 141 | constraints, fares, triggers, procedures, views, transactions, Mongo validators — on a throw-away `bmtc_test` DB |
| Generator / ML / optimizer units | 14 / 13 / 21 | determinism, **no leakage**, hand-solvable ILP cases, ILP = greedy, optimizer never writes `daily_allocation` |
| API (`backend/tests`) | 43 | every endpoint group, 401/CSRF, rate limit, 409 messages, rollback |
| Frontend (Vitest) | 43 | CSRF header, approval needs the checkbox, Generate calls only one endpoint |
| System integration | 19 | full workflow over HTTP on the full dataset, effects checked in MySQL and MongoDB |
| Browser (Playwright) | 15 | passenger and admin flows on the production build |

Plus `db/demo/sql_demo.sql` — 24 statements demonstrating joins, views, procedures, functions, window functions, generated columns, subqueries, and a transaction where a breakdown fires a trigger and four statements are **refused** (trigger, FK, append-only trigger, CHECK); everything is rolled back.

**Example of a bug the tests found:** approving for an already-operated day gave a vague FK message → now a specific 409 "Trips have already operated on …" (D43).
