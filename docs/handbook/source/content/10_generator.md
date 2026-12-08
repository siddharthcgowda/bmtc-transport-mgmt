# The synthetic operations generator {#generator}

The generator (`datagen/`, package `bmtc_datagen`) turns 20 real routes into six months of plausible operations: a fleet, staff, maintenance, a daily allocation that imitates a human planner, every trip, every passenger's boarding and alighting, aggregated tickets and passenger complaints. It produces 616,914 trips and 35.87 million boardings in a few minutes, reproducibly.

This chapter is long because the generator is the least familiar component for most readers: it is a small **discrete-event simulation** with a statistical demand model. Each section gives the mathematics, a worked example with real numbers, and the code.

## Commands

```bash
python -m bmtc_datagen generate     # writes datagen/output/*.csv, complaints.jsonl, manifest.json
python -m bmtc_datagen load         # bulk-loads MySQL (triggers active) and MongoDB, refreshes summaries
python -m bmtc_datagen validate     # 39 checks; writes docs/DATA_VALIDATION_REPORT.md
```

All assumptions live in `datagen/config.yaml`. Capacities and fare slabs are **not** in that file: the generator parses them from `db/mysql/init/05_synthetic_defaults.sql` with regular expressions (`common.load_synthetic_defaults`), so the database and the generated data can never disagree. The loader double-checks by comparing the database rows with the parsed values before loading.

## Reproducible randomness

Every random number comes from a generator created like this:

```python
STAGES = {name: i for i, name in enumerate(
    ["fleet", "staff", "maintenance", "route_factor", "demand_noise", "stop_weights",
     "passengers", "operations", "tickets", "complaints", "planner"])}

def rng(seed: int, stage: str, *keys: int) -> np.random.Generator:
    """Independent, reproducible generator for one stage and key tuple."""
    return np.random.default_rng(np.random.SeedSequence([seed, STAGES[stage], *[int(k) for k in keys]]))
```

`SeedSequence` hashes the entropy list `[20260601, stage, key1, key2, …]` into a high-quality seed. So the passengers on route 7, direction 0, on 15 August come from `rng(seed, "passengers", 7, 0, day_ordinal)`, no matter which process simulates that route-day, in which order, or whether you simulate one month or six.

> [!KEY] Key the randomness by *what* is being drawn, not *when*
> A single global random generator makes results depend on the order of draws: parallelise the simulation, or add one draw early on, and every later number changes. Deriving a fresh generator from (seed, purpose, identifiers) makes each draw independent of execution order. This is what allows the generator to run in parallel processes and still produce byte-identical output — verified by SHA-256 hashes of every output file in `manifest.json`.

## Step 1 — planning quantities from the real timetable

For each route the generator computes (`fleet.py`):

$$ \text{layover} = \max(10, \text{round}(0.1 \cdot RT)), \qquad C = RT + \text{layover}, \qquad m = \max(1, \lceil C / H_{\max} \rceil), $$

$$ \text{tpb} = 2 \lfloor 1080 / C \rfloor, \qquad \text{plan} = \max\left(m,\ \left\lceil \frac{\text{weekday GTFS trips}}{\text{tpb}} \right\rceil\right). $$

`tpb` (trips per bus) is how many one-way trips a bus can make in the 18-hour service day; `plan` is how many buses the route needs to run its **real** weekday timetable — but never fewer than the policy minimum.

| Route | Service | RT | Layover | C | m | tpb | Weekday trips | Plan |
|---|---|---|---|---|---|---|---|---|
| 375-D | Ordinary | 67.3 | 10 | 77.3 | 3 | 26 | 434 | 17 |
| 410-FA | Ordinary | 106.4 | 11 | 117.4 | 4 | 18 | 346 | 20 |
| 600-F | Ordinary | 161.8 | 16 | 177.8 | 6 | 12 | 323 | 27 |
| V-500CA | Vajra | 135.3 | 14 | 149.3 | 4 | 14 | 282 | 21 |
| 12 | Ordinary | 52.6 | 10 | 62.6 | 3 | 34 | 118 | 4 |
| KIA-5 | Vayu Vajra | 267.3 | 27 | 294.3 | 5 | 6 | 63 | 11 |

