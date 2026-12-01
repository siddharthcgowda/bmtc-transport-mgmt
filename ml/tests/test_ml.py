"""ML pipeline tests (no database needed): leakage, features, splits, baselines, metrics,
reproducibility and the one-day-ahead forecasting rule."""

from __future__ import annotations

from datetime import date, timedelta

import numpy as np
import pandas as pd
import pytest

from bmtc_ml.common import load_config
from bmtc_ml.features import FEATURES, TARGET, build_features, complete, select
from bmtc_ml.models import SameWeekdayMean, SeasonalNaive, fit_model, grid, metrics
from bmtc_ml.predict import InsufficientHistory, forecast

START = date(2026, 6, 1)


def toy_history(days: int = 80, routes=(1, 2, 3), seed: int = 0) -> pd.DataFrame:
    g = np.random.default_rng(seed)
    rows = []
    for r in routes:
        for i in range(days):
            d = START + timedelta(days=i)
            y = 1000 * r * (0.6 if d.weekday() >= 5 else 1.0) * float(np.exp(g.normal(0, 0.05)))
            rows.append({"route_id": r, "cal_date": pd.Timestamp(d), TARGET: round(y),
                         "standee_trips": float(g.integers(0, 50)), "overcrowded_trips": float(g.integers(0, 5)),
                         "trips_operated": 40.0})
    return pd.DataFrame(rows)


def toy_routes(routes=(1, 2, 3)) -> pd.DataFrame:
    return pd.DataFrame({"route_id": list(routes), "route_no": [f"R{r}" for r in routes],
                         "service_type": "ORDINARY", "distance_km": 10.0, "round_trip_min": 90.0, "n_stops": 20.0})


def row(frame, route, d):
    return frame[(frame.route_id == route) & (frame.cal_date == pd.Timestamp(d))].iloc[0]


# ---------------------------------------------------------------- leakage
def test_features_for_day_d_ignore_day_d_and_later():
    h = toy_history()
    d = START + timedelta(days=50)
    base = build_features(h, toy_routes())
    tampered = h.copy()
    later = tampered.cal_date >= pd.Timestamp(d)
    tampered.loc[later, [TARGET, "standee_trips", "overcrowded_trips", "trips_operated"]] *= 7
    f2 = build_features(tampered, toy_routes())
    for r in (1, 2, 3):
        assert row(base, r, d)[FEATURES].equals(row(f2, r, d)[FEATURES])


def test_lag_values_and_same_weekday_mean():
    h = toy_history()
    f = build_features(h, toy_routes())
    d = START + timedelta(days=40)
    y = h.set_index(["route_id", "cal_date"])[TARGET]
    x = row(f, 2, d)
    assert x.lag_1 == y[(2, pd.Timestamp(d - timedelta(days=1)))]
    assert x.lag_7 == y[(2, pd.Timestamp(d - timedelta(days=7)))]
    expected = np.mean([y[(2, pd.Timestamp(d - timedelta(days=k)))] for k in (7, 14, 21, 28)])
    assert x.same_weekday_mean_4w == pytest.approx(expected)
    assert x.rolling_mean_7 == pytest.approx(np.mean([y[(2, pd.Timestamp(d - timedelta(days=k)))] for k in range(1, 8)]))


def test_missing_day_never_becomes_a_longer_lag():
    h = toy_history()
    gap = pd.Timestamp(START + timedelta(days=40))
    f = build_features(h[h.cal_date != gap], toy_routes())
    assert np.isnan(row(f, 1, gap + pd.Timedelta(days=1)).lag_1)


def test_first_complete_day_needs_29_days_of_history():
    f = build_features(toy_history(), toy_routes())
    first = f[complete(f)].cal_date.min()
    assert first == pd.Timestamp(START + timedelta(days=29))


# ---------------------------------------------------------------- splits
def test_configured_splits_are_chronological_and_disjoint():
    sp = load_config()["splits"]
    assert sp["train"]["end"] < sp["validation"]["start"] <= sp["validation"]["end"] < sp["test"]["start"]
    f = build_features(toy_history(days=80), toy_routes())
    a = select(f, START + timedelta(days=30), START + timedelta(days=59))
    b = select(f, START + timedelta(days=60), START + timedelta(days=79))
    assert a.cal_date.max() < b.cal_date.min() and len(a) == 90 and len(b) == 60


# ---------------------------------------------------------------- baselines & metrics
def test_baselines_use_only_past_values():
    f = select(build_features(toy_history(), toy_routes()), START + timedelta(days=30), START + timedelta(days=79))
    assert np.array_equal(SeasonalNaive().predict(f), f.lag_7.to_numpy(float))
    assert np.allclose(SameWeekdayMean().predict(f), f.same_weekday_mean_4w)


def test_metrics_known_values():
    m = metrics([100, 200, 300], [110, 190, 330])
    assert m["mae"] == pytest.approx(50 / 3)
    assert m["rmse"] == pytest.approx(np.sqrt((100 + 100 + 900) / 3))
    assert m["r2"] == pytest.approx(1 - 1100 / 20000)
    assert m["wape"] == pytest.approx(50 / 600)


def test_grid_expands_all_combinations():
    assert len(grid({"a": [1, 2], "b": [3, 4, 5]})) == 6


# ---------------------------------------------------------------- reproducibility
@pytest.mark.parametrize("kind,params", [("random_forest", {"n_estimators": 30, "min_samples_leaf": 2}),
                                         ("gradient_boosting", {"max_iter": 50})])
def test_training_is_reproducible(kind, params):
    f = select(build_features(toy_history(), toy_routes()), START + timedelta(days=30), START + timedelta(days=79))
    p1 = fit_model(kind, params, 7, f[FEATURES], f[TARGET]).predict(f[FEATURES])
    p2 = fit_model(kind, params, 7, f[FEATURES], f[TARGET]).predict(f[FEATURES])
    assert np.array_equal(p1, p2)


# ---------------------------------------------------------------- one-day-ahead forecasting
@pytest.fixture()
def bundle():
    f = select(build_features(toy_history(), toy_routes()), START + timedelta(days=30), START + timedelta(days=79))
    model = fit_model("random_forest", {"n_estimators": 30}, 1, f[FEATURES], f[TARGET])
    return {"model": model, "interval": {"rel_lower": -0.1, "rel_upper": 0.12}}


def test_forecast_next_day_with_interval(bundle):
    h = toy_history(days=80)
    target = START + timedelta(days=80)          # the day after the last observation
    out = forecast(h, toy_routes(), bundle, target)
    assert len(out) == 3 and (out.lower_bound <= out.predicted_demand).all() \
        and (out.predicted_demand <= out.upper_bound).all()


def test_forecast_ignores_observations_on_or_after_target(bundle):
    h = toy_history(days=80)
    target = START + timedelta(days=60)
    a = forecast(h[h.cal_date < pd.Timestamp(target)], toy_routes(), bundle, target)
    b = forecast(h, toy_routes(), bundle, target)           # history includes the target day and later
    pd.testing.assert_frame_equal(a, b)


def test_forecast_refuses_more_than_one_day_ahead(bundle):
    h = toy_history(days=80)
    with pytest.raises(InsufficientHistory):
        forecast(h, toy_routes(), bundle, START + timedelta(days=82))
    with pytest.raises(InsufficientHistory):
        forecast(toy_history(days=20), toy_routes(), bundle, START + timedelta(days=20))
