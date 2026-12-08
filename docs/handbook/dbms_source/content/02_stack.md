# Database architecture and technology stack {#stack}

## Components (versions read from the running servers)

| Layer | Implementation (file) | Verified detail |
|---|---|---|
| Relational DBMS | `mysql:8.4` image in `docker-compose.yml` | Server **8.4.13**, all 27 tables InnoDB; `utf8mb4_0900_ai_ci`, time zone `+05:30`, `local-infile=1` (bulk load), `log-bin-trust-function-creators=1` |
| Document DBMS | `mongo:7.0` image | Server **7.0.48**; four collections with `$jsonSchema` validators (`validationLevel: strict`, `validationAction: error`) |
| Schema scripts | `db/mysql/init/01_schema.sql` … `05_synthetic_defaults.sql`, `db/mongo/init/01_collections.js` | Run once by `docker-entrypoint-initdb.d` on an empty volume; the Mongo script is idempotent (`collMod`) |
| Backend driver | `backend/app/db.py` | `mysql-connector` **pool** (size 8, `autocommit=False`, `utf8mb4`, `+05:30`); `pymongo` client (`authSource=admin`, `tz_aware`, 5 s timeout) |
| Batch drivers | `datagen/load.py`, `ml/bmtc_ml/common.py`, `optim/bmtc_optim/data.py` | Direct `mysql.connector.connect()` / `MongoClient` connections |
| Configuration | `.env` (git-ignored) or environment | `MYSQL_*` / `MONGO_*` host, port, user, password, database (defaults `127.0.0.1:3306`, `bmtc_app`, `bmtc_ttmc`); ports bound to `127.0.0.1` only |

**Init order.** `01_schema.sql` (tables, declarative constraints) → `02_views.sql` (7 views) → `03_triggers.sql` (`fn_allocation_error`, 2 helper procedures, 17 triggers) → `04_procedures.sql` (9 procedures, 3 fare functions) → `05_synthetic_defaults.sql` (the single bus type and six fare slabs). The generator **parses** `05_synthetic_defaults.sql` and the loader checks the database holds exactly those values, so data and schema cannot disagree about capacities or fares.

## How the application talks to the databases

- **All SQL is parameterised.** `db.query()`/`db.one()` read; `db.transaction()` commits on success and rolls back on any error; `db.call()` runs a procedure that manages its own transaction (approve, reject, swap). At request end the connection is rolled back and returned to the pool.
- **Audit identity.** Each transaction sets `@app_user_id`; the AFTER triggers on `daily_allocation` copy it into `allocation_history.changed_by`.
- **Rule errors become HTTP responses.** Trigger `SIGNAL` (1644), duplicate key (1062) and parent in use (1451) → **409** with the database's own message; missing parent (1452) and CHECK violation (3819) → 422.
- **Database logic is reused.** The API reads views (`v_fleet_status`, `v_trip_load`) and calls procedures (`sp_routes_between_stops`, `sp_quote_fare`, `sp_approve_recommendation`, `sp_swap_buses`).

## Data loading workflow (`python -m bmtc_datagen all`)

1. **Generate** (`generate.py`): 16 CSV files, `complaints.jsonl` and `manifest.json` (row count and SHA-256 per file).
2. **Load MySQL** (`load.py`): check the defaults; `TRUNCATE` every table except `bus_type`, `fare_slab` and `app_user` (`FOREIGN_KEY_CHECKS=0` only for the truncation); `LOAD DATA LOCAL INFILE` 15 tables in dependency order **with all triggers active**; any warning is fatal and each count must equal the manifest; then `sp_refresh_daily_demand` and `sp_refresh_route_profiles`.
3. **Load MongoDB**: delete documents with `data_origin = "synthetic"`, then `insert_many` the complaints (each checked by the validator).
4. **Validate** (`validate.py`): 39 checks → `validation_report.md` (Section 9).

Because triggers stay active, the database re-checks the generated data during the load: `trg_maintenance_ai` derives the 1,990 `bus_availability` rows, the allocation triggers write 39,345 `allocation_history` rows, and every trip must match its allocation (composite FK) and have valid crew roles (trigger).
