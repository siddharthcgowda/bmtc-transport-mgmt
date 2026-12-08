# Data and demand forecasting {#ml}

## Reference data from GTFS (real)

- Source: **bmtc-gtfs** (community feed derived from the official Namma BMTC app, ODbL), pinned to one commit and verified by SHA-256.
- "Banashankari Bus Station" in GTFS is treated as the TTMC (D15); its platforms are merged into one stop.
- **Selection rule:** ~400 routes touch the TTMC; eligible = ≥ 90 % of trips start or end there, no pass-through, not circular, base route number, one GTFS route per number. Top 20 by **scheduled** TTMC trips ("popular" = most scheduled, not most used — ridership is not published).
- Mix: 17 Ordinary, 2 Vajra (AC), 1 Vayu Vajra (airport, KIA-5).
- GTFS stores individual trips, so a **canonical stop pattern** per direction is derived (the most frequent sequence); distances and running times are **medians** (robust to malformed trips).

## The synthetic generator (in one minute)

1. **Daily demand** per route: $D_{r,d} = \text{Base}_r \times \text{DOW}_{p,d} \times e^{u_{r,d}}$ — base from planned weekday service × 40 seats × 1.55 load factor × a **route factor** $f_r \sim U(0.8, 1.3)$; day-of-week multipliers per route profile (IT corridor, city, suburban, airport); AR(1) noise $u$ gives day-to-day persistence.
2. **Fleet and planner** — 237 buses; "current practice" (D18): home routes, spares replace breakdowns, up to 2 buses moved per month to the most crowded route. Deliberately imperfect, so there is something to improve.
3. **Schedule** — $n$ buses run round trips at an even headway $C/n$ from 05:00 to 23:00 (D27 fixed an earlier bunching bug).
4. **Boarding simulation** — passengers arrive along a two-peak time-of-day curve, choose destinations, board until **crush 80**; if a bus is full they wait for the next one (**everyone eventually boards**, D2). Standees = load above 40 seats.
5. **Determinism** — every random stream comes from `SeedSequence([seed, stage, keys…])`, so results do not depend on worker order; 39 validation checks after loading (peak standee share 18.0 %, off-peak 0.8 %).

> [!KEY] Why D2 matters
> Demand is independent of supply: boardings = demand, whatever the allocation. So the ML target (`total_boarded`) is pure demand — not contaminated by how many buses the old allocation provided.

## Forecasting: the task

Predict **tomorrow's total passengers per route** (`daily_route_demand.total_boarded`) using only information available up to yesterday. One global model for all 20 routes.

**16 features:** route attributes (`route_id`, service, distance, round-trip time, stops), calendar (`day_of_week`, `is_weekend`), lagged demand (`lag_1`, `lag_7`, `lag_14`, `same_weekday_mean_4w`, `rolling_mean_7`, `rolling_mean_28`, `deviation_1`), lagged crowding (yesterday's overcrowded share and standee-trips).

- `deviation_1` = yesterday ÷ mean of the previous four same weekdays — "was yesterday unusually busy *for its weekday*?" This isolates the persistent AR(1) signal from the weekly pattern.
- **Leakage prevention:** the series is re-indexed to a complete daily grid per route, then every lag and rolling mean is **shifted by one day** (`s.shift(1).rolling(7).mean()`). A test multiplies all future values by 7 and checks that features do not change.

## Chronological split (no random K-fold for time series)

| June | Jul – Sep | October | November |
|---|---|---|---|
| History for lags only | **Train** (1,840 route-days) | **Validation**: tune, select, intervals | **Test**: evaluated once |

Final models are refitted on Jul–Oct. Selection uses **validation MAE only** (D20) — choosing on the test month would make the reported result optimistic.

## Results (November test month)

| Model | Val MAE | Test MAE | Test RMSE | Test WAPE | Test R² |
|---|---|---|---|---|---|
| Baseline A — same weekday last week | 938 | 1,138 | 1,749 | 11.53 % | 0.931 |
| Baseline B — mean of last 4 same weekdays | 767 | 920 | 1,435 | 9.32 % | 0.954 |
| **Random Forest (deployed)** | **626** | **715** | 1,120 | **7.25 %** | 0.972 |
| HistGradientBoosting | 634 | 721 | 1,119 | 7.31 % | 0.972 |

- RF chosen by validation MAE (626.1 vs 634.4); tuned `max_features = 0.5`, `min_samples_leaf = 5`, 400 trees.
- **WAPE** = Σ|error| / Σ actual: robust and interpretable ("7 % of passengers mis-predicted").
- **R² looks high for every model** because it mostly measures separating busy routes from quiet ones; per route R² ranges 0.18–0.95. MAE and WAPE are the honest metrics.
- **Permutation importance:** `same_weekday_mean_4w` (3,256) ≫ `lag_7` (584) > `lag_14` (464) > `deviation_1` (107) > `rolling_mean_7` > `lag_1` > `route_id`. Weekly seasonality dominates — which partly reflects how the generator was designed (circularity).
- **Prediction interval:** empirical 10th–90th percentile of validation errors → **[−10.0 %, +11.5 %]** around the forecast; stored as `lower_bound` / `upper_bound`.
- For 1 Dec 2026 the deployed model forecasts **212,431** passengers in total.
- Storage: every model is a `model_version` row with metrics; predictions in `demand_prediction`; full run document (tuning, importance, intervals) in MongoDB `ml_runs`.
