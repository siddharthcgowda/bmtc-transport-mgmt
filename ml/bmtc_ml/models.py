"""Baselines, learned models and metrics."""

from __future__ import annotations

import itertools

import numpy as np
import pandas as pd
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor

from .features import FEATURES, TARGET


# ---------------------------------------------------------------------------- baselines
class SeasonalNaive:
    """Baseline A: demand on the same weekday last week (lag 7)."""
    name, algorithm = "baseline_last_week", "Baseline A: same weekday last week"
    params: dict = {}

    def fit(self, X, y):
        return self

    def predict(self, X):
        return X["lag_7"].to_numpy(float)


class SameWeekdayMean:
    """Baseline B: mean of the same weekday over the previous four weeks."""
    name, algorithm = "baseline_4wk_mean", "Baseline B: 4-week same-weekday mean"
    params: dict = {}

    def fit(self, X, y):
        return self

    def predict(self, X):
        return X["same_weekday_mean_4w"].to_numpy(float)


# ---------------------------------------------------------------------------- learned models
def make_model(kind: str, params: dict, seed: int):
    if kind == "random_forest":
        return RandomForestRegressor(random_state=seed, n_jobs=-1, **params)
    if kind == "gradient_boosting":
        return HistGradientBoostingRegressor(random_state=seed, early_stopping=False,
                                             categorical_features=[FEATURES.index("route_id")], **params)
    raise ValueError(kind)


def fit_model(kind: str, params: dict, seed: int, X, y):
    """Fit, then predict single-threaded: a forest averages tree outputs across threads in a
    non-deterministic order, which changes the last floating-point digits. Training is
    deterministic for a fixed seed either way."""
    model = make_model(kind, params, seed).fit(X, y)
    if kind == "random_forest":
        model.set_params(n_jobs=1)
    return model


ALGORITHM_NAMES = {"random_forest": "RandomForestRegressor", "gradient_boosting": "HistGradientBoostingRegressor"}


def grid(spec: dict) -> list[dict]:
    keys = sorted(spec)
    return [dict(zip(keys, values)) for values in itertools.product(*(spec[k] for k in keys))]


# ---------------------------------------------------------------------------- metrics
def metrics(y, p) -> dict[str, float]:
    y, p = np.asarray(y, float), np.asarray(p, float)
    err = y - p
    ss_res = float(np.sum(err ** 2))
    ss_tot = float(np.sum((y - y.mean()) ** 2))
    return {
        "mae": float(np.mean(np.abs(err))),
        "rmse": float(np.sqrt(np.mean(err ** 2))),
        "r2": float(1 - ss_res / ss_tot) if ss_tot > 0 else float("nan"),
        "wape": float(np.sum(np.abs(err)) / np.sum(np.abs(y))),
        "n": int(len(y)),
    }


def metrics_by(frame: pd.DataFrame, pred_col: str, by: str) -> pd.DataFrame:
    rows = []
    for key, g in frame.groupby(by):
        rows.append({by: key, **metrics(g[TARGET], g[pred_col])})
    return pd.DataFrame(rows)
