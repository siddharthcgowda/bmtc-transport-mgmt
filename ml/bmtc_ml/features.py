"""Leakage-safe feature engineering.

Forecast origin: the end of day d-1. Every feature for day d is computed only from
observations dated strictly before d (`shift(k)` with k >= 1 on a complete daily grid),
plus attributes known in advance (route attributes, calendar).

Never used as features: anything observed on day d itself (its trips, buses allocated,
crowding, tickets, complaints), the allocation for day d (it will be decided *from* the
forecast), and the generator's latent demand (`datagen/output/_demand_truth.csv`).
"""

from __future__ import annotations

from datetime import date

import numpy as np
import pandas as pd

SERVICE_CODES = {"ORDINARY": 0, "VAJRA": 1, "VAYU_VAJRA": 2}

FEATURES = [
    # route attributes (static, known in advance)
    "route_id", "service_code", "distance_km", "round_trip_min", "n_stops",
    # calendar (known in advance)
    "day_of_week", "is_weekend",
    # lagged demand (observed up to d-1)
    "lag_1", "lag_7", "lag_14", "same_weekday_mean_4w", "rolling_mean_7", "rolling_mean_28",
    "deviation_1",
    # lagged crowding (observed up to d-1)
    "overcrowded_share_lag_1", "standee_trips_lag_1",
]
TARGET = "total_boarded"


def build_features(history: pd.DataFrame, routes: pd.DataFrame, target_dates: list[date] | None = None) -> pd.DataFrame:
    """Feature rows for every route and every date from the first history date up to
    max(history end, target dates). Rows for dates without an observed target keep
    `total_boarded = NaN` (future forecasting).

    The frame is re-indexed to a complete daily grid per route before shifting, so a
    missing day can never silently turn `shift(1)` into a longer lag.
    """
    h = history.copy()
    h["cal_date"] = pd.to_datetime(h.cal_date)
    end = h.cal_date.max()
    if target_dates:
        end = max(end, pd.Timestamp(max(target_dates)))
    grid = pd.MultiIndex.from_product([sorted(h.route_id.unique()), pd.date_range(h.cal_date.min(), end)],
                                      names=["route_id", "cal_date"])
    f = h.set_index(["route_id", "cal_date"]).reindex(grid).reset_index()
    g = f.groupby("route_id", sort=False)
    y = g[TARGET]

    for k in (1, 7, 14, 21, 28):
        f[f"lag_{k}"] = y.shift(k)
    f["same_weekday_mean_4w"] = f[["lag_7", "lag_14", "lag_21", "lag_28"]].mean(axis=1, skipna=False)
    f["rolling_mean_7"] = y.transform(lambda s: s.shift(1).rolling(7).mean())
    f["rolling_mean_28"] = y.transform(lambda s: s.shift(1).rolling(28).mean())
    # yesterday relative to its own usual weekday level (day-to-day persistence signal)
    prev_weekday_level = pd.concat([y.shift(k) for k in (8, 15, 22, 29)], axis=1).mean(axis=1, skipna=False)
    f["deviation_1"] = f["lag_1"] / prev_weekday_level
    share = f["overcrowded_trips"] / f["trips_operated"]
    f["overcrowded_share_lag_1"] = share.groupby(f.route_id).shift(1)
    f["standee_trips_lag_1"] = g["standee_trips"].shift(1)

    f["day_of_week"] = f.cal_date.dt.weekday
    f["is_weekend"] = (f.day_of_week >= 5).astype(int)
    r = routes.set_index("route_id")
    f["service_code"] = f.route_id.map(r.service_type.map(SERVICE_CODES))
    for c in ("distance_km", "round_trip_min", "n_stops"):
        f[c] = f.route_id.map(r[c])
    keep = ["route_id", "cal_date", TARGET] + [c for c in FEATURES if c != "route_id"]
    return f[keep].copy()


def complete(frame: pd.DataFrame) -> pd.Series:
    """Rows whose features are all available (enough history)."""
    return frame[FEATURES].notna().all(axis=1)


def select(frame: pd.DataFrame, start: date, end: date) -> pd.DataFrame:
    m = (frame.cal_date >= pd.Timestamp(start)) & (frame.cal_date <= pd.Timestamp(end))
    return frame[m & complete(frame)].reset_index(drop=True)
