# Synthetic Data Design (Milestone 2)

How `datagen/` produces six months (1 Jun – 30 Nov 2026) of internally consistent, reproducible
operational data for the 20 reference routes. **All operational data is synthetic.** Only the
network (routes, stops, stop order, running times, timetable) is real reference data.

- Code: `datagen/bmtc_datagen/` · parameters: `datagen/config.yaml` · capacities and fares:
  `db/mysql/init/05_synthetic_defaults.sql` (read by the generator, so DB and data always agree)
- Reproducibility: one global seed; every random draw is keyed by *(seed, stage, route, direction,
  day)*, so output is byte-identical regardless of processing order or number of workers (tested).
- Validation: [`DATA_VALIDATION_REPORT.md`](DATA_VALIDATION_REPORT.md) (39 checks, all passing).

## 1. Generation pipeline

| Step | Output | Key rule |
|---|---|---|
| Reference load | routes, stops, stop patterns, timetable | Real data (Milestone 1b), unchanged |
| Policy | service hours 05:00–23:00, max headway (Ordinary 30, Vajra 40, Vayu Vajra 60 min), 5 time bands, layover = max(10 min, 10 % of round trip) | Synthetic policy values |
| Planned buses | per route: buses needed to run the **real weekday timetable**, at least the minimum-service policy (N3) | 215 planned buses |
| Fleet & staff | 237 buses (+10 % spares) of the single bus type; 593 drivers + 593 conductors, each with a weekly day off | Synthetic identities (`SYN-…`) |
| Maintenance | one-day service every 30 days per bus (staggered); breakdowns with 0.8 %/day probability, lasting 1 + Poisson(0.8) days | Loaded as `maintenance_record`; the DB trigger derives `bus_availability` |
| Daily allocation | "current practice" planner: each bus keeps its home route; spares replace unavailable buses; each month up to 2 buses move from the least to the most crowded route | Deliberately imperfect, so the optimizer has something to improve |
| Trips | from each day's allocation (below) | ~3,370 trips/day |
| Passengers | demand model + stop-level simulation (below) | 35.9 M passengers |
| Tickets | aggregated per trip × fare category × fare slab | D4, D14 |
| Complaints | MongoDB documents, rate driven by crowding and delays | ~1,000 |

## 2. How passenger demand is generated

Daily demand for route *r* on date *d* (a latent mean; the realised count is Poisson around it):

```
D[r,d] = Base[r] · DOW[profile(r), weekday(d)] · exp(u[r,d])
u[r,d] = 0.6 · u[r,d−1] + η,   η ~ N(0, σ_r²),  σ_r ∈ [0.05, 0.09]
Base[r] = planned weekday trips[r] × 40 seats × 1.55 × f_r,   f_r ∈ [0.80, 1.30]
```

- **Route variation.** `f_r` is a fixed per-route factor: some routes are busier than their
  timetable suggests, others quieter. This mismatch is what creates persistent overcrowding on
  some routes. Each route also has its own noise level `σ_r`.
- **Weekday / weekend.** Each route belongs to a demand profile chosen by its far terminal
  (synthetic classification): `IT_CORRIDOR` (ITPL, Kadugodi, Tin Factory, Hebbal), `CITY`,
  `SUBURBAN`, `AIRPORT`. Each profile has seven day-of-week multipliers, including a Friday
  uplift and lower Saturday and Sunday demand (much lower on IT routes, higher on the airport
  route). No public holidays or seasonality (D11).
- **Day-to-day persistence.** The AR(1) term `u` makes busy days tend to follow busy days, so
  lagged demand is genuinely informative for forecasting.

## 3. How demand varies by time of day and direction

- Demand is split 50/50 by direction. Arrival intensity over the day is a base level plus a
  morning and an evening Gaussian peak. The direction *away from* the TTMC (`FROM_TTMC`) has the
  strong morning peak; the direction *towards* the TTMC has the strong evening peak (mirror image).
- At weekends the peaks are damped (× 0.4) and a midday bump is added.
- Time bands (`EARLY`, `AM_PEAK`, `MIDDAY`, `PM_PEAK`, `LATE`) are used only to describe and
  evaluate crowding (D1); buses never change route during the day.

## 4. How trips, boarding, alighting and maximum onboard are simulated

