# Bus allocation with integer linear programming {#optimizer}

This chapter derives the optimizer from scratch. It starts with the question the administrator asks — *how many buses should each route get tomorrow, and which ones?* — builds a model of crowding from the forecast, writes the integer program, explains each modelling trick (linearisation, big-M, two stages, symmetry breaking, the uneven-loading term), and ends with how the recommendation was validated against current practice. The code is `optim/bmtc_optim/` (about 890 lines); the formulation also appears in `docs/OPTIMIZER_METHODOLOGY.md`.

## From a daily forecast to band loads

The forecast gives one number per route: $\hat D_r$, tomorrow's total boardings. Crowding, however, happens in specific time bands and directions — the AM peak away from the TTMC, the PM peak towards it. The optimizer turns the daily number into a **load** for each route $r$, band $b$ and direction:

$$ L_{r,b,\text{dir}} = \hat D_r \cdot h_{r,b,\text{dir}} \cdot \alpha_{r,b,\text{dir}}. $$

- $h$ (from `route_band_profile.demand_share`) is the share of the route's daily boardings that happen in this band and direction. $\hat D_r \cdot h$ = expected boardings in the band and direction.
- $\alpha$ (`critical_load_ratio`) converts boardings into **peak load**: over the band's trips, $\sum \text{max\_onboard} / \sum \text{total\_boarded}$. Because passengers alight along the route and their seats are reused, a trip's peak load is smaller than its boardings (the load-profile figure in Chapter 10 had 51 boardings and a peak of 31, $\alpha = 0.61$).

So $L$ is the **expected sum, over the band's trips, of each trip's peak load**. Both $h$ and $\alpha$ are refreshed from the 28 days before the target date by `sp_refresh_route_profiles` (decision D23) — only information available before the target day is used.

### Capacity offered by a bus

A bus on route $r$ completes one cycle every $C_r$ minutes, running one trip in each direction per cycle. Within band $b$ it therefore makes

$$ \tau_{r,b} = \frac{\text{minutes of band } b \text{ inside service hours}}{C_r} $$

trips per direction. The AM peak is 210 minutes (07:00–10:30); for 375-D, $\tau = 210/77.3 = 2.72$. If $n$ buses with 40 seats serve the route, the band offers $40 \cdot \tau \cdot n$ **seat-trips** per direction.

### Expected standees

If every trip in the band carried the average load, the expected standee-trips would be

$$ \text{standees}_{r,b,\text{dir}}(n) = \max\left(0,\ L_{r,b,\text{dir}} - 40\,\tau_{r,b}\, n\right). $$

> [!EX] An illustrative band (assumed h and α)
> Route 375-D, AM peak, away from the TTMC. Suppose the profile says $h = 0.12$ and $\alpha = 0.65$. With the forecast $\hat D = 25{,}228$: $L = 25{,}228 \times 0.12 \times 0.65 \approx 1{,}968$ passenger-peaks. With 17 buses: seat-trips $= 40 \times 2.72 \times 17 \approx 1{,}847$, so the plain model expects $1{,}968 - 1{,}847 = 121$ standee-trips. An 18th bus adds $40 \times 2.72 \approx 109$ seat-trips and cuts that to 12. A 19th bus would remove only the remaining 12 — diminishing returns.

## The uneven-loading term (decision D22)

The formula above has a blind spot. Trips in a band are **not** equally full: the 08:15 bus is fuller than the 07:05 bus. If the average trip has 38 passengers at its peak, the plain model sees no standees — but half the trips may carry 45 and the other half 31, and those 45-passenger trips have 5 standees each.

The fix is a **sample-average approximation**. From the same 28-day window, the optimizer computes, for each route, band and direction, the distribution of a trip's peak load *relative to the average* of its band that day, and takes $J = 20$ quantiles $\rho_1, \dots, \rho_{20}$ (rescaled so their mean is exactly 1, keeping the total load unchanged):

```python
cur.execute("""SELECT route_id, band_id, direction,
                      max_onboard / NULLIF(AVG(max_onboard) OVER (PARTITION BY route_id, cal_date, band_id, direction), 0)
                 FROM v_trip_load WHERE cal_date BETWEEN %s AND %s AND band_id IS NOT NULL""", (start, end))
...
probs = (np.arange(n_quantiles) + 0.5) / n_quantiles          # 0.025, 0.075, ..., 0.975
q = np.quantile(g.rel.astype(float).to_numpy(), probs)
out[(r, b, d)] = tuple(float(x) for x in q / q.mean())      # keep the mean load unchanged
```

