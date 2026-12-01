# Bus Allocation Optimizer — Methodology (Milestone 4)

Recommends which available bus should serve which route for a whole day (D1), so that the
expected number of standing passengers is as low as possible. Code: `optim/bmtc_optim/`;
settings: `optim/config.yaml`; latest results: [`OPTIMIZER_REPORT.md`](OPTIMIZER_REPORT.md).

> **Advisory only.** The optimizer writes a *PENDING* recommendation. It never writes
> `daily_allocation`. An administrator approves it through `sp_approve_recommendation` (Milestone 1),
> which applies it in one transaction. A checksum of `daily_allocation` is taken before and after
> every run, and a test scans the package for any write to that table.

## 1. Inputs (all from the existing databases)

| Input | Source |
|---|---|
| Predicted daily demand D̂[r] (+ upper bound) | `demand_prediction` from the **deployed** model, which is named by the latest MongoDB `ml_runs` document (Milestone 3) |
| Available buses and their seats | `sp_available_buses(date)`; `bus_type.seating_capacity` (40, D12) |
| Compatibility | `route_bus_type_compat` (all routes, single bus type) |
| Minimum buses m[r] | `v_route_min_service`: max(1, ⌈cycle / max headway⌉) (N3) |
| Demand share h and peak-load ratio α per route, time band, direction | `route_band_profile`, refreshed by `sp_refresh_route_profiles` over the **28 days before the target date** |
| Spread of trip loads within a band | quantiles of trip peak load ÷ band average, from the same 28 days (SQL window function over `v_trip_load`) |
| Trips per bus per band τ[r,b] | band minutes within service hours ÷ (round trip + layover) |
| Status quo | `daily_allocation` on the target date, else the latest earlier day (restricted to buses available on the target date) |
| Reserve floor ρ | `optim/config.yaml` (default 0 %, N2), overridable per run |

## 2. Formulation (two-stage ILP, PuLP + CBC)

Expected critical load in a band: `L[r,b,dir] = D̂[r] · h[r,b,dir] · α[r,b,dir]`.

```
Variables  x[i,r] ∈ {0,1} (only for compatible pairs), u[r] ∈ ℤ≥0, S[r,b,dir,j] ≥ 0

Stage 1   min  M·Σ u[r]  +  Σ (1/J) Σ_j S[r,b,dir,j]
          s.t. S[r,b,dir,j] ≥ ρ_j · L[r,b,dir] − Σ_i seats[i] · τ[r,b] · x[i,r]
               Σ_r x[i,r] ≤ 1                        each bus serves at most one route
               Σ_i x[i,r] + u[r] ≥ m[r]              minimum service (soft, shortfall reported)
               Σ x ≤ |A| − ⌈ρ·|A|⌉                   reserve floor
Stage 2   add  Σ u ≤ u*,  Σ S ≤ S*·(1 + 10⁻⁶)        keep the Stage-1 result
          min  (|A| + 1) · changes + buses used       fewest changes, then fewest buses
```

- `M` exceeds any attainable standee total, so **minimum service always comes first** (N2).
- `changes` counts buses whose assignment differs from the status quo: moved, sent to reserve,
  or newly brought in. Because both Stage-2 terms are integers and the weight exceeds the fleet
  size, the priority is exact (lexicographic), not a trade-off.
- Buses that do not reduce standing stay in reserve, so nothing is assigned arbitrarily.
- **Solved on counts, not individual buses.** Buses with the same seats and the same compatible
  routes are interchangeable, so the solver decides how many buses of each such class serve each
  route (an exact reformulation, see `model.solve`). The per-bus model (4,740 binaries) has many
  equivalent permutations and made CBC hit its time limit. The count model solves both stages in
  under half a second.
- In Stage 2, the number of buses whose assignment differs equals, per class: buses − buses kept
  on their current route − buses kept in reserve. Bus ids are then assigned deterministically:
  buses stay on their current route where possible, and buses released from other routes fill the
  remaining places before reserve buses are used.

## 3. Standee-trips and the uneven-loading term

The objective is **standee-trips**: for every trip, the passengers standing at its most crowded
point, summed over the day (`max(0, max_onboard − 40)`, as in `v_trip_load`).

