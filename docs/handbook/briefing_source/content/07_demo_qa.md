# Demo script and viva questions {#demo}

## Before the presentation (do this once, the day before)

```bash
docker compose up -d && docker compose ps                 # mysql + mongo "healthy"
python -m backend.manage create-admin --username demo --full-name "Demo Admin"
flask --app backend.app run --port 5000                   # terminal 1
cd frontend && npm run dev                                # terminal 2 → http://127.0.0.1:5173
curl http://127.0.0.1:5000/api/health                     # {"status":"ok"}
```

Approving changes the database. To rehearse repeatedly, use a throw-away copy: `E2E_ADMIN_PASSWORD=… python e2e/stack.py up`, run the API with `MYSQL_DATABASE=bmtc_e2e MONGO_DATABASE=bmtc_e2e`, and `python e2e/stack.py down` afterwards.

## The 25-minute demo

| # | Time | Show | Say |
|---|---|---|---|
| 1 | 2 min | Architecture diagram | Three layers, two databases, optimizer only *recommends* |
| 2 | 6 min | `python db/demo/run_demo.py` | Joins, views, self-join procedure, fare functions (reversed journey refused), window functions, generated columns, min-service view; the transaction where a breakdown fires a trigger and four statements are refused; all rolled back |
| 3 | 4 min | Passenger site | 375-D stops/timetable/crowding; journey Jayanagara 5th Block → Banashankari Bus Station; reversed fare → DB message; submit and track a complaint |
| 4 | 3 min | Admin dashboard, demand, ML models, complaints | RF beats baselines; forecasts vs actuals; move the complaint to In progress and show the passenger sees it |
| 5 | 6 min | Forecast → recommend → review → approve for **1 Dec** | See steps below |
| 6 | 2 min | `docs/TESTING.md` | 309 tests; optionally `python e2e/run.py --only api` (~1 min) |

**Step 5 in detail (the climax):**

1. Allocations for 1 Dec → **empty**.
2. ML models → run forecast for 1 Dec (20 routes). Try 2 Dec → refused (one day ahead only).
3. Recommendations → 1 Dec, reserve 0, "run forecast first" → **Generate** → PENDING; standee-trips **3,191 → 1,518**; explanation.
4. Allocations for 1 Dec → **still empty** ("generation changed nothing").
5. Edit: move one bus, take one out (marked *admin edit*).
6. Maintenance → record a **Breakdown** for a recommended bus on 1 Dec → page warns. Approve → tick box → confirm → **refused** "Bus … is unavailable on 2026-12-01 (BREAKDOWN)", nothing changed (rollback).
7. Take the broken bus out → Approve → **Approved**; allocation for 1 Dec now equals the lines; Allocation history shows your name on every change.
8. Optional: 20 Nov (operated) → read-only; Approve disabled.

## Questions your professor is likely to ask — with answers

**Q: Is the data real?** The network is real (bmtc-gtfs, a community GTFS feed from the official app, ODbL, pinned commit). All operations are synthetic and labelled; BMTC publishes no ridership. Accuracy shows the pipeline works, not real-world accuracy.

**Q: Why MySQL and MongoDB?** Integrity-critical data needs FKs, triggers and multi-row transactions → MySQL. Semi-structured documents (complaints with history, ML/optimizer run documents, logs) → MongoDB. The approval never spans both stores.

**Q: Which normal form?** 3NF/BCNF for operational tables. Derived values are not stored (standees computed in a view). Deliberate, documented denormalisation only in summary tables rebuilt by procedures, and ticket aggregates instead of per-passenger rows.

**Q: Why use triggers instead of checking in the application?** Rules that involve other tables (availability, compatibility) cannot be CHECK constraints, and putting them in the database means every path — API, procedure, bulk loader, manual SQL — obeys them. The trigger message reaches the user unchanged (409).

**Q: What happens if a bus breaks down after the recommendation was generated?** Recording the breakdown inserts `bus_availability` rows via `trg_maintenance_ai`. At approval, the BEFORE INSERT trigger on `daily_allocation` calls `fn_allocation_error`, signals, the EXIT HANDLER rolls back everything and re-signals; the admin sees the message and the old allocation is intact.

**Q: How do you prevent two approvals for the same day?** `SELECT … FOR UPDATE` on the recommendation (no double approval of one), supersede-others inside the same transaction, and the UNIQUE index on generated column `approved_marker` (at most one APPROVED per date) — defence in depth.

