# Project and DBMS overview {#overview}

## What the system does

The BMTC TTMC Transport Management System supports the operations of the **Banashankari Traffic and Transit Management Centre (TTMC)** in Bengaluru for the **20 bus routes** that start or end there. Each day, every bus in the fleet serves exactly one route (D1). The system:

1. keeps the network, fleet, staff, maintenance, the official daily bus-to-route allocation and six months of operated trips;
2. forecasts tomorrow's passengers per route (scikit-learn);
3. recommends a better allocation with an integer program (PuLP + CBC). The recommendation is stored as **PENDING** and changes nothing until an administrator approves it;
4. serves a passenger website (routes, stops, timetables, typical crowding, stop-to-stop search with fares, complaints) and an admin console.

## Why a DBMS is needed

| {w:24,30,46} Requirement | Without a DBMS | DBMS mechanism used |
|---|---|---|
| One official allocation edited by several admins | Lost updates, half-applied changes | InnoDB transactions, `SELECT … FOR UPDATE`, procedures |
| "One route per bus per day", "no broken-down bus on a route" | Every writer repeats the checks | PRIMARY KEY, composite FK, triggers using `fn_allocation_error` |
| 617 k trips, 7.65 M ticket aggregates | Slow per-request aggregation | Indexes, views, documented summary tables |
| API, ML, optimizer, validator all read the data | Separate parsing and joins | One schema, shared views and procedures |
| Audit of who changed what | Unreliable application logs | AFTER triggers → append-only `allocation_history` |

## Two databases with different roles (decision D5)

- **MySQL 8.4 (`bmtc_ttmc`) is the system of record.** It holds everything that has fixed structure, is referenced by other data, or must change inside a transaction. That is 27 tables: policy, calendar, network, fleet, staff, maintenance, availability, official allocation, audit, trips, tickets, predictions, recommendations, summaries and admin accounts.
- **MongoDB 7.0 (`bmtc_ttmc`) holds semi-structured documents** in four collections: `complaints` (category-specific fields, embedded status history), `ml_runs` and `optimization_runs` (nested run explanations) and `event_logs` (append-only audit events).
- **No transaction spans both stores.** MySQL commits first, then the MongoDB document is written and linked by a UUID `run_id`, which is stored in `model_version.mongo_run_id` or `allocation_recommendation.mongo_run_id`. Approving a recommendation touches MySQL only.

@fig architecture.png | System architecture and data flow between the components and the two databases (verified against the code: `datagen/`, `ml/`, `optim/`, `backend/app/db.py`). | 1.0 | 0.42

> [!KEY] The sentence to remember
> The optimizer recommends; a human approves; the database enforces the rules. The optimizer never writes `daily_allocation`. Only `sp_approve_recommendation` (after an explicit admin action) or a manual admin edit changes it, and triggers re-check every row.
