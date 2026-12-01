"""Build an optimization Problem for a target date from MySQL (and MongoDB for the deployed model)."""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from datetime import date, timedelta
from pathlib import Path

import mysql.connector
import numpy as np
import pandas as pd
import pymongo
import yaml

from .model import Band, BusInput, Problem, RouteInput

REPO = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO / "optim" / "config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path) as fh:
        return yaml.safe_load(fh)


def env() -> dict[str, str]:
    e = dict(os.environ)
    p = REPO / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                e.setdefault(k.strip(), v.strip())
    return e


def mysql_conn(database: str | None = None):
    e = env()
    return mysql.connector.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"), port=int(e.get("MYSQL_PORT", 3306)),
        user=e.get("MYSQL_USER", "bmtc_app"), password=e["MYSQL_PASSWORD"],
        database=database or e.get("MYSQL_DATABASE", "bmtc_ttmc"))


def mongo_db(database: str | None = None):
    e = env()
    client = pymongo.MongoClient(host=e.get("MONGO_HOST", "127.0.0.1"), port=int(e.get("MONGO_PORT", 27017)),
                                 username=e["MONGO_INITDB_ROOT_USERNAME"], password=e["MONGO_INITDB_ROOT_PASSWORD"],
                                 authSource="admin")
    return client, client[database or e.get("MONGO_DATABASE", "bmtc_ttmc")]


