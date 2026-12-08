# Important design decisions and trade-offs {#decisions}

IDs refer to `docs/DECISIONS.md`. *Documented alternative* means the repository records that the alternative was considered or replaced. *Possible alternative* is our own suggestion and has no such evidence.

| {w:15,19,18,17,16,15} Decision | Reason | Alternatives | Benefits | Trade-offs | DB effect |
|---|---|---|---|---|---|
| Hybrid MySQL + MongoDB (D5) | FKs, triggers, multi-row transactions for core data; complaints and run logs are semi-structured | Possible: MySQL only (JSON columns); MongoDB only | Each store does what it is good at; approval stays ACID | No cross-store FK or transaction | 27 tables + 4 collections; UUID links; API checks refs |
| Aggregated tickets (D4, D14) | Per-passenger rows add volume, not analysis | Documented: individual tickets (D4 est. 10–15 M rows); fare-stage aggregation replaced by D14 | 7.65 M rows instead of ~35.9 M | No individual journeys or ticket times | `trip_ticket_summary` PK (trip, category, slab) |
| Stop-count fare slabs (D14) | Simple, explainable, normalised | Documented: distance/fare-stage model (`fare_stage_fare` removed) | One network-wide table; fare functions | Not BMTC fares | `fare_slab`, overlap triggers, 3 functions |
| One bus type 40 < 60 < 80 (D12) | No verifiable capacity data | Possible: a type per service class | Optimizer decides only *how many* buses | No AC/non-AC capacity differences | One `bus_type` row; compatibility table kept and tested |
| Demand independent of supply; all board (D2) | Clean ML target that still produces crowding | Documented: `left_behind` field (not adopted) | Conservation is verifiable | Unmet demand never lost | No `left_behind` column |
| Synthetic demand (Base × DOW × AR(1)) | No public ridership data | Possible: real ticketing data if available | Reproducible, labelled, learnable | ML partly learns the generator (circularity) | Ordinary rows; truth file kept outside the DB |
| Official allocation ≠ recommendation (D26, D30) | The AI must never change the plan itself | Possible: one table with a status column | Clear authority; stale recs harmless | More tables; edits not re-scored (D36) | `daily_allocation` vs 3 tables; approval procedure |
| Complaints in MongoDB (D5, D31) | Category-specific fields, embedded history | Possible: complaint + history tables in MySQL | Validated flexible schema; atomic doc updates | API, not FKs, checks refs | `complaints`, unique tracking code |
| Availability by exception | Most bus-days are available | Possible: one row per bus-day (43,371) | 1,990 rows, trigger-derived | Readers need `NOT EXISTS`/`COALESCE` | `bus_availability` |
| Summary tables | ML/dashboards would aggregate 617 k trips per request | Possible: views only | Fast reads | Must be refreshed | `daily_route_demand`, `route_band_profile` |
| No public holidays (D11) | Avoids an unverifiable dependency | Documented: `is_holiday`/`holiday_name` removed | Simple calendar | Holiday effects not modelled | Generated weekday columns only |
