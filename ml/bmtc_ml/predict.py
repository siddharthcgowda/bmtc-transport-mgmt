"""One-day-ahead demand forecast for a target date with the deployed model.

    python -m bmtc_ml predict --date 2026-12-01

The forecast for day d uses observations up to d-1 only. If d-1 has not been observed
yet the call fails rather than silently using older data. Results are written to
`demand_prediction` (the calendar dimension is extended if d is a future date).
"""

from __future__ import annotations

import json
from datetime import date

import joblib
import numpy as np
import pandas as pd

from .common import REPO, load_config, mysql_conn, read_history, read_routes
from .features import FEATURES, build_features


class InsufficientHistory(ValueError):
    pass


def load_registry(cfg: dict) -> dict:
    path = REPO / cfg["artifacts_dir"] / "registry.json"
    if not path.exists():
        raise FileNotFoundError("no trained model: run `python -m bmtc_ml train` first")
    return json.loads(path.read_text())


def forecast(history: pd.DataFrame, routes: pd.DataFrame, bundle: dict, target: date) -> pd.DataFrame:
    """Pure function: forecast every route for `target` from history strictly before it."""
    last_needed = pd.Timestamp(target) - pd.Timedelta(days=1)
    hist = history[history.cal_date < pd.Timestamp(target)]
    if hist.cal_date.max() < last_needed:
        raise InsufficientHistory(f"forecasts are one day ahead: need observations up to {last_needed.date()}, "
                                  f"latest is {hist.cal_date.max().date()}")
    frame = build_features(hist, routes, [target])
    rows = frame[frame.cal_date == pd.Timestamp(target)].reset_index(drop=True)
    if rows[FEATURES].isna().any().any():
        raise InsufficientHistory(f"not enough history (29 days) before {target}")
    pred = bundle["model"].predict(rows[FEATURES])
    lo, hi = bundle["interval"]["rel_lower"], bundle["interval"]["rel_upper"]
    return pd.DataFrame({"route_id": rows.route_id.astype(int), "cal_date": target,
                         "predicted_demand": np.round(pred, 1),
                         "lower_bound": np.round(pred * (1 + lo), 1), "upper_bound": np.round(pred * (1 + hi), 1)})


def predict(target: date, write: bool = True, database: str | None = None) -> pd.DataFrame:
    cfg = load_config()
    reg = load_registry(cfg)
    bundle = joblib.load(REPO / reg["artifact"])
    cn = mysql_conn(database)
    out = forecast(read_history(cn), read_routes(cn), bundle, target)
    out["model_version_id"] = reg["model_version_id"]
    if write:
        cur = cn.cursor()
        cur.execute("INSERT IGNORE INTO calendar_date (cal_date) VALUES (%s)", (target,))
        cur.executemany(
            """INSERT INTO demand_prediction (route_id, cal_date, model_version_id, predicted_demand,
                                              lower_bound, upper_bound) VALUES (%s,%s,%s,%s,%s,%s) AS n
               ON DUPLICATE KEY UPDATE predicted_demand = n.predicted_demand, lower_bound = n.lower_bound,
                                       upper_bound = n.upper_bound, created_at = CURRENT_TIMESTAMP""",
            [(int(r.route_id), target, int(r.model_version_id), float(r.predicted_demand),
              float(r.lower_bound), float(r.upper_bound)) for r in out.itertuples()])
        cn.commit()
    cn.close()
    return out
