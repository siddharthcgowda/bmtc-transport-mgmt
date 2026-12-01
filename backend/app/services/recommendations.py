"""Recommendation generation for the API, reusing the Milestone 4 optimizer package.

Generation only ever writes recommendation tables (PENDING) and the MongoDB explanation. A
checksum of `daily_allocation` is compared before and after; if it ever differed, the request
fails loudly. The official allocation changes only through `sp_approve_recommendation`.
"""

from __future__ import annotations

from datetime import date

from flask import current_app

from .. import db
from ..errors import ApiError


def allocation_checksum() -> tuple:
    row = db.one("SELECT COUNT(*) AS n, COALESCE(SUM(CRC32(CONCAT_WS(',', cal_date, bus_id, route_id, source))), 0) AS h "
                 "FROM daily_allocation")
    return int(row["n"]), int(row["h"])


def generate(target: date, reserve_fraction: float, user_id: int, run_forecast: bool = False) -> dict:
    from bmtc_optim.data import build_problem, load_config
    from bmtc_optim.model import solve
    from bmtc_optim.store import explain, persist

    cfg = load_config()
    mysql_db = current_app.config["MYSQL"]["database"]
    mongo_db = current_app.config["MONGO"]["database"]

    if run_forecast:
        from bmtc_ml.predict import InsufficientHistory, predict
        try:
            predict(target, database=mysql_db)
        except (InsufficientHistory, FileNotFoundError) as e:
            raise ApiError(409, "forecast_unavailable", str(e))

    before = allocation_checksum()
    cn = db.conn()
    cn.commit()
    try:
        problem, ctx = build_problem(cn, target, reserve_fraction, database=mongo_db,
                                     profile_window_days=cfg["profile_window_days"], n_quantiles=cfg["load_quantiles"])
    except LookupError as e:                      # no predictions / no trained model for that date
        raise ApiError(409, "missing_inputs", str(e))
    if not problem.buses:
        raise ApiError(409, "no_buses", f"No buses are available on {target}")
    sol = solve(problem, cfg["solver"]["time_limit_s"], cfg["solver"]["stage2_tolerance"])
    expl = explain(problem, ctx, sol)
    ids = persist(cn, db.mongo(), problem, ctx, sol, expl, created_by=user_id)
    if allocation_checksum() != before:           # defence in depth: must never happen
        raise RuntimeError("daily_allocation changed during recommendation generation")
    return {**ids, "totals": expl["totals"], "solver_status": "/".join(sol.status), "runtime_s": sol.runtime_s}