The SQL uses a **window function**: `AVG(max_onboard) OVER (PARTITION BY route_id, cal_date, band_id, direction)` computes, for each trip, the average peak load of its group *without collapsing the rows* — so each trip can be divided by its own group's mean in a single pass.

The expected standees become

$$ \text{standees}_{r,b,\text{dir}}(n) = \frac{1}{J} \sum_{j=1}^{J} \max\left(0,\ \rho_j L_{r,b,\text{dir}} - 40\,\tau_{r,b}\, n\right), $$

an average over 20 "scenarios" ranging from a light trip ($\rho_1 \approx 0.5$) to a heavy one ($\rho_{20} \approx 1.6$). With $J = 1$ and $\rho_1 = 1$ it reduces exactly to the plain model. In the test `test_uneven_loading_term_sees_crowding_the_average_hides`, one bus offers 80 seat-trips against a load of 70: the plain model sees 0 standees, while ratios (0.5, 1.5) give $(0 + \max(0, 105 - 80))/2 = 12.5$.

@fig standee_curves.png | Left: expected standee-trips in one band as buses are added — piecewise linear and convex; the uneven-loading term rounds the corner, because the heaviest trips still have standees after the average trip has a seat. Right: the benefit of each additional bus never increases (diminishing returns). | 1.0

Why it matters is shown by the backtest (below): the plain model estimates only **39 %** of the standee-trips that the passenger simulation actually produces; with the uneven-loading term it estimates **81 %**, and its recommendations reduce simulated crowding more (−21.7 % vs −18.4 %).

## The integer linear program

### Sets and data

| Symbol | Meaning |
|---|---|
| $R$ | routes; $m_r$ = minimum buses (N3) |
| $A$ | buses **available** on the target date (`sp_available_buses`); $\text{seats}_i$; compatible routes $R_i \subseteq R$ |
| $B$ | time bands × directions; $L_{r,b}$ loads; $\tau_{r,b}$ trips per bus; $\rho_j$ quantiles |
| $\rho$ | reserve fraction (default 0, admin-adjustable) |
| $x^0$ | the status quo: current route of each bus (latest allocation on or before the target date) |

### Variables (per-bus form)

- $x_{i,r} \in \{0, 1\}$: bus $i$ serves route $r$ (only for compatible pairs).
- $u_r \in \mathbb{Z}_{\ge 0}$: **shortfall** — buses missing below the minimum on route $r$.
- $S_{r,b,j} \ge 0$: standees in scenario $j$ of band $b$ on route $r$.

### Stage 1: minimum service first, then crowding

$$ \min\ M \sum_r u_r + \sum_{r,b} \frac{1}{J} \sum_j S_{r,b,j} $$

subject to

$$ S_{r,b,j} \ge \rho_j L_{r,b} - \sum_{i} \text{seats}_i\, \tau_{r,b}\, x_{i,r} \qquad \forall r, b, j \quad\text{(seat capacity)} $$

$$ \sum_{r \in R_i} x_{i,r} \le 1 \qquad \forall i \quad\text{(one route per bus per day)} $$

$$ \sum_i x_{i,r} + u_r \ge m_r \qquad \forall r \quad\text{(minimum service, soft)} $$

$$ \sum_{i,r} x_{i,r} \le |A| - \lceil \rho |A| \rceil \qquad\text{(reserve floor)} $$

Each constraint maps to a rule from earlier chapters:

- **Seat capacity** is the linearised maximum from Chapter 2: minimising $S$ pushes it down to $\max(0, \rho_j L - \text{capacity})$.
- **One route per bus** mirrors the primary key of `daily_allocation`. Buses not assigned stay in reserve.
- **Compatibility** is enforced by simply not creating $x_{i,r}$ for incompatible pairs.
- **Minimum service is soft**: if there are too few buses to meet every minimum (heavy breakdowns), the problem stays feasible and the shortfall $u_r$ is *reported* rather than the solver failing. The test `test_shortfall_is_reported_not_invented` checks exactly that.
- **Reserve floor**: with $\rho = 0.1$ and 237 available buses, at most $237 - 24 = 213$ may be assigned.

### Why big-M, and how big?

