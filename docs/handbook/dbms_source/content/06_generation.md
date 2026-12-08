# Synthetic dataset generation {#datagen}

## Real reference data versus synthetic data

| Real reference data (provenance: verified) | Synthetic (generated; labelled synthetic where a column exists) |
|---|---|
| The community **bmtc-gtfs** feed (ODbL), pinned to one commit and recorded in `source_url` / `accessed_on`: `stop` (767), `route` (20; service type, terminals, distance, running time), `route_stop` (1,508 positions; GTFS median distances and times), `timetable` (9,177 departures) | `route.layover_min` (`layover_provenance = synthetic`); `service_policy`, `time_band`, `bus_type`, `fare_slab`; fleet, staff, maintenance, availability, allocation, trips, tickets and complaints. Predictions and recommendations are derived from synthetic data |

BMTC does not publish ridership, ticketing, fleet or staff data. No synthetic value is presented as real: the UI shows provenance chips (D35), and `05_synthetic_defaults.sql` and `config.yaml` state that their values are assumptions.

## Generation pipeline, in dependency order (`datagen/bmtc_datagen/generate.py`)

1. **Configuration.** `config.yaml` (seed `20260601`, 2026-06-01 to 2026-11-30, 183 days); bus type and fare slabs parsed from `05_synthetic_defaults.sql`.
2. **Reference load.** `route_id` = selection rank (1–20); `stop_id` 1–767 in `gtfs_stop_id` order. Layover = max(10 min, 10 % of the round trip); cycle C = round trip + layover.
3. **Planning.** Trips per bus per day = 2·⌊1080 / C⌋ (05:00–23:00); minimum service m = max(1, ⌈C / H_max⌉) (N3); planned buses per route = max(m, ⌈GTFS weekday trips / trips per bus⌉) → **215 in total**.
4. **Fleet and staff.** ⌈215 × 1.10⌉ = **237 buses** (`SYN-BUS-0001…0237`, type 1, depot 1, ACTIVE, commissioned 2016–2025) and ⌈237 × 2 shifts × 1.25⌉ = **593 drivers + 593 conductors**. Only drivers have a licence (valid to 2030–2034); each person has a weekly day off used only by the generator.
5. **Maintenance.** A one-day scheduled service when (day index + bus_id) mod 30 = 0 (₹3,000–9,000), plus breakdowns with daily probability 0.008 lasting 1 + Poisson(0.8) days, never overlapping (₹2,000–25,000): **1,443 + 316 = 1,759 records**.
6. **Demand model** (below) and static route patterns: stop offsets scaled to the GTFS running time, boarding and destination weights.
7. **Month by month:** daily allocation and crew roster, routes simulated in parallel worker processes, and a monthly planner move of up to 2 buses towards the most crowded route.
8. **Identifiers and output.** `trip_id` is assigned after sorting by (date, route, direction, departure, bus); ticket rows are keyed to it. CSV files, `manifest.json` (rows and SHA-256 per file) and `complaints.jsonl` are written.

**Reproducibility.** Every random stream is `SeedSequence([seed, stage, keys…])` with 11 named stages, so results do not depend on processing order or worker count; the same seed gives byte-identical files (tested).

## Daily demand model (`demand.py`)

$$ D_{r,d} = \mathrm{Base}_r \cdot \mathrm{DOW}_{p(r),\,\mathrm{wd}(d)} \cdot e^{u_{r,d}}, \qquad u_{r,d} = 0.6\,u_{r,d-1} + \eta,\quad \eta \sim N(0, \sigma_r^2) $$

Base_r = planned weekday trips × 40 seats × 1.55 (turnover) × f_r, with route factor f_r ~ U(0.80, 1.30): some routes are busier than their timetable, which causes persistent overcrowding; σ_r ~ U(0.05, 0.09). Each route has a day-of-week profile chosen by its far terminal: IT_CORRIDOR (6 routes, e.g. `[1.00, 1.03, 1.03, 1.02, 0.96, 0.58, 0.45]` Mon–Sun), CITY (9), SUBURBAN (4) or AIRPORT (1). The AR(1) term (φ = 0.6) makes busy days follow busy days, so lags carry information. The realised count is Poisson around D (realised/expected = 1.0002). No holidays, no seasonality (D11).

## From demand to trips, boardings and loads (`simulate.py`)

- **Schedule (D16, D27).** n allocated buses run round trips at an even headway C/n in each direction, 05:00–23:00 (≈ 3,371 trips/day). The real timetable sizes the fleet but is not replayed.
- **Time of day.** Demand splits 50/50 by direction; arrivals follow a base level plus morning and evening Gaussian peaks (FROM_TTMC morning, TO_TTMC evening; damped × 0.4 with a midday bump at weekends).
- **Stops.** Lognormal boarding weights (first stop × 6, none at the last); destination j > i drawn ∝ attractiveness_j · exp(−(j − i)/decay), decay = max(3, 0.5·S). Arrivals between bus passings are Poisson, split by a multinomial draw.
- **Capacity.** A bus boards up to the **crush capacity of 80**; if full, a hypergeometric draw picks who boards and the rest wait for the next bus (no `left_behind`, D2). The day's last trip takes everyone left; over-crush last trips counted: **0**. So **boardings = demand**.
- **Per trip** `total_boarded` and `max_onboard`; delay Gamma(2, 1.5) min; running time = GTFS × 1.12 (peak) or × 0.97 × lognormal noise; crew from the bus's shift (before/after 14:00).
- **Tickets.** Stop intervals travelled are mapped to a fare slab; each slab count is split REGULAR/SHAKTI/PASS by service-type shares (Ordinary 0.47/0.43/0.10, Vajra 0.88/0/0.12, Vayu Vajra 0.95/0/0.05); revenue = count × fare for REGULAR, else 0; only non-zero cells become rows.

## Allocation, crew and complaints

- **"Current practice" allocation (D18, `fleet.Planner`).** Buses 1–215 get a home route; 216–237 are spares that replace unavailable buses. Monthly, up to 2 buses move from the route with the fewest standees per bus-day to the one with the most (never below minimum service). 215 × 183 = **39,345 rows**, deliberately imperfect so the optimizer can improve on it.
- **Crew roster.** One driver and one conductor per (bus, shift), 2 shifts, nobody on their day off or twice a day; the pool rotates with the date. `trip.conductor_id` allows NULL but is never NULL.
- **Complaints (MongoDB).** Per trip ~ Poisson(0.0006 + 0.0004 × standing + 0.006 × [delay > 10 min]). Category OVERCROWDING with probability min(0.9, 0.3 + standing/40) when there are standees, DELAY with 0.7 when late, else one of 7 others. Status ≈ 70 % resolved, 15 % in progress, rest open (verified 438 / 97 / 88); created 0.2–48 h after the trip with trip, bus and route references: **623 documents**.
