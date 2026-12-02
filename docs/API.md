# REST API Reference (Milestone 5, integration fixes in Milestone 7)

Flask application in `backend/`. Base path `/api`. All bodies are JSON; dates are `YYYY-MM-DD`.
The web interface in [`frontend/`](../frontend/README.md) (Milestone 6) uses only these endpoints.

```bash
cp .env.example .env                        # set the passwords and two random secrets
docker compose up -d                        # MySQL + MongoDB (with the generated dataset loaded)
pip install -r backend/requirements.txt
python -m backend.manage create-admin --username <name> --full-name "<Full Name>"   # prompts for a password
flask --app backend.app run --port 5000     # development server
```

## Conventions

| Topic | Rule |
|---|---|
| Errors | `{"error": {"code", "message", "details?"}}`. 400 malformed body, 401 not logged in / bad CSRF, 403 not an active admin, 404 not found, 409 business rule (database trigger or procedure message, e.g. "Bus 7 is unavailable"), 422 validation (`details` lists fields), 429 too many logins |
| Validation | pydantic models; unknown fields are rejected; lists are paginated (`page`, `per_page` ≤ 100) |
| Authentication | `POST /api/auth/login` sets an **HttpOnly, SameSite=Lax JWT cookie** (8 h) and a readable `csrf_access_token` cookie. Every `POST/PUT/PATCH/DELETE` to an authenticated endpoint must send that value in the **`X-CSRF-TOKEN`** header |
| Authorization | `/api/admin/*` requires an active `ADMIN` account (checked on every request). `/api/public/*` needs no login (D10) |
| Transactions | multi-statement changes use one MySQL transaction (commit or full rollback); approval, rejection and swaps run inside stored procedures; the acting admin is recorded in `allocation_history` |
| Audit | admin actions and logins are appended to MongoDB `event_logs` |
| CORS | only origins in `CORS_ORIGINS`, with credentials |

## Public (passengers)

| Method & path | Purpose |
|---|---|
| `GET /api/health` | MySQL + MongoDB reachability |
| `GET /api/public/routes` | the 20 routes with terminals, distance and stop count |
| `GET /api/public/routes/{route_no}` | route detail with ordered stops in both directions and timetable summary |
| `GET /api/public/routes/{route_no}/timetable?day_type=WEEKDAY\|SATURDAY\|SUNDAY` | scheduled departures (real reference data) |
| `GET /api/public/routes/{route_no}/crowding` | typical crowding by time band and direction, last 28 days |
| `GET /api/public/stops?q=` | stop name search (≥ 2 characters) |
| `GET /api/public/search?from=&to=` | routes from stop A to stop B in that order, with stop intervals, time and fare (`sp_routes_between_stops`) |
| `GET /api/public/fare?route=&direction=&board=&alight=` | stop-count fare quote (`sp_quote_fare`, D14); 409 if the destination is not after the boarding stop |
| `POST /api/public/complaints` | submit complaint or feedback → `201 {"tracking_code"}` |
| `GET /api/public/complaints/{tracking_code}` | status and history (no description or contact details) |

Complaint body: `category` (OVERCROWDING, DELAY, SKIPPED_STOP, STAFF_BEHAVIOUR, BUS_CONDITION, CLEANLINESS, SAFETY,
FARE_TICKETING, OTHER), `description` (10–2000 chars), optional `kind`, `route_no`, `bus_registration`, `stop_id`,
`incident_date`, `rating` (1–5), `details` (object), `contact` {`name`, `phone`, `email`}. Route, bus and stop
are checked against MySQL before the MongoDB document is stored.

## Authentication

| Method & path | Purpose |
|---|---|
| `POST /api/auth/login` `{username, password}` | sets the session cookies; 5 failed attempts per username and address in 5 minutes → 429 |
| `POST /api/auth/logout` | clears the cookies |
| `GET /api/auth/me` | current admin |

## Admin — operations