**Q: Explain ACID in your project.** Atomic: approval replaces the whole day or nothing. Consistent: constraints and triggers checked inside the transaction. Isolated: InnoDB REPEATABLE READ + `FOR UPDATE`. Durable: InnoDB redo log.

**Q: Why the composite foreign key from `trip`?** So a trip can only run on the route its bus was allocated that day, and so an operated day's allocation cannot be deleted or changed (RESTRICT).

**Q: What is "availability by exception"?** Store only non-available bus-days; no row means available. Saves ~43k default rows and daily inserts.

**Q: How did you avoid data leakage in ML?** Chronological split (train Jul–Sep, validate Oct, test Nov once); all lag/rolling features shifted to use only days before *d*; complete-grid reindexing so a missing day never becomes a longer lag; a test that changes future data and checks features are unchanged; selection on validation only.

**Q: Why Random Forest and not deep learning / ARIMA?** 20 routes × ~120 training days is small; tree ensembles handle mixed features and non-linearity, need little tuning, and are explainable via permutation importance. One global model learns shared weekly patterns from 20× more data than per-route models. RF beat two baselines by 22 % WAPE; HistGB was almost identical.

**Q: Your R² is 0.97 — isn't that suspiciously high?** Overall R² mostly reflects separating busy from quiet routes; per-route R² is 0.18–0.95. We report MAE and WAPE as the honest metrics, and compare against baselines (which also have R² 0.93–0.95).

**Q: Why an ILP and not just greedy?** With identical buses greedy is optimal and gives the same answer (we test this). The ILP is needed for mixed bus types/compatibility, the soft minimum-service constraint, and the second-priority objective (minimise changes) — greedy cannot express those.

**Q: What is the objective, exactly?** Lexicographic: (1) minimum-service shortfall, (2) expected standee-trips (with uneven-loading quantiles), (3) number of changes vs current allocation, (4) buses used. Implemented as two ILP stages solved by CBC.

**Q: How do you know the optimizer helps?** Independent passenger-level re-simulation of November: 21.7 % fewer standee-trips than current practice, not worse on any day; 6.5 % even with the same number of buses.

**Q: Can the optimizer change the schedule on its own?** No. It writes only PENDING recommendation rows; a checksum of `daily_allocation` is compared before/after; a test scans the optimizer code for writes to that table; only `sp_approve_recommendation` (called after an explicit, confirmed admin action) changes it.

**Q: How is the admin login secured?** bcrypt (cost 12), rate limiting, JWT in HttpOnly SameSite=Lax cookie, double-submit CSRF token, `is_active` checked on every request, no default accounts, strong secrets enforced, parameterised SQL.

**Q: How did you test it?** 309 automated tests across six layers, on isolated databases; integration and browser tests on a full clone of the data; an SQL demo script.

## Limitations (say them before they are asked)

1. **Synthetic operations** — results hold for the simulated world; the model partly learns what the generator built in (circularity).
2. **One bus type** (seats 40 / rated 60 / crush 80), **synthetic fares** (stop-count slabs), **no public holidays**.
3. **One-day-ahead forecasts**; three months of training; intervals are empirical, the same for all routes.
4. **Crowding model is an approximation** (captures 81 % of simulated standees); one route per bus per day (no intraday reassignment); crews, depots and dead mileage not optimised.
5. **Deployment** — development servers only; in-memory rate limit; no HTTPS, CI or load testing.

**Future work:** real ticketing data, holidays and weather; multi-day and hourly forecasts; mixed fleets, intraday reassignment and crew scheduling; planner/approver roles; production deployment with CI.

## Key numbers (memorise)

| | |
|---|---|
| Routes / stops / timetable departures | 20 / 767 / 9,177 |
| Buses / staff | 237 / 1,186 |
| History | 1 Jun – 30 Nov 2026 (183 days) |
| Trips / boardings / ticket rows | 616,914 / 35.9 M / 7.65 M |
| MySQL objects | 27 tables, 7 views, 11 procedures, 4 functions, 17 triggers |
| API endpoints / Mongo collections | 43 / 4 |
| Forecast (RF, Nov) | MAE 715, WAPE 7.25 %, R² 0.972; interval −10.0 % / +11.5 % |
| 1 Dec forecast | 212,431 passengers |
| 1 Dec recommendation | standee-trips 3,191 → 1,518; 215 → 237 buses; 27 changes |
| Backtest | −21.7 % standee-trips; not worse on 30/30 days |
| Tests | 141 DB + 48 unit + 43 API + 43 frontend + 19 integration + 15 browser = 309 |
