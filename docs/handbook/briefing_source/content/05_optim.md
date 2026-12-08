# The allocation optimizer {#optim}

## The question and the crowding model

*How many buses should each route get tomorrow, and which ones?* Each bus serves one route for the whole day (D1). Crowding is evaluated in **5 time bands × 2 directions** (N1), because peaks are directional.

- Expected band load: $L_{r,b} = \hat D_r \cdot h_{r,b} \cdot \alpha_{r,b}$ — forecast × the band's share of daily demand × the peak-load ratio, both from the last 28 days (`route_band_profile`, D23).
- Trips per bus in a band: $\tau_{r,b}$ = band minutes ÷ cycle time (e.g. AM peak 210 min on 375-D: $210/77.3 = 2.72$).
- Expected standees with $n$ buses: $\max(0,\ L - 40\,\tau\, n)$.
- **Uneven-loading term (D22):** loads differ between trips, so average over $J = 20$ quantiles $\rho_j$ of recent trip loads: $\frac{1}{J}\sum_j \max(0,\ \rho_j L - 40\tau n)$. With $J = 1$ it reduces to the plain band model.

## The integer program (two stages, lexicographic — N2)

**Variables:** number of buses on each route $y_r$ (integer; counts instead of per-bus variables because identical buses are interchangeable — removes symmetry, exact), shortfall $u_r \ge 0$, standee variables $S_{r,b,j} \ge 0$.

**Stage 1 — minimum service first, then crowding:**

$$ \min\ M \sum_r u_r + \sum_{r,b} \frac{1}{J} \sum_j S_{r,b,j} $$

subject to $S_{r,b,j} \ge \rho_j L_{r,b} - 40\,\tau_{r,b}\, y_r$ (linearised max), $y_r + u_r \ge m_r$ (soft minimum service), $\sum_r y_r \le |A| - \lceil \rho |A| \rceil$ (available buses minus reserve floor ρ, default 0), compatibility (only compatible bus types on a route).

- **Linearisation:** minimising $S$ with $S \ge x$, $S \ge 0$ forces $S = \max(0, x)$ at the optimum.
- **Big-M:** $M = \sum \max_j(\rho_j) L + 1$ — larger than any possible standee total, so one bus of shortfall always costs more than all standees. Minimum service is *soft* so the model stays feasible when breakdowns leave too few buses — the shortfall is **reported, not hidden**.

**Stage 2 — among equally good solutions, change the least:** fix Stage 1's optimum (small tolerance) and minimise $(|A| + 1)\cdot\text{changes} + \text{buses used}$. The weight $|A|+1$ makes one change outweigh any difference in buses used. Stage 2 decides *which* buses (keep buses where they already are).

> [!KEY] Why two stages instead of one weighted sum?
> A weighted sum needs someone to decide "how many standing passengers is one bus move worth?" — no defensible number exists. Lexicographic optimisation states the priority directly: minimum service → standees → stability → fewest buses. Each stage has a plain meaning an administrator can accept.

**Solver:** PuLP 2.9 + CBC (branch and cut), pinned because it bundles CBC (D25). Solves in seconds. With identical buses the problem is separable and convex, so a greedy "next bus to the largest marginal benefit" reaches the same optimum (checked by a test; 1,518 both); the ILP is still needed for mixed bus types, compatibility and the change-minimisation stage.

## Result for 1 December 2026

| | Current | Recommended |
|---|---|---|
| Expected standee-trips | 3,191 | **1,518** |
| At the forecast's upper bound (what-if) | 5,648 | 3,235 |
| Buses used | 215 | 237 |
| Changes vs current | — | 27 |

The explanation (per route and band: expected load, seats, standees, marginal benefit of one more bus) is stored in MongoDB `optimization_runs` and shown on the recommendation page.

## Validation: the November backtest (independent re-simulation)

Each day of November was re-simulated passenger by passenger under different allocations:

| Allocation | Simulated standee-trips | vs current | Not worse on |
|---|---|---|---|
| Current practice | 98,855 | — | — |
| **Optimizer** | **77,394** | **−21.7 %** | **30 / 30 days** |
| Optimizer, same fleet size as current | 92,441 | −6.5 % | 28 / 30 |
| Plain band model (no D22) | 80,653 | −18.4 % | 24 / 30 |

@fig backtest.png | November backtest: simulated standee-trips under current practice and the optimizer's allocations. | 0.8

**Calibration:** the optimizer's model captures **81 %** of simulated standees (plain band model only 39 %) — the uneven-loading term matters. Its own estimates are lower than simulation (e.g. 55,159 vs 77,394) because the model is still an approximation; the simulation is the honest measure.