Minimum service must take **absolute** priority: no amount of standee reduction should justify leaving a route below its minimum. Multiplying the shortfall by $M$ achieves this if one unit of shortfall costs more than *any* achievable standee total. The code uses

$$ M = \sum_{r,b} \max_j(\rho_j) \cdot L_{r,b} + 1, $$

which exceeds the standee total even with **zero** buses on every route. So reducing shortfall by one always beats any change in standees. (Test: `test_minimum_service_comes_before_standees` — a hugely crowded route 2 still cannot take route 1's minimum buses.)

> [!WARN] Big-M and numerics
> A very large $M$ can cause numerical trouble in LP solvers (tiny relative differences get lost). Choosing $M$ as a tight, data-derived bound rather than an arbitrary $10^9$ keeps the objective's coefficients within a few orders of magnitude.

### Stage 2: fewest changes, then fewest buses

Many allocations reach the same Stage 1 optimum. Among them, the administrator prefers the one that **changes the least** from today, and — if still tied — uses the **fewest buses** (keeping spares in reserve rather than placing them arbitrarily). Stage 2 adds Stage 1's result as constraints and changes the objective:

$$ \sum_r u_r \le u^\star, \qquad \sum \tfrac{1}{J} S \le S^\star (1 + 10^{-6}) + 10^{-6}, $$

$$ \min\ (|A| + 1)\cdot \text{changes} + \text{buses used}. $$

The weight $|A| + 1$ makes one change outweigh every possible difference in buses used (which is at most $|A|$) — a big-M inside the stage. The tiny tolerance on $S^\star$ absorbs floating-point noise from Stage 1's solution; without it Stage 2 could be declared infeasible because of a rounding error in the 12th digit. A **change** is any available bus whose assignment differs from the status quo: moved to another route, sent to reserve, or brought in from reserve.

Why two stages rather than one weighted sum? With a single objective $M_1 \cdot \text{shortfall} + M_2 \cdot \text{standees} + M_3 \cdot \text{changes} + \text{buses}$, the weights between standees (a continuous quantity) and changes would need to be chosen so that no number of changes could ever be traded for a fraction of a standee — an arbitrary and numerically fragile choice. Fixing Stage 1's optimum and then optimising Stage 2 expresses the priority exactly (decision N2). The test `test_stage2_preserves_stage1_and_minimises_changes` sets up a case where moving one bus removes all standees: Stage 2 moves exactly one bus and keeps spare capacity in place rather than also sending a bus to reserve (which would be a second change).

## Solving it fast: bus classes

The per-bus model has a hidden problem: **symmetry**. With 237 identical buses, swapping bus 17 and bus 42 between two routes gives a different $x$ with the same objective. Branch and bound explores many equivalent branches and becomes slow. The fix is to model **counts** of interchangeable buses instead of individual buses.

Buses are **interchangeable** if they have the same seats and the same set of compatible routes:

```python
def bus_classes(problem: Problem) -> dict[tuple, list[int]]:
    """Interchangeable buses: same seats and same set of compatible routes."""
    classes: dict[tuple, list[int]] = {}
    for b in problem.buses:
        classes.setdefault((b.seats, b.compatible), []).append(b.bus_id)
    return {k: sorted(v) for k, v in sorted(classes.items(), key=lambda kv: (kv[0][0], sorted(kv[0][1])))}
```

The model then decides $y_{c,r} \in \{0, \ldots, n_c\}$, the number of class-$c$ buses on route $r$. With one bus type in this project there is a single class, and the whole problem has only 20 integer allocation variables, which CBC solves quickly; the symmetric per-bus model, by contrast, made branch and bound slow (the docstring of `solve` records this). The reformulation is **exact**: any count solution can be turned into a per-bus solution with the same objective, and vice versa.

```python
y = {(c, rid): pulp.LpVariable(f"y_{c}_{rid}", lowBound=0, upBound=len(classes[key]), cat="Integer")
     for c, key in enumerate(keys) for rid in sorted(key[1]) if rid in routes}
u = {rid: pulp.LpVariable(f"u_{rid}", lowBound=0, cat="Integer") for rid in routes}
S = {(r.route_id, b.band_id, b.direction, j): pulp.LpVariable(..., lowBound=0)
     for r in problem.routes for b in r.bands for j in range(len(b.load_ratios))}

for r in problem.routes:
    on_route = [(c, v) for (c, rid), v in y.items() if rid == r.route_id]
    for b in r.bands:
        capacity = pulp.lpSum(keys[c][0] * b.trips_per_bus * v for c, v in on_route)
        for j, q in enumerate(b.load_ratios):
            prob += S[(r.route_id, b.band_id, b.direction, j)] >= q * b.load - capacity
    prob += pulp.lpSum(v for _, v in on_route) + u[r.route_id] >= r.min_buses
for c, key in enumerate(keys):
    prob += pulp.lpSum(v for (cc, _), v in y.items() if cc == c) <= len(classes[key])
prob += pulp.lpSum(y.values()) <= bus_limit(problem)
```

Read the PuLP code next to the mathematics: `prob += expr >= expr` adds a constraint; `pulp.lpSum` builds a linear expression; `cat="Integer"` makes a variable integral. With 20 routes, 5 bands, 2 directions and 20 quantiles there are $20 \times 5 \times 2 \times 20 = 4{,}000$ continuous $S$ variables and as many seat-capacity constraints — easy for an LP solver.

### Counting changes with counts

Stage 2 needs "number of changed buses", but with counts we no longer know *which* bus goes where. For class $c$, let $\text{cur}_{c,r}$ be the number of class-$c$ buses currently on route $r$ and $\text{res}_c$ the number currently in reserve. Introduce integers

$$ k_{c,r} \le y_{c,r}, \quad k_{c,r} \le \text{cur}_{c,r} \qquad\text{(buses that can stay on route } r\text{)}, $$

$$ w_c \le n_c - \sum_r y_{c,r}, \quad w_c \le \text{res}_c \qquad\text{(buses that can stay in reserve)}, $$

$$ \text{changes}_c = n_c - \sum_r k_{c,r} - w_c. $$

Minimising changes pushes each $k$ up to $\min(y, \text{cur})$ and $w$ up to $\min(\text{new reserve}, \text{current reserve})$ — exactly the number of buses that can keep their current state. This is another linearisation of a minimum, valid because we are minimising changes (maximising $k$ and $w$).

### Naming the buses

Finally `_name_buses` turns counts into named buses with exactly that number of changes, deterministically:

```python
for rid in sorted({current.get(b) for b in members if b in current}):
    on = [b for b in members if current.get(b) == rid]
    stay = min(need.get(rid, 0), len(on))
    for b in on[:stay]:
        assignment[b] = rid                 # keep current buses where the route still needs them
    free_released += on[stay:]              # the rest are released
    need[rid] = need.get(rid, 0) - stay
pool = sorted(free_released) + free_reserve # released buses are used before reserve buses
for rid in sorted(need):
    for _ in range(need[rid]):
        assignment[pool.pop(0)] = rid
```

Released buses fill remaining places before reserve buses are brought in, so a bus moved from route A to route B counts as one change rather than "one sent to reserve and another brought out". Lowest bus ids go first, so the same input always produces the same named allocation (test `test_solution_is_deterministic`).

## Why a greedy heuristic is optimal here

`model.greedy` is a benchmark: give every route its minimum, then repeatedly give the next bus to the route where it removes the most expected standees. In general greedy algorithms are not optimal for integer programs. Here it is — when buses are identical and universally compatible — because the problem is **separable and convex**:

- **Separable**: the objective is a sum of per-route functions $f_r(n_r)$, and the only coupling constraint is $\sum_r n_r \le N$.
- **Convex**: each $f_r(n) = \sum_{b,j} \frac{1}{J}\max(0, \rho_j L - 40\tau n)$ is a sum of convex functions of $n$, so its marginal benefit $f_r(n) - f_r(n+1)$ never increases.

For a separable convex resource-allocation problem, allocating units one at a time to the largest marginal benefit is optimal — the discrete version of "equalise marginal benefits". The test `test_ilp_matches_greedy_for_identical_buses` checks on random instances that the ILP and greedy reach the same objective, and the stored explanation reports greedy's result next to the ILP's (they are equal: 1,518 in the preview). Why then use an ILP at all? Because greedy is not optimal once buses differ in capacity or compatibility (the schema supports several bus types; `test_mixed_bus_types_and_partial_compatibility` brute-forces such a case), and greedy has no natural way to minimise changes as a second priority. The ILP handles both exactly.

## Building the problem from the database

`data.build_problem(cn, target, reserve_fraction, …)`:

1. Find the **deployed model** from the latest `ml_runs` document in MongoDB.
2. Refresh `route_band_profile` over the 28 days before the target (`CALL sp_refresh_route_profiles`) and compute the trip-load quantiles from the same window.
3. Read the deployed model's predictions for the target date — and fail with a helpful message naming the command to run if any route lacks one.
4. For each route: $m_r$ from `v_route_min_service`; for each band and direction, $\tau$ from the band's overlap with service hours, $L = \hat D h \alpha$, the quantiles, and the load at the forecast's **upper bound** (for the what-if).
5. Available buses from `CALL sp_available_buses(target)`; compatibility from `route_bus_type_compat`.
6. The **status quo** (D24): the allocation on the target date if it exists, else the latest earlier day, limited to buses available on the target date.

`model.solve(problem)` then runs both stages; `store.explain` computes the numbers shown to the administrator; `store.persist` writes the recommendation.

## Storing a recommendation

```python
def persist(cn, mdb, problem, ctx, sol, expl, created_by=None) -> dict:
    run_id = str(uuid.uuid4())
    cur = cn.cursor()
    cn.commit()                     # end any read transaction; the inserts below form one transaction
    try:
        cur.execute("INSERT INTO allocation_recommendation (...) VALUES (..., 'PENDING', ...)", ...)
        rec_id = cur.lastrowid
        cur.executemany("INSERT INTO recommendation_line (recommendation_id, bus_id, route_id) VALUES (%s, %s, %s)", ...)
        cur.executemany("INSERT INTO recommendation_route_summary (...) VALUES (...)", ...)
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    ...
    mdb.optimization_runs.insert_one(doc)          # after MySQL has committed
    return {"recommendation_id": int(rec_id), "run_id": run_id}
```

It writes **only** the three recommendation tables, in one transaction, and the insert triggers on `recommendation_line` re-check every bus. Then the MongoDB explanation document. Three safeguards guarantee that the optimizer never changes the official allocation (D26): the code never writes `daily_allocation`; the API compares a checksum before and after (Chapter 7); and `test_optimizer_code_never_writes_daily_allocation` scans the package source with a regular expression for any `INSERT INTO`, `UPDATE`, `DELETE FROM` or `REPLACE INTO` targeting that table.

### The explanation

`store.explain` computes, per route: predicted demand, minimum buses, current vs recommended buses, current vs recommended expected standee-trips, the standee-trips if demand is at the upper bound, the shortfall, the **marginal benefit of one more bus** (how many standee-trips the next bus would remove — a measure of how close the allocation is to balanced), and the per-band loads, seat-trips and standees. Totals include the greedy benchmark and the upper-bound what-if.

## Results: the preview for 1 December 2026

| | Current | Recommended |
|---|---|---|
| Buses in service (of 237 available) | 215 | 237 |
| Expected standee-trips (optimizer's model) | 3,191 | 1,518 |
| Expected standee-trips if demand is at the upper bound | 5,648 | 3,235 |
| Buses changed versus current | — | 27 |
| Minimum-service shortfall | — | 0 |

Selected routes from the per-route table:

| Route | Predicted demand | Min | Current → recommended buses | Standee-trips now → recommended | Benefit of next bus |
|---|---|---|---|---|---|
| V-500CA | 21,654 | 4 | 25 → 29 | 478 → 234 | 43 |
| MF-12 | 11,286 | 3 | 5 → 7 | 195 → 6 | 6 |
| 500-CA | 5,541 | 6 | 6 → 9 | 273 → 42 | 27 |
| 600-F | 19,475 | 6 | 27 → 26 | 168 → 208 | 40 |
| KIA-5 | 2,887 | 5 | 7 → 5 | 14 → 36 | 16 |
| 410-FG | 3,800 | 5 | 5 → 5 | 3 → 3 | 3 |

How to read it:

- The 22 spare buses are put into service (reserve floor 0 %), and 27 buses change in total.
- Buses move **from** routes where they remove few standees (KIA-5, 600-F, 13, 12) **to** routes where they remove many (V-500CA, MF-12, 500-CA, 501-BH). Some donors get slightly *more* crowded — that is the trade-off, accepted because the receiving routes gain more.
- After optimisation the "benefit of the next bus" is roughly **equalised** around 30–43 on the routes that matter: no route has a much larger marginal benefit than another, which is the optimality condition of a separable convex problem. Routes at their minimum (410-FG, 201-G) have small benefits and simply keep their minimum.

@fig shots/19-optimizer-explanation.jpg | The optimizer's explanation as the administrator sees it: per-route current and recommended buses, expected standee-trips, the upper-bound what-if and the marginal benefit of one more bus. | 0.92

## Validation against current practice

A model of crowding can be wrong in ways that make its "optimal" recommendation bad. The project therefore validates recommendations against an **independent judge**: the passenger simulator from Chapter 10. The backtest (`python -m bmtc_optim backtest`) covers the 30 days of November (the ML test month, so every forecast is out-of-sample). For each day it builds the day's problem with that day's forecast and actually available buses, and produces four allocations:

| Allocation | What it is |
|---|---|
| Current practice | the planner's actual historical allocation |
| Optimized | the optimizer, free to use every available bus |
| Same fleet | the optimizer limited to the same number of buses as current practice — isolates the effect of *re-allocating* from simply using idle spares |
| Plain band model | the optimizer with $J = 1$ (no uneven-loading term) |

Each allocation is then re-simulated with the generator's latent demand for that day: stop-level boarding, crush capacity 80, passengers waiting for the next bus. The simulation is ground truth available only in the synthetic setting; it is never an input to the optimizer.

| Allocation | Buses/day | Standee-trips (simulation) | Days not worse than current | Optimizer's own estimate |
|---|---|---|---|---|
| Current practice | 215.0 | 98,855 | — | 80,356 |
| **Optimized** | 225.7 | **77,394 (−21.7 %)** | **30 / 30** | 55,159 |
| Same number of buses | 215.0 | 92,441 (−6.5 %) | 28 / 30 | 70,198 |
| Plain band model | 222.1 | 80,653 (−18.4 %) | 24 / 30 | 60,349 |

@fig backtest.png | Backtest over November: simulated standee-trips per day for current practice and the optimized allocation. | 0.95

What the backtest teaches:

1. **The optimizer helps on every day**: −21.7 % standee-trips, never worse than current practice in 30 of 30 days.
2. **Most of the gain comes from using the spares, but not all.** With exactly the same number of buses, re-allocation alone still reduces crowding by 6.5 % (not worse on 28 of 30 days). That is the pure value of putting buses where demand is.
3. **The uneven-loading term earns its place.** Without it the optimizer is less effective (−18.4 %) and less reliable (not worse on only 24 of 30 days), because it is blind to crowding on the fuller trips of each band.
4. **Calibration.** For current practice, the simulation counts 98,855 standee-trips. The optimizer's model, fed the *actual* demand, estimates 80,356 — **81 %** of the truth. The plain band model would estimate 38,472 — only **39 %**. A model does not have to be perfectly calibrated to rank allocations correctly, but a model that misses 61 % of the problem will misjudge where buses matter.
5. **Per-route results are mixed** (see `docs/OPTIMIZER_REPORT.md`): some donor routes (12, KIA-5, 600-F) get more crowded in simulation, because the optimizer's model underestimates their crowding. Overall the trade is strongly positive, but an administrator reviewing a recommendation should look at the routes that lose buses — which is exactly what the review screen shows.

> [!KEY] Validate a decision model with an independent judge
> Evaluating the optimizer with its own model would be circular: it would always look optimal. The backtest judges every allocation with a different, more detailed model (the stop-level simulator) on data the forecast never saw, and reports both the improvement and the model's calibration. This is the decision-making analogue of a held-out test set.

## Running it

```bash
python -m bmtc_optim recommend --date 2026-12-01 --forecast      # forecast, solve, store PENDING
python -m bmtc_optim recommend --date 2026-12-01 --dry-run       # solve and explain only
python -m bmtc_optim recommend --date 2026-12-01 --reserve 0.1   # keep at least 10 % in reserve
python -m bmtc_optim backtest                                    # writes docs/OPTIMIZER_REPORT.md
```

> [!Q] Check your understanding
> 1. Derive $\tau$ for the PM peak (16:30–20:00) on route 12 ($C = 62.6$).
> 2. Show that $M = \sum \max_j(\rho_j) L + 1$ is larger than the standee term of *any* feasible solution.
> 3. Why can the optimizer use counts $y_{c,r}$ instead of $x_{i,r}$ without losing optimality?
> 4. In Stage 2, why is the weight on changes $|A| + 1$ and not, say, 2?
> 5. Give an example with two bus types where the greedy heuristic is not optimal.
> 6. The optimizer's model captures 81 % of simulated standees. Name two simplifications that could explain the missing 19 %.
