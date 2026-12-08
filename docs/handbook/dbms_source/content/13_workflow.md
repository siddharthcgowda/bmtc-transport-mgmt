# End-to-end workflow and summary {#summary}

@fig workflow.png | End-to-end database workflow: each step and the tables or files it produces. | 1.0 | 0.22

**Steps.** (1) *Generate*: reference CSVs + `config.yaml` → deterministic generator → CSV, JSONL, manifest. (2) *Load*: `LOAD DATA` in FK order with triggers active (availability, audit, allocation validity, crew roles enforced on arrival); summaries rebuilt by procedures; complaints into MongoDB. (3) *Validate*: 39 data checks + 141 database tests on a separate test DB. (4) *Serve*: the Flask API uses a pool, views and procedures; rule violations return the database's message as 409. (5) *ML*: reads `v_route_daily_summary`; writes `model_version`, `demand_prediction`, `ml_runs`. (6) *Optimise*: refreshes `route_band_profile`, reads predictions and available buses, writes one PENDING recommendation (3 tables) + `optimization_runs`. (7) *Approve*: `sp_approve_recommendation`, one ACID transaction replacing the day's `daily_allocation`. (8) *Present*: the React frontend (passenger and admin views) labels synthetic data on every page.

## DBMS summary: what every team member should know

MySQL 8.4 is the system of record (27 tables, 43 FKs, 15 UNIQUE, 38 CHECK, 7 views, 4 functions, 11 procedures, 17 triggers); MongoDB 7.0 holds 4 validated collections. The central fact is `daily_allocation (cal_date, bus_id) → route_id`: its PK *is* "one route per bus per day", and trips reference it through the composite FK, which freezes operated days. Cross-table rules live in the database (`fn_allocation_error` in triggers; append-only, trigger-written `allocation_history`). Approval is one stored procedure (lock, supersede, replace, re-check, commit or roll back), and `approved_marker` UNIQUE allows one APPROVED recommendation per date. Base tables are in 3NF/BCNF with documented, controlled redundancy; standing passengers and fares are always derived. The network is real (GTFS, ODbL); all operational data (616,914 trips, 35,870,891 passengers, 7,652,194 ticket rows, 623 complaints) is synthetic, labelled and reproducible from seed 20260601, and all 39 validation checks pass.

## Discrepancies found, and what could not be verified

| {w:42,58} Finding | Detail |
|---|---|
| Request figures (591,318 trips, ~7 M tickets, 972 complaints); `SYNTHETIC_DATA_DESIGN.md` "~1,000 complaints" | Verified: 616,914 trips, 7,652,194 ticket rows, 623 complaints (Section 10) |
| `docs/DECISIONS.md` D4 wording: "per trip × fare stage pair × fare category" | Implemented per trip × fare category × **fare slab** (D14 superseded fare stages) |
| D8: "train Jun–Sep" | Implemented (D19): June is lag history only; train Jul–Sep, validate Oct, test Nov; final fit Jul–Oct |
| `docs/NORMALIZATION.md`: "~200 k trips per request" | The table has 616,914 trips in total |
| `docs/ARCHITECTURE.md` lists complaint "replies, optional attachments" | Neither is in the validator, the API or the data. `status_history.note` is the only reply-like field |
| `trip.conductor_id` NULL "where the driver issues tickets" | Allowed by the schema, but the generator always assigns a conductor (0 NULLs) |
| `bus_availability.status` values AVAILABLE and OFF_ROAD | Allowed by the ENUM, never written by the repository's code |
| `event_logs` contents; `app_user` rows | Empty in the verified build (they fill only through API use); their structure is documented from the validator and the code |
| Real BMTC ridership, fares, fleet and staff | Not available. Every operational figure here describes the synthetic dataset, not BMTC operations |

## References

1. Repository `siddharthcgowda/bmtc-transport-mgmt` (v1.0.0): `db/mysql/init/01–05_*.sql`, `db/mongo/init/01_collections.js`, `datagen/`, `ml/bmtc_ml/`, `optim/bmtc_optim/`, `backend/app/`, `db/tests/`, `datagen/tests/`.
2. Project documentation: `docs/DECISIONS.md`, `NORMALIZATION.md`, `ER_DIAGRAM.md`, `ARCHITECTURE.md`, `SYNTHETIC_DATA_DESIGN.md`, `DATA_VALIDATION_REPORT.md`; `reference/SOURCES.md` (bmtc-gtfs community feed, ODbL, pinned commit in `route.source_url`).
3. Oracle, *MySQL 8.4 Reference Manual* (InnoDB, generated columns, CHECK, triggers, `SIGNAL`, `LOAD DATA`); MongoDB, Inc., *MongoDB 7.0 Manual* (`$jsonSchema` validation, indexes).
4. Verification artefacts: `docs/handbook/dbms_source/data/schema_snapshot.json` (extracted by `extract_schema.py` from the live servers); `gen.py` builds every profile and diagram from it.
