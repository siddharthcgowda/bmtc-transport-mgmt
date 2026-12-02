# Demonstration Guide

A scripted walk-through of the whole system in **about 25 minutes**, for the course evaluation.
It shows the DBMS design, the passenger site, the ML forecast, the optimizer and the rule that the
official allocation changes **only after an administrator approves**.

All operational figures are **synthetic**; say so when presenting (see the README disclaimer).

## Before the demo (about 10 minutes, once)

Follow [Getting started](../README.md#getting-started) from a fresh clone, or, if the data already
exists, just start the services:

```bash
docker compose up -d                                   # MySQL + MongoDB healthy
python -m backend.manage create-admin --username demo --full-name "Demo Admin"   # once; choose a password
flask --app backend.app run --port 5000                # terminal 1: API
cd frontend && npm run dev                             # terminal 2: http://127.0.0.1:5173
```

Check: `curl http://127.0.0.1:5000/api/health` returns `{"status":"ok"}`, and the Recommendations
page lists **recommendation 1 (1 Dec 2026, PENDING)**. Keep a terminal open at the repository root
for the SQL part.

> **Repeatable demo.** Approving changes the database. To demonstrate on a throw-away copy instead,
> run `python e2e/stack.py up` (with `E2E_ADMIN_PASSWORD=<password>` set; it creates the admin
> `e2e_admin` in `bmtc_e2e`), start the API with `MYSQL_DATABASE=bmtc_e2e MONGO_DATABASE=bmtc_e2e flask
> --app backend.app run --port 5000`, and drop the copy afterwards with `python e2e/stack.py down`.
> To restore the original state instead, rebuild: `docker compose down -v && docker compose up -d`,
> then the three data steps of Getting started.

## 1. The problem and the architecture (2 min)

Show the diagram in [`ARCHITECTURE.md`](ARCHITECTURE.md) §2: React → Flask → MySQL (system of
record) + MongoDB (documents), with the ML and optimizer packages beside the API. Point out the
recommendation-only principle: *the optimizer never writes the allocation*.

## 2. Database design and SQL (6 min)

```bash
python db/demo/run_demo.py
```

Walk through the printed sections (everything is rolled back at the end):

| Section | Concept to point out |
|---|---|
| 1–2 | joins across `route`, `route_stop`, `stop`; the same result through the view `v_route_stops_ordered` |
| 3–6 | self-join procedure `sp_routes_between_stops`; stored functions for the stop-count fare; a function **refusing** a reversed journey |
| 7–9 | aggregation over the view `v_route_daily_summary`; **window functions** (rank, 7-day moving average); generated columns of `calendar_date` |
| 10–12 | minimum service from policy (`v_route_min_service`); fleet status view; `NOT EXISTS` subquery for reserve buses |
| 13–14 | ML predictions joined with observed demand; recommendations stored in MySQL |
| 15–21 | one **transaction**: a breakdown fires `trg_maintenance_ai`; `v_allocation_conflicts` flags the stale allocation; trigger, foreign key, append-only audit trigger and CHECK constraint **refuse** four changes; `ROLLBACK` |

Optionally open [`ER_DIAGRAM.md`](ER_DIAGRAM.md) and [`NORMALIZATION.md`](NORMALIZATION.md).

## 3. Passenger site (4 min) — [Passenger Guide](USER_GUIDE_PASSENGER.md)

1. **Routes** → filter "375" → open **375-D**: ordered stops in both directions (TTMC marked),
   **Timetable** (Sunday), **Typical crowding** (synthetic label).
2. **Plan a journey**: *Jayanagara 5th Block* → *Banashankari Bus Station* → several routes with
   stops, time and synthetic fare → **Fare details**.
3. **Fare quote**: swap the stops so the destination comes first → the database rule message.
4. **Complaint / feedback**: Overcrowding on 375-D → submit → note the **tracking code** →
   **Track it now** (status *Open*).

## 4. Administrator: monitoring (3 min) — [Administrator Guide](USER_GUIDE_ADMIN.md)

1. Open `/admin` → redirected to the login page; sign in.
2. **Dashboard** for 30 Nov 2026: fleet, passengers, standee-trips, most crowded routes, pending
   recommendation alert.
3. **Demand & crowding**: daily passengers and standee-trips; crowding by route.
4. **ML models**: model comparison (Random Forest beats both baselines on validation and test);
   **Forecasts vs actuals** for 15 Nov.
5. **Complaints**: filter origin *user_submitted* → open the complaint from step 3.4 → *In progress*
   with a note. Back on the passenger site, **Track** shows the new status.

## 5. Forecast → recommend → review → approve (6 min)

1. **Allocations** → date **1 Dec 2026**: nothing allocated yet (remember this).
2. **ML models** → date 1 Dec → **Run deployed model for this date** → "Forecast stored … (20
   routes)". Try 2 Dec → refused (one-day-ahead model).
3. **Recommendations** → target date 1 Dec, reserve 0, tick *Run the ML forecast first* →
   **Generate** → the detail page opens (PENDING).
4. Explain the comparison: expected standee-trips **current → recommended** (about 3,191 → 1,518),
   per-route bus changes, minimum service met, and the **Optimizer explanation** (marginal benefit,
   what-if at the upper forecast bound).
5. **Allocations** for 1 Dec: still empty — *generation changed nothing*.
6. Back on the recommendation: move one bus to another route (marked *admin edit*), take one bus out.
7. **Maintenance**: record a **Breakdown** for one of the recommended buses on 1 Dec. Return to the
   recommendation: a warning names the unavailable bus. Press **Approve…**, tick the review box,
   confirm → refused with "Bus … is unavailable on 2026-12-01 (BREAKDOWN)"; the allocation is
   unchanged (transaction rolled back).
8. Take the broken bus out → **Approve…** → confirm → *Approved*. **View the official allocation**:
   1 Dec now matches the recommendation (source *Recommendation*); **Allocation history** shows your
   name on every change.
9. Optional: **Allocations** for 20 Nov (an operated day) is read-only; a recommendation generated for
   20 Nov can be compared but its Approve button is disabled.

## 6. Quality and testing (2 min)

Show [`TESTING.md`](TESTING.md): 232 pytest tests (database, generator, ML, optimizer, API),
43 frontend tests, and the end-to-end suites (`python e2e/run.py`: 19 integration + 15 browser tests
on an isolated copy of the full dataset, ~2–3 minutes). If time allows, run
`python e2e/run.py --only api` live (≈ 1 minute).

## Questions to anticipate

| Question | Where to point |
|---|---|
| Why MySQL *and* MongoDB? | D5 in [`DECISIONS.md`](DECISIONS.md); [`ARCHITECTURE.md`](ARCHITECTURE.md) §3.3 |
| How is overcrowding measured? | standee-trips, time bands, uneven loading (D22) — [`OPTIMIZER_METHODOLOGY.md`](OPTIMIZER_METHODOLOGY.md) |
| How do you avoid leakage in ML? | [`ML_METHODOLOGY.md`](ML_METHODOLOGY.md) |
| Is the data real? | No — reference network real (ODbL), operations synthetic: README disclaimer, [`LIMITATIONS.md`](LIMITATIONS.md) |
| How is the admin session secured? | [`SECURITY.md`](SECURITY.md) |
