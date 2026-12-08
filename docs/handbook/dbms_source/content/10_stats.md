# Database scale and dataset statistics {#stats}

All counts were **measured** with `COUNT(*)` / `count_documents` on a fresh build run for this document (`docker compose up`; `python -m bmtc_datagen all`; `python -m bmtc_ml train` then `predict --date 2026-12-01`; `python -m bmtc_optim recommend --date 2026-12-01`). The generator is deterministic (seed 20260601); its 15 table counts are identical to the committed `docs/DATA_VALIDATION_REPORT.md`.

| {w:30,13,57} Table / collection | Rows | Content |
|---|---|---|
| `trip_ticket_summary` | 7,652,194 | 3,154,947 REGULAR, 2,532,469 SHAKTI, 1,964,778 PASS rows |
| `trip` | 616,914 | ≈ 3,371/day; 52,552 with standees; capacity binding on 1,471 |
| `daily_allocation` / `allocation_history` | 39,345 each | 215 buses × 183 days, `source = MANUAL`; one trigger-written INSERT audit row each |
| `timetable` / `daily_route_demand` | 9,177 / 3,660 | Real GTFS departures / 20 routes × 183 days (ML target) |
| `demand_prediction` | 2,420 | 4 models × 600 November test rows + 20-route forecast for 1 Dec |
| `bus_availability` / `maintenance_record` | 1,990 / 1,759 | 1,443 MAINTENANCE + 547 BREAKDOWN bus-days / 1,443 services + 316 breakdowns |
| `route_stop` / `staff` / `stop` | 1,508 / 1,186 / 767 | Real positions / 593 drivers + 593 conductors / real stops, exactly 1 TTMC |
| `bus` / `recommendation_line` | 237 / 237 | 215 planned + 22 spares / lines of the 1 Dec recommendation |
| `route_band_profile` / `calendar_date` | 200 / 184 | 20 × 5 bands × 2 directions (refreshed for 3–30 Nov) / 183 days + 1 Dec (D44) |
| `route` / `route_bus_type_compat` / `recommendation_route_summary` | 20 each | Routes; compatibility; per-route figures |
| `fare_slab` / `time_band` / `model_version` / `service_policy` | 6 / 5 / 4 / 3 | 2 baselines + RF + HistGB models |
| `allocation_recommendation` / `bus_type` / `depot` / `app_user` | 1 / 1 / 1 / 0 | PENDING for 1 Dec; no admin created yet |
| MongoDB `complaints` / `ml_runs` / `optimization_runs` / `event_logs` | 623 / 1 / 1 / 0 | OVERCROWDING 188, others 29–68; RESOLVED 438, IN_PROGRESS 97, OPEN 88 |

**Passengers.** 35,870,891 boardings: 19,399,843 REGULAR (₹350,842,920 synthetic revenue), 12,808,531 SHAKTI and 3,662,517 PASS. By slab, the ₹10 slab is the largest (10,759,502) and the ₹35 slab the smallest (1,963,800).

## Previously reported figures compared with the verified figures

| Figure (as given in the request) | Verified | Verdict |
|---|---|---|
| 183 days, 1 Jun – 30 Nov 2026 | 183 (`calendar_date` holds 184 after the 1 Dec forecast) | Correct |
| 20 real routes · 237 buses · 1,186 staff · 1,759 maintenance records · 39,345 allocations | Same | Correct |
| ≈ 591,318 trips | **616,914** | **Outdated** (pre-D27 data; the committed report shows 616,914) |
| ≈ 35.9 million passengers | 35,870,891 | Correct |
| ≈ 7 million ticket-summary rows | **7,652,194** | Under-stated |
| 972 complaints | **623** | **Outdated** (the design doc still says "~1,000") |

## Why this scale suits the ML and optimisation components

**ML**: 3,660 route-days with weekly and route-specific structure and AR(1) persistence suffice for a global model with chronological splits (June lag history only; train Jul–Sep, validate Oct, test Nov). **Optimizer**: the 28-day window holds about 94 k trips (28 × ~3,371), enough for stable h and α values and the 20 load quantiles. **DBMS**: the 7.65 M- and 617 k-row tables make indexing, views and summary tables matter (`ix_trip_route_date`, `daily_route_demand`); `datagen/README.md` quotes ~40 s to generate and ~2 min to load, and the full run here took a few minutes on 4 CPUs.
