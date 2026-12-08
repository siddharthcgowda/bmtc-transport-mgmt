# Architecture {#arch}

@fig architecture.png | Components. The browser only talks to the Flask API; the API talks to MySQL and MongoDB and imports the ML and optimizer packages as libraries. | 0.9

## The flow of one planning day

1. **History** — the generator simulated six months of trips; the loader bulk-loaded them into MySQL with **all triggers active**; `sp_refresh_daily_demand` built `daily_route_demand` (one row per route per day).
2. **Forecast** — `bmtc_ml` predicts tomorrow's passengers per route (one day ahead), with a 10–90 % interval, into `demand_prediction`.
3. **Recommend** — `bmtc_optim` reads predictions, available buses, minimum-service rules and crowding profiles; solves a two-stage ILP; writes a **PENDING** recommendation (header, lines, per-route summary) to MySQL and an explanation document to MongoDB.
4. **Review** — the admin compares current vs recommended buses and standees per route, can move or remove buses.
5. **Approve** — `sp_approve_recommendation` replaces that day's `daily_allocation` in one transaction, or rolls back entirely.

## Why two databases? (expected question)

| Data | Needs | Store |
|---|---|---|
| Allocations, recommendations, trips, buses, routes | Foreign keys, multi-row ACID transactions, triggers, joins | **MySQL** |
| Complaints | Optional/varying fields, embedded status history, free text | **MongoDB** |
| ML run / optimizer explanation | Nested, variable structure, written once, read whole | **MongoDB** |
| Event logs | Append-only, schemaless | **MongoDB** |

**Rule (D5):** *if approval depends on it, it is in MySQL.* So the critical transaction never spans two databases. Writes go **MySQL first, then MongoDB (best effort)** — a missing log entry is harmless; a log entry for a change that rolled back would be wrong. There is no distributed transaction.

## Design principles worth stating

- **The database enforces rules, not only the app.** Availability, compatibility, PENDING-only edits, one approval per day and the append-only audit trail hold even if someone bypasses the API.
- **Recommendation-only optimizer** — enforced four ways: code structure, a checksum of `daily_allocation` before/after generation, a static test that greps the optimizer for writes to that table, and the UI.
- **Reproducibility** — one seed (`20260601`); same CSV hashes, same models, same forecast (212,431 passengers for 1 Dec) on every fresh build.
- **Honesty** — provenance labels everywhere; limitations documented (54 items).
