"""Demand forecasts and ML model performance (Milestone 3 outputs)."""

from __future__ import annotations

from datetime import date, datetime

from flask import Blueprint, current_app, jsonify, request
from pymongo import DESCENDING

from .. import db
from ..auth import admin_required, current_user_id
from ..errors import ApiError
from ..schemas import Strict, parse

bp = Blueprint("ml", __name__, url_prefix="/api/admin/ml")


class ForecastIn(Strict):
    target_date: date


def _deployed() -> dict:
    run = db.mongo().ml_runs.find_one(sort=[("created_at", DESCENDING)])
    if not run:
        raise ApiError(404, "no_model", "No trained model yet: run `python -m bmtc_ml train`")
    return run


@bp.get("/models")
@admin_required
def models():
    rows = db.query("""SELECT model_version_id, algorithm, train_start, train_end, mae, rmse, wape, r2,
                              artifact_path, mongo_run_id, created_at
                         FROM model_version ORDER BY model_version_id DESC LIMIT 50""")
    run = db.mongo().ml_runs.find_one(sort=[("created_at", DESCENDING)], projection={"model_version_id": 1})
    return jsonify({"models": rows, "deployed_model_version_id": run["model_version_id"] if run else None})


@bp.get("/runs/latest")
@admin_required
def latest_run():
    run = _deployed()
    keep = ("run_id", "model_version_id", "algorithm", "features", "hyperparameters", "metrics",
            "feature_importances", "selection_rule", "splits")
    out = {k: run.get(k) for k in keep}
    out["created_at"] = run["created_at"].isoformat() if isinstance(run.get("created_at"), datetime) else None
    return jsonify({"run": out})


@bp.get("/forecasts")
@admin_required
def forecasts():
    """Predictions of the deployed model for a date, with bounds and (if already observed) actual demand."""
    raw = request.args.get("date")
    mv = int(request.args.get("model_version_id") or _deployed()["model_version_id"])
    if raw:
        d = date.fromisoformat(raw)
    else:
        last = db.one("SELECT MAX(cal_date) AS d FROM demand_prediction WHERE model_version_id = %s", (mv,))
        if not last or not last["d"]:
            raise ApiError(404, "not_found", "No predictions for this model")
        d = date.fromisoformat(last["d"])
    rows = db.query("""SELECT r.route_no, p.predicted_demand, p.lower_bound, p.upper_bound, a.total_boarded AS actual
                         FROM demand_prediction p JOIN route r USING (route_id)
                         LEFT JOIN daily_route_demand a ON a.route_id = p.route_id AND a.cal_date = p.cal_date
                        WHERE p.cal_date = %s AND p.model_version_id = %s ORDER BY r.route_id""", (d, mv))
    return jsonify({"date": d.isoformat(), "model_version_id": mv, "forecasts": rows})


@bp.post("/forecasts")
@admin_required
def run_forecast():
    """Run the one-day-ahead forecast for a date (needs observed demand up to the day before)."""
    body = parse(ForecastIn, request.get_json(silent=True))
    from bmtc_ml.predict import InsufficientHistory, predict      # imported lazily (heavy dependencies)
    try:
        out = predict(body.target_date, database=current_app.config["MYSQL"]["database"])
    except InsufficientHistory as e:
        raise ApiError(409, "insufficient_history", str(e))
    except FileNotFoundError as e:
        raise ApiError(409, "no_model", str(e))
    db.log_event("forecast.generated", "admin", current_user_id(), {"date": body.target_date.isoformat()})
    return jsonify({"date": body.target_date.isoformat(), "forecasts": out.to_dict("records")}), 201