| Method & path | Purpose |
|---|---|
| `GET /api/admin/dashboard?date=` | fleet status, demand and crowding totals, five most crowded routes, pending recommendations, allocation conflicts, complaints by status |
| `GET /api/admin/fleet?date=` | every bus: availability, allocated route (`v_fleet_status`); for a day not yet in the calendar, every active bus as available (D44) |
| `GET /api/admin/allocations?date=` | official allocation, buses per route vs minimum service, and `day_operated` (trips already ran: changes are refused) |
| `PUT /api/admin/allocations/{date}/{bus_id}` `{route_id}` | manual allocation (triggers check availability and compatibility; 409 if the bus already operated that day; adds the day to the calendar if needed) |
| `DELETE /api/admin/allocations/{date}/{bus_id}` | remove an allocation (409 if the bus already operated that day) |
| `POST /api/admin/allocations/{date}/swap` `{bus_a, bus_b}` | swap two buses' routes atomically (`sp_swap_buses`; 409 if either bus already operated that day) |
| `GET /api/admin/allocation-history?date=` | audit trail with the acting admin |
| `GET /api/admin/demand?from=&to=&route_no=` | daily demand and crowding (`v_route_daily_summary`) |
| `GET /api/admin/overcrowding?from=&to=` | crowding per route and the time-band profile |
| `GET /api/admin/buses` · `PATCH /api/admin/buses/{id}` `{lifecycle}` | fleet list; retire or reactivate a bus |
| `GET /api/admin/maintenance?from=&to=` · `POST /api/admin/maintenance` | maintenance records; a new record (at most 366 days; missing days are added to the calendar) marks the bus unavailable (trigger) and returns any allocations it makes stale |
| `GET /api/admin/policy` | service policy, minimum service per route, bus type, fare slabs, time bands |
| `PATCH /api/admin/policy/{service_type}` `{max_headway_min?, default_reserve_fraction?}` | edit operating policy |
| `PATCH /api/admin/fare-slabs/{id}` `{fare_inr}` | edit a synthetic fare slab |

## Admin — demand forecasts and models

| Method & path | Purpose |
|---|---|
| `GET /api/admin/ml/models` | registered model versions with test metrics, and the deployed version |
| `GET /api/admin/ml/runs/latest` | latest ML run (MongoDB): metrics overall, per route and weekday/weekend, feature importances |
| `GET /api/admin/ml/forecasts?date=&model_version_id=` | predictions with bounds, and actual demand where observed |
| `POST /api/admin/ml/forecasts` `{target_date}` | run the one-day-ahead forecast (409 if the previous day is not observed) |

## Admin — recommendations

| Method & path | Purpose |
|---|---|
| `POST /api/admin/recommendations` `{target_date, reserve_fraction?, forecast?}` | run the optimizer and store a **PENDING** recommendation. **Never changes `daily_allocation`** (checksum-verified). 409 if predictions or buses are missing |
| `GET /api/admin/recommendations?status=&date=&page=&per_page=` | list |
| `GET /api/admin/recommendations/{id}` | header, `day_operated`, per-route comparison, bus lines, optimizer explanation (MongoDB) |
| `PATCH /api/admin/recommendations/{id}/lines/{bus_id}` `{route_id}` | edit or add a line (PENDING only; triggers re-check the bus) |
| `DELETE /api/admin/recommendations/{id}/lines/{bus_id}` | take a bus out (it stays in reserve) |
| `POST /api/admin/recommendations/{id}/approve` | **the only way a recommendation changes the official allocation**: `sp_approve_recommendation` replaces that day's allocation in one transaction, or rolls back with a 409 (e.g. a bus broke down meanwhile: "Bus 7 is unavailable on 2026-12-01 (BREAKDOWN)"; or the day has already operated: "Trips have already operated on …") |
| `POST /api/admin/recommendations/{id}/reject` `{note?}` | reject (PENDING only) |

## Admin — complaints

| Method & path | Purpose |
|---|---|
| `GET /api/admin/complaints?status=&category=&kind=&route_no=&data_origin=&page=&per_page=` | list with totals by status and category |
| `GET /api/admin/complaints/{tracking_code}` | full document including contact details |
| `PATCH /api/admin/complaints/{tracking_code}` `{status, note?}` | OPEN → IN_PROGRESS → RESOLVED / REJECTED (also OPEN → RESOLVED / REJECTED); conditional update prevents lost updates |

## Example (admin session with curl)

```bash
curl -c jar -H 'Content-Type: application/json' -d '{"username":"alice","password":"…"}' http://127.0.0.1:5000/api/auth/login
CSRF=$(awk '$6=="csrf_access_token"{print $7}' jar)
curl -b jar -H "X-CSRF-TOKEN: $CSRF" -H 'Content-Type: application/json' \
     -d '{"target_date":"2026-12-01"}' http://127.0.0.1:5000/api/admin/recommendations
```