**Trips.** With *n* buses on a route, each direction runs at an **even headway of cycle / n**.
Bus *j* leaves the TTMC at `05:00 + j·cycle/n` and every cycle after that, with the real scheduled
running time per direction and half the layover at each end, until 23:00. A bus whose return trip
in this rhythm can start at 05:00 or later begins the day at the far terminal (parked there
overnight), so both directions have service from the start. This matches the optimizer's
assumption of `band minutes / cycle` trips per bus. *(Fixed in Milestone 4: the first version
alternated start terminals by bus index, which bunched departures whenever a route had an odd
number of buses; see D27.)*

**Passengers**, per route, direction and day, in departure order:

1. **Arrivals.** At each stop, passengers arrive between consecutive bus passings, in proportion
   to the time-of-day intensity and a stop weight (lognormal, origin terminal heavier). Each stop's
   intensity is spread over the hours that stop is actually served, so no demand is lost.
2. **Destinations.** Each passenger picks a destination further along the pattern, weighted by
   stop attractiveness (the end terminal is heavier) and a decay with distance (mean ride about
   half the pattern).
3. **Boarding and alighting.** At each stop, passengers for that stop alight, then waiting
   passengers board.
4. **Outputs.** `total_boarded` = passengers who boarded the trip; `max_onboard` = highest load
   between stops. Each boarding's stop-interval count gives its fare slab.

Implementation: a vectorised fast path computes the whole trip at once when the load never reaches
crush capacity (over 99 % of trips). Otherwise the trip is simulated stop by stop.

## 5. Capacity limits and waiting passengers (D2)

- A bus boards passengers only up to its **crush capacity (80)**. If more are waiting, a random
  subset boards and the rest **wait at the same stop for the next bus in the same direction**.
- Every generated passenger boards exactly once. **Daily boardings equal daily realised demand
  exactly** (checked for every route-day), so `total_boarded` is a clean measure of demand.
- The last bus of the day takes everyone still waiting; in the final dataset this never exceeds
  crush capacity (0 cases).
- Standing passengers = `max(0, max_onboard − 40 seats)`, derived in `v_trip_load`.
- Not modelled: extra waiting time, and passengers giving up or switching to other transport.

## 6. Result at a glance

| Measure | Value |
|---|---|
| Trips / passengers | 616,914 trips · 35.9 M passengers |
| Peak-band trips with standees | 18.0 % overall; 35 % morning away from TTMC, 31 % evening towards TTMC |
| Midday and late trips with standees | < 1 % |
| Share of trips with standees by route | 2.1 % – 14.9 % |
| Trips where capacity was binding | 1,471 (0.2 %) |

## 7. Columns useful for ML demand prediction (Milestone 3)

**Target:** `daily_route_demand.total_boarded`, the total boardings per route and day (3,660 rows).

**Available at prediction time** (forecast made at the end of day *d−1* for day *d*):

| Feature | Source |
|---|---|
| Route identity and static attributes (service type, distance, round-trip time, stops) | `route`, `route_stop` |
| Day of week, weekend flag | `calendar_date` |
| Lagged demand: *d−1*, *d−7*, rolling 7-day mean, same-weekday mean of the last 4 weeks | `daily_route_demand` (dates < *d* only) |
| Lagged crowding: standee-trips, overcrowded trips, peak load up to *d−1* | `daily_route_demand` |

**Known only after the day (never features for day *d*):** `trips_operated`, `buses_allocated`,
`peak_max_onboard`, `standee_trips`, `overcrowded_trips` of day *d*; trip times and loads;
tickets and revenue; complaints; breakdowns that occur on day *d*.

**Excluded to avoid circularity or leakage:**

- The allocation for day *d*. In operation it will be *decided from* the forecast, so it cannot be
  an input. In this simulation demand does not depend on supply anyway.
- `datagen/output/_demand_truth.csv` (the generator's latent expected demand) and
  `config.yaml` parameters (route factors, profiles). These are ground truth, used only for
  validation.

**Honest ceiling.** Realised demand contains AR(1) noise (σ ≈ 5–9 % per day) and Poisson noise
that no model can predict from the past. A forecast error of a few percent is the realistic floor.
Accuracy on this data shows that the pipeline recovers the generator's structure, not that it
would predict real BMTC demand.

## 8. Main simplifications

Single bus type; trips generated from the allocation rather than the exact GTFS departure times
(the real timetable sizes the plan); fixed scheduled running times plus random delays; one
driver and one conductor per bus per shift; 50/50 direction split; templated complaint text.
See also [`LIMITATIONS.md`](LIMITATIONS.md).