def _rows(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def _minutes(t) -> float:
    return t.total_seconds() / 60.0


@dataclass
class Context:
    """Everything the optimizer used, kept for storage and explanation."""
    target: date
    model_version_id: int
    current_date: date | None
    seats_typical: int
    upper_loads: dict = field(default_factory=dict)       # loads at the prediction's upper bound
    band_codes: dict = field(default_factory=dict)
    route_no: dict = field(default_factory=dict)
    profile_window: tuple = ()


def deployed_model_version(database: str | None = None) -> int:
    """The deployed model is the one named by the latest MongoDB ml_runs document (Milestone 3)."""
    client, mdb = mongo_db(database)
    try:
        doc = mdb.ml_runs.find_one(sort=[("created_at", -1)], projection={"model_version_id": 1})
    finally:
        client.close()
    if not doc:
        raise LookupError("no ML run found: run `python -m bmtc_ml train` first")
    return int(doc["model_version_id"])


def load_ratio_quantiles(cn, start: date, end: date, n_quantiles: int) -> dict[tuple[int, int, str], tuple]:
    """Uneven loading within a band: quantiles of each trip's peak load relative to the average
    peak load of its (route, day, band, direction), from trips in [start, end].
    The window function does the per-group averaging inside MySQL."""
    cur = cn.cursor()
    cur.execute("""SELECT route_id, band_id, direction,
                          max_onboard / NULLIF(AVG(max_onboard) OVER (PARTITION BY route_id, cal_date, band_id, direction), 0)
                     FROM v_trip_load WHERE cal_date BETWEEN %s AND %s AND band_id IS NOT NULL""", (start, end))
    df = pd.DataFrame(cur.fetchall(), columns=["route_id", "band_id", "direction", "rel"]).dropna()
    cur.close()
    probs = (np.arange(n_quantiles) + 0.5) / n_quantiles
    out = {}
    for (r, b, d), g in df.groupby(["route_id", "band_id", "direction"]):
        q = np.quantile(g.rel.astype(float).to_numpy(), probs)
        out[(int(r), int(b), d)] = tuple(float(x) for x in q / q.mean())     # keep the mean load unchanged
    return out


def build_problem(cn, target: date, reserve_fraction: float, model_version_id: int | None = None,
                  current_override: dict[int, int] | None = None, database: str | None = None,
                  profile_window_days: int = 28, n_quantiles: int = 20) -> tuple[Problem, Context]:
    cur = cn.cursor()
    mv = model_version_id or deployed_model_version(database)

    # ---- demand shape from the trailing window only (no information from the target day onwards):
    #      refresh route_band_profile (h, alpha) with the stored procedure, then trip-load quantiles
    w_start, w_end = target - timedelta(days=profile_window_days), target - timedelta(days=1)
    cur.callproc("sp_refresh_route_profiles", (w_start, w_end))
    cn.commit()
    ratios = load_ratio_quantiles(cn, w_start, w_end, n_quantiles) if n_quantiles > 1 else {}

    # ---- predictions of the chosen model for the target date
    preds = {int(r): (float(p), float(lo or p), float(hi or p)) for r, p, lo, hi in _rows(cur, """
        SELECT route_id, predicted_demand, lower_bound, upper_bound FROM demand_prediction
         WHERE cal_date = %s AND model_version_id = %s""", (target, mv))}
    route_rows = _rows(cur, """
        SELECT r.route_id, r.route_no, r.service_type, r.round_trip_min + r.layover_min,
               sp.service_start, sp.service_end, m.min_buses
          FROM route r JOIN service_policy sp ON sp.service_type = r.service_type
          JOIN v_route_min_service m ON m.route_id = r.route_id ORDER BY r.route_id""")
    missing = [r[1] for r in route_rows if int(r[0]) not in preds]
    if missing:
        raise LookupError(f"no predictions for {target} from model_version {mv} for routes {missing}: "
                          f"run `python -m bmtc_ml predict --date {target}` (or use --forecast)")

    bands = _rows(cur, "SELECT band_id, band_code, start_time, end_time FROM time_band ORDER BY band_id")
    profile = {(int(r), int(b), d): (float(h), float(a)) for r, b, d, h, a in _rows(cur, """
        SELECT route_id, band_id, direction, demand_share, critical_load_ratio FROM route_band_profile""")}

    routes, upper, route_no = [], {}, {}
    for rid, rno, _stype, cycle, s_start, s_end, m in route_rows:
        rid, cycle = int(rid), float(cycle)
        route_no[rid] = rno
        d_hat, _, d_hi = preds[rid]
        rb = []
        for band_id, _code, b_start, b_end in bands:
            overlap = max(0.0, min(_minutes(b_end), _minutes(s_end)) - max(_minutes(b_start), _minutes(s_start)))
            tau = overlap / cycle
            for direction in ("FROM_TTMC", "TO_TTMC"):
                h, a = profile.get((rid, int(band_id), direction), (0.0, 0.0))   # no history -> no demand
                rb.append(Band(int(band_id), direction, d_hat * h * a, tau,
                               ratios.get((rid, int(band_id), direction), (1.0,))))
                upper[(rid, int(band_id), direction)] = d_hi * h * a
        routes.append(RouteInput(rid, rno, int(m), rb, d_hat))

    # ---- available buses (procedure) and compatibility
    cur.callproc("sp_available_buses", (target,))
    # columns: bus_id, registration_no, bus_type_id, model_name, seating, rated, crush
    avail = [r for res in cur.stored_results() for r in res.fetchall()]
    compat: dict[int, set[int]] = {}
    for rid, type_id in _rows(cur, "SELECT route_id, bus_type_id FROM route_bus_type_compat"):
        compat.setdefault(int(type_id), set()).add(int(rid))
    buses = [BusInput(int(b[0]), int(b[4]), frozenset(compat.get(int(b[2]), set()))) for b in avail]

    # ---- status quo: allocation on the target date, else the latest earlier day
    current_date = None
    if current_override is not None:
        current = dict(current_override)
    else:
        row = _rows(cur, "SELECT MAX(cal_date) FROM daily_allocation WHERE cal_date <= %s", (target,))
        current_date = row[0][0]
        current = {int(b): int(r) for b, r in _rows(cur, "SELECT bus_id, route_id FROM daily_allocation WHERE cal_date = %s",
                                                    (current_date,))} if current_date else {}
    available_ids = {b.bus_id for b in buses}
    current = {b: r for b, r in current.items() if b in available_ids}       # unavailable buses cannot stay
    cur.close()

    seats = sorted(b.seats for b in buses)
    ctx = Context(target, mv, current_date, seats[len(seats) // 2] if seats else 0, upper,
                  {int(b[0]): b[1] for b in bands}, route_no, (w_start, w_end))
    return Problem(routes, buses, current, reserve_fraction), ctx


def actual_loads(cn, problem: Problem, target: date) -> dict:
    """Band loads from the *observed* demand of a past date (for backtesting only)."""
    cur = cn.cursor()
    actual = {int(r): float(y) for r, y in _rows(cur, "SELECT route_id, total_boarded FROM daily_route_demand "
                                                       "WHERE cal_date = %s", (target,))}
    cur.close()
    out = {}
    for r in problem.routes:
        for b in r.bands:
            scale = actual[r.route_id] / r.predicted_demand if r.predicted_demand else 0.0
            out[(r.route_id, b.band_id, b.direction)] = b.load * scale
    return out