> [!EX] Planning 375-D
> $C = 67.3 + 10 = 77.3$ minutes. $\lfloor 1080 / 77.3 \rfloor = 13$ cycles, so $\text{tpb} = 26$. The real weekday timetable has $209 + 225 = 434$ trips, so the route needs $\lceil 434 / 26 \rceil = \lceil 16.7 \rceil = 17$ buses, well above the policy minimum of 3. Route 12 is the opposite: its timetable needs only 4 buses, barely above its minimum of 3.

The 20 routes plan to **215 buses**. The fleet adds a 10 % spare margin: $\lceil 215 \times 1.1 \rceil = 237$ buses.

## Step 2 — the fleet, staff and maintenance

- **Buses** `SYN-BUS-0001 … SYN-BUS-0237`, one type, commissioned on random dates between 2016 and 2025.
- **Staff**: per role, $\lceil 237 \times 2 \text{ shifts} \times 1.25 \rceil = 593$ drivers and 593 conductors (1,186 staff), each with a fixed weekly day off. The 25 % margin covers days off.
- **Maintenance**: a one-day scheduled service every 30 days per bus, staggered by bus id (`(k + bus_id) % 30 == 0`), plus random breakdowns with daily probability 0.008 and duration $1 + \text{Poisson}(0.8)$ days, never overlapping a service. That produces 1,759 maintenance records.

## Step 3 — the historical planner (current practice)

The data must contain a *historical* allocation for the optimizer to improve on. The `Planner` class imitates a reasonable but imperfect human (decision D18):

- each route gets its planned number of **home** buses (assigned in bus-id order), and the remaining 22 are spares;
- each day, a home bus that is unavailable is replaced by the first available spare;
- at the end of each month, the planner moves **up to 2 buses** from the least crowded route (measured as standees per bus-day) to the most crowded, never taking a route below its minimum.

```python
def adjust_month(self, month: str, standee_per_bus: dict[int, float]) -> None:
    moves = []
    for _ in range(self.cfg["planner"]["monthly_moves"]):
        donors = [r for r in self.route_ids if len(self.home[r]) > self.min_service[r]]
        if not donors:
            break
        src = min(donors, key=lambda r: (standee_per_bus.get(r, 0.0), r))
        dst = max(self.route_ids, key=lambda r: (standee_per_bus.get(r, 0.0), -r))
        if src == dst or standee_per_bus.get(dst, 0.0) <= standee_per_bus.get(src, 0.0):
            break
        bus = self.home[src].pop()
        self.home[dst].append(bus)
        moves.append((src, dst, bus))
        standee_per_bus[dst] = standee_per_bus[dst] * (len(self.home[dst]) - 1) / len(self.home[dst])
```

Notice the last line: after moving a bus, the planner *approximates* the destination's new crowding by scaling it down in proportion to its larger fleet, so that the second move of the month may go elsewhere. The deterministic tie-breaks (`(value, r)` and `(value, -r)`) make the planner's choices reproducible.