`ρ_j` (J = 20) are quantiles of a trip's peak load relative to its band's average, normalised to
mean 1. `(1/J) Σ_j max(0, ρ_j·L − capacity)` is a sample-average approximation of
`Σ_trips max(0, peak load − seats)`. It stays linear, and with a single `ρ = 1` it reduces to the
approved band model of the architecture (§6).

## 4. Why the uneven-loading term was added, and what validation uncovered

**The plain band model is blind to most crowding.** With the band model exactly as approved (D1),
a band shows standees only when the *average* trip in that band is over seating capacity. In peak
bands the average trip carries about 36 passengers at its peak, below 40 seats. Yet 30–35 % of
peak-direction trips have standees, from passengers concentrating around the peak hour and at
popular stops. For current practice in November the plain model estimates only **39 %** of the
simulated standee-trips; with the uneven-loading term it estimates **81 %**. The term also gives
better recommendations in the backtest: −22 % simulated standee-trips and not worse on 30 of 30
days, against −18 % and 24 of 30 for the plain model.

**Validation also exposed a generator defect (D27).** The first backtest made recommendations look
worse than current practice. Tracing it per route showed simulated crowding sometimes *rising* when
a route gained a bus. The cause was the Milestone 2 trip scheduler: it alternated each bus's start
terminal, which bunched departures (gaps of ~4 and ~12 minutes) whenever a route had an odd number
of buses. Real operators space departures evenly, so the scheduler was fixed to an even headway of
`cycle / n` per direction. The dataset was regenerated (all data checks pass) and the models
retrained; the results here are from the corrected data.

**Symmetry made the solver slow.** The per-bus ILP with the uneven-loading term hit CBC's time limit,
because identical buses can be swapped freely. Solving on bus classes (§2) removed this.

The backtest keeps the plain band model as a variant so the comparison stays visible
([`OPTIMIZER_REPORT.md`](OPTIMIZER_REPORT.md)).

## 5. What the administrator sees

Stored per recommendation:

- **MySQL:** `allocation_recommendation` (PENDING, model version, reserve, Stage-1 optimum,
  shortfall, buses used, changes, solver status, MongoDB run id), `recommendation_line` (every
  line re-checked by triggers for availability and compatibility), and
  `recommendation_route_summary` (per route: predicted demand, minimum, current vs recommended
  buses and standee-trips, shortfall).
- **MongoDB:** `optimization_runs` with per-band loads, seat-trips and standee-trips, the benefit
  of one more bus on each route, an upper-bound demand what-if, and the greedy comparison.

**Greedy comparison.** With one common bus type (D12) and universal compatibility the problem is
*separable and convex* in the number of buses per route, so a greedy "next bus to the route where it
helps most" is also optimal. Tests confirm the ILP reaches the same objective. The ILP is kept
because it also handles different bus types and partial compatibility (both still in the schema),
and the Stage-2 change minimisation, which greedy does not.

## 6. Validation against current practice

`python -m bmtc_optim backtest` replays the ML test month (November).

- **Inputs each day:** only that day's out-of-sample predictions, and the buses actually available.
- **Compared:** current practice (the planner's actual allocation), the optimizer with every
  available bus, the optimizer limited to the same number of buses as current practice (pure
  reallocation), and the plain band model.
- **Judged by:**
  1. the optimizer's own model applied to the day's **actual** demand;
  2. an **independent re-simulation** with the Milestone 2 passenger simulator (stop-level
     boarding, crush capacity, waiting). It uses the generator's latent demand, which is never
     an input to the optimizer.

Results: [`OPTIMIZER_REPORT.md`](OPTIMIZER_REPORT.md).

## 7. Commands (from `optim/`)

```bash
python -m bmtc_optim recommend --date 2026-12-01               # store a PENDING recommendation
python -m bmtc_optim recommend --date 2026-12-01 --dry-run     # solve and explain only
python -m bmtc_optim recommend --date 2026-12-02 --forecast    # run the ML forecast first
python -m bmtc_optim recommend --date 2026-12-01 --reserve 0.05
python -m bmtc_optim backtest                                  # validation + docs/OPTIMIZER_REPORT.md
```

Approval stays with the administrator: `CALL sp_approve_recommendation(<id>, <admin_user_id>)`
(the web interface comes in Milestones 5–6).