Over five months the planner adapts partially. KIA-5, for example, starts with 11 buses (its timetable needs them, but the airport route's synthetic demand is modest) and loses 4 of them to crowded routes by November. This is the "current practice" baseline used in Chapter 12; it is deliberately a *plausible* planner, so that improvements over it are meaningful.

## Step 4 — daily demand

### The model

For route $r$ on day $d$, the latent expected number of passengers is

$$ D_{r,d} = \text{Base}_r \cdot \text{DOW}_{p(r)}(\text{weekday}(d)) \cdot e^{u_{r,d}}, \qquad u_{r,d} = 0.6\, u_{r,d-1} + \eta_{r,d}, \quad \eta_{r,d} \sim N(0, \sigma_r^2). $$

- **Base demand** $\text{Base}_r = \text{plan}_r \times \text{tpb}_r \times 40 \times 1.55 \times f_r$: the seats the planned weekday service offers, times a load factor of 1.55 (on average each seat is used by 1.55 passengers per trip because people board and alight along the route), times a **route factor** $f_r \sim U(0.8, 1.3)$. The route factor deliberately creates a mismatch between where buses are planned and where demand is: some routes have more demand than their timetable suggests, others less. Without it there would be nothing for the optimizer to fix.
- **Day-of-week multipliers** depend on the route's **profile** — IT_CORRIDOR (routes to ITPL, Hebbal), CITY, SUBURBAN or AIRPORT. IT corridors drop to 45 % on Sundays; the airport route *rises* on Fridays and weekends.
- **AR(1) noise** $u$: each day's deviation keeps 60 % of yesterday's deviation and adds a fresh shock with a route-specific $\sigma_r \sim U(0.05, 0.09)$. This creates **persistence** — a busy day tends to be followed by a busy day — which is exactly the signal the ML model's `lag_1` and `deviation_1` features can exploit. The noise is multiplicative ($e^u$), so demand stays positive.

@fig demand_dow.png | Configured day-of-week multipliers per route profile. | 0.85

@fig ar1.png | The multiplicative noise exp(u) over 120 days, with and without persistence. With φ = 0.6 (blue) busy and quiet days cluster; with independent noise (grey) they do not. | 0.9

The realised number of passengers is then Poisson-distributed around $D_{r,d}$ (Step 6), and validation confirms that realised totals match the latent expectation to within 0.02 % over the whole period.

```python
for r in routes.itertuples():
    rid = int(r.route_id)
    g = rng(seed, "route_factor", rid)
    factor[rid] = float(g.uniform(lo, hi))
    sigma[rid] = float(g.uniform(slo, shi))
    weekday_trips = planned_buses[rid] * trips_per_bus[rid]
    base[rid] = weekday_trips * seats * dm["load_factor"] * factor[rid]
    dow = dm["day_of_week"][profiles[rid]]
    noise = rng(seed, "demand_noise", rid)
    u = 0.0
    for d in dates:
        u = dm["ar1_phi"] * u + noise.normal(0.0, sigma[rid])
        rows.append((rid, d, base[rid] * dow[d.weekday()] * float(np.exp(u))))
```

The latent expected demand is written to `_demand_truth.csv` — and the ML code is explicitly forbidden from using it (the features module says so in its docstring). Its only use is to check the generator.

> [!EX] Base demand of 375-D
> $\text{plan} \times \text{tpb} = 17 \times 26 = 442$ weekday trips. $442 \times 40 \times 1.55 = 27{,}404$ passengers before the route factor; with a route factor of, say, 1.1, about 30,000 passengers on an average weekday.

### Time of day and direction

Within a day, demand is split equally between directions and spread over time by an **intensity curve** per profile: a base level plus two Gaussian peaks,

$$ \lambda(t) = b + w_{\text{am}}\, e^{-\frac{1}{2}\left(\frac{t - c_{\text{am}}}{s_{\text{am}}}\right)^2} + w_{\text{pm}}\, e^{-\frac{1}{2}\left(\frac{t - c_{\text{pm}}}{s_{\text{pm}}}\right)^2}. $$

For IT_CORRIDOR: base 0.30, a morning peak at 08:30 (width 1.1 h, weight 1.00) and an evening peak at 18:18 (width 1.3 h, weight 0.35). The FROM_TTMC direction uses these weights; TO_TTMC **mirrors** them (the evening peak gets the larger weight), because the people who leave in the morning come back in the evening. On weekends the peaks are damped to 40 % and a midday bump is added. The curve is zero outside 05:00–23:00, and its normalised cumulative integral (a CDF on a minute grid, computed with the trapezoid rule) tells the simulator what share of the day's passengers arrives in any time window.

### Where passengers board and alight

Each stop gets a random **lognormal** origin weight and destination attractiveness ($\sigma = 0.6$), so some stops are busy and others quiet. The first stop's boarding weight is multiplied by 6 (the TTMC is a major interchange), nobody boards at the last stop, and the last stop's attractiveness is multiplied by 5. A passenger boarding at stop $i$ chooses destination $j > i$ with probability

$$ P(j \mid i) \propto a_j \, e^{-(j - i)/\delta}, \qquad \delta = \max(3,\ 0.5 \times \text{number of stops}), $$

so short trips are more likely than long ones, but attractive destinations pull passengers further.

## Step 5 — the schedule: even headways (and the D27 bug)

Given $n$ buses on a route for a day, `bus_trips` builds every departure. Bus $j$ (in sorted order) has a **phase** of $j \cdot C/n$ and leaves the TTMC at $\text{start} + j\,C/n + kC$ for $k = 0, 1, 2, \ldots$; it leaves the far terminal half a layover after arriving there. Each direction therefore has a regular headway of $C/n$.

@fig schedule.png | Time–distance diagrams for five buses. Left: even phases give a regular headway in both directions (after the D27 fix). Right: an illustration of uneven, bunched departures. | 0.98

```python
for j, bus in enumerate(sorted(buses)):
    phase = start + j * cycle / n
    back = phase + f + half - cycle            # far-terminal departure one cycle earlier
    if back >= start and back + t <= end:
        out["TO_TTMC"].append((back, bus))      # this bus starts the day at the far terminal
    k = 0
    while True:
        dep = phase + k * cycle
        if dep + f > end:
            break
        out["FROM_TTMC"].append((dep, bus))
        ret = dep + f + half
        if ret + t > end:
            break
        out["TO_TTMC"].append((ret, bus))
        k += 1
```

A subtle detail: a bus whose far-terminal departure "one cycle earlier" falls inside service hours starts the day **at the far terminal** (parked there overnight) and runs that trip first, so the TO_TTMC direction also has service from 05:00 rather than waiting for the first bus to arrive from the TTMC.

> [!WARN] The D27 bug: bunching from alternating terminals
> The first version of the scheduler alternated start terminals by bus index (even buses from the TTMC, odd buses from the far end). With an even number of buses this looked fine. With an **odd** number it produced bunched departures — gaps of about 4 and 12 minutes alternating instead of an even spacing — because the two groups had different sizes. Simulated crowding then depended on whether a route's bus count was odd or even: an artefact, not operations. It was discovered in Milestone 4 while validating the optimizer, because the artefact distorted the backtest that compares allocations by their simulated crowding. The fix was the even-phase rhythm above; the whole dataset was regenerated (all checks still pass) and the models retrained (results essentially unchanged). The lesson: validate a simulator against the *properties* it should have — here, monotonicity (more buses never means more crowding) — not just against summary statistics.

## Step 6 — passengers, boarding and crush capacity

`simulate_route_day` processes each direction's trips in departure order. For trip $k$ and stop $s$:

1. **Arrivals.** The passengers who arrive at stop $s$ between the previous bus's passing and this bus's passing are Poisson with mean

$$ \mu_{k,s} = D_{\text{dir}} \cdot w_s \cdot \big(F(\text{pass}_{k,s}) - F(\text{pass}_{k-1,s})\big) / \text{served}_s, $$

   where $D_{\text{dir}}$ is the direction's daily demand, $w_s$ the stop's boarding weight, $F$ the intensity CDF, and $\text{served}_s$ renormalises over the hours the stop is actually served (passengers plan around the timetable).

2. **Destinations.** The arrivals at each stop are split over destinations with a **multinomial** draw from $P(j \mid s)$, giving a matrix `arrivals[k]` of shape (stops × stops).

3. **Boarding.** Waiting passengers `want = arrivals[k] + queue` (the queue holds anyone left behind by the previous bus). The load profile along the route is the cumulative boardings minus cumulative alightings.
   - **Fast path**: if the peak load would not exceed crush capacity (80), everyone boards. This is the common case and is fully vectorised.
   - **Constrained path**: otherwise, the trip is simulated stop by stop. At each stop the bus has `crush − onboard` free places; if more people are waiting, the ones who board are chosen with a **multivariate hypergeometric** draw (a random subset, without replacement, preserving their destinations), and the rest stay in the queue for the next bus (decision D2).

4. **Recording.** `total_boarded`, `max_onboard`, the standees `max(0, peak − 40)`, a gamma-distributed departure delay and a running time scaled by a peak/off-peak factor.

5. **Tickets.** The boarded matrix gives each passenger's number of stop intervals ($j - i$); a lookup array maps intervals to fare slabs; a multinomial split assigns REGULAR / SHAKTI / PASS by the service's shares (Shakti only on Ordinary services); revenue is the slab fare for REGULAR and zero otherwise.

@fig load_profile.png | Load along one trip: boardings and alightings at each stop and the load on board after each stop. 51 passengers board in total but at most 31 are on board at once, because seats are reused as passengers alight; the ratio max_onboard / total_boarded is what the optimizer calls α. | 0.9

The simulation asserts two **conservation laws** at the end of every route-day: nobody is left waiting after the last bus (the last trip always takes everyone, and such over-crush last trips are counted and must be zero), and the number of boardings equals the number of arrivals. Every generated passenger boards exactly once, so **daily boardings equal daily demand** — a clean target for the ML model.

> [!NOTE] Why passengers wait rather than give up
> Real passengers left behind may take another route, an auto-rickshaw, or not travel. Modelling that would make observed boardings depend on supply — and the forecasting target would then be partly a function of the allocation the optimizer is about to change (a feedback loop). Decision D2 keeps demand independent of supply: crowding appears as standees and as passengers carried by the next bus, but nobody disappears.

## Step 7 — complaints

Each trip generates complaints as a Poisson count with rate

$$ \lambda = 0.0006 + 0.0004 \times \text{standees} + 0.006 \times [\text{delay} > 10 \text{ min}], $$

so crowded and late trips generate more. The category is OVERCROWDING with probability rising with standees, DELAY for late trips, otherwise a random other category. 70 % are resolved, 15 % in progress, the rest open; each has a status history with plausible timestamps and a tracking code. The result is 623 synthetic complaints with `data_origin: "synthetic"`, referencing real trip, bus and route ids.

## Parallelism and determinism

The simulation of each month is distributed over CPU cores:

```python
ctx = mp.get_context("spawn")
with ctx.Pool(workers or mp.cpu_count(), initializer=_init, initargs=(state,)) as pool:
    for mi, (y, m) in enumerate(months):
        ...                                         # planner allocates each day of the month
        for rid, results in pool.imap_unordered(_worker, sorted(per_route.items())):
            ...                                     # collect trips, tickets, standees
        planner.adjust_month(...)                   # uses this month's crowding
```

- The month is the unit of parallel work because the planner's monthly adjustment needs the month's results before the next month can be allocated.
- Each worker simulates all days of one route for the month. Because every random draw is keyed by (route, direction, day), `imap_unordered` may return routes in any order without changing any number.
- The `spawn` start method gives each worker a clean interpreter (safer than `fork` with threaded libraries); the static route data is sent once through the pool initializer.
- **Trip ids** are assigned only after all results are collected, by sorting trips on (date, route, direction, scheduled departure, bus) — so ids are deterministic too.
- `manifest.json` records every file's row count and SHA-256 hash, the planner's monthly moves, and simulation statistics.

## Loading and validation

Chapter 7 described the loader: truncate, `LOAD DATA LOCAL INFILE` in foreign-key order with triggers active, check warnings and row counts, refresh the summaries. Because triggers stay active, the database re-validates the generated data: every allocation must be for an available, compatible bus (maintenance is loaded *before* allocations so that availability rows exist), every trip must match its allocation and crew roles.

`python -m bmtc_datagen validate` then runs **39 checks** and writes `docs/DATA_VALIDATION_REPORT.md`. They fall into four groups:

| Group | Examples |
|---|---|
| Row counts | each of the 15 loaded tables matches the manifest |
| Conservation and integrity | every passenger boards exactly once; realised/expected demand ratio within 1 % (observed 1.0002); no over-crush trips; ticket counts reconcile with boardings (`v_trip_ticket_mismatch` empty); revenue = tickets × fare; Shakti only on Ordinary; no stale allocation conflicts; no driver on two buses a day; no trips by buses in maintenance |
| Policy | every route has a bus every day; the historical allocation meets minimum service on all 3,660 route-days |
| Plausibility | weekend/weekday ratios match the configuration per profile; peak-band trips with standees between 10 % and 45 % (observed **18.0 %**); midday/late trips rarely crowded (0.8 %); crowding differs between routes (2.1 % – 14.9 %); band profiles sum to 1; complaints reference real trips |

| Generated output | Rows |
|---|---|
| `trip` | 616,914 |
| `trip_ticket_summary` | 7,652,194 |
| `daily_allocation` | 39,345 |
| `maintenance_record` | 1,759 |
| `staff` | 1,186 |
| passengers (boardings) | 35,870,891 |
| complaints (MongoDB) | 623 |

The peak-band standee share of 18 % hides a strong directional pattern: 35.3 % of AM-peak trips *away from* the TTMC and 30.6 % of PM-peak trips *towards* it have standees — the commuter flow the demand model was designed to produce, and the reason crowding is evaluated per direction (N1).

> [!Q] Check your understanding
> 1. Why would a single `np.random.default_rng(seed)` shared by all workers make the output non-reproducible?
> 2. What is the role of the route factor $f_r$? What would the optimizer find if it were always 1?
> 3. Why does the simulator use a multivariate hypergeometric draw when a bus is full, rather than letting the first passengers in the queue board?
> 4. How did the D27 bug manifest, and which property check would have caught it earlier?
