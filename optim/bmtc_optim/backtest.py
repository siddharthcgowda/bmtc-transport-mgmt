"""Validate recommendations against current practice over the ML test month.

For every day, three allocations are compared on the same available fleet:

  current         the planner's actual allocation ("current practice", Milestone 2)
  optimized       the optimizer's recommendation, free to use every available bus
  same_fleet      the optimizer limited to the same number of buses as current practice
                  (isolates the effect of *re-allocating* from simply using idle spares)
  plain_band      the optimizer with the plain band model (no uneven-loading term, J = 1),
                  kept to document why the uneven-loading term is needed

The optimizer sees only out-of-sample predictions. Each allocation is then judged two ways:

  band model   expected standee-trips with the day's *actual* demand (optimizer's own model)
  simulation   an independent re-run of the Milestone 2 passenger simulator with each allocation
               (stop-level boarding, crush capacity, waiting), using the generator's latent demand.
               This is ground truth available only in the synthetic setting; it is never an input.
"""

from __future__ import annotations

import sys
from dataclasses import replace
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .data import REPO, actual_loads, build_problem, deployed_model_version, mysql_conn
from .model import solve, standee_by_band


def _band_standee(problem, assignment, loads) -> dict:
    return {k: v["standee_trips"] for k, v in standee_by_band(problem, assignment, loads).items()}


class Simulator:
    """Thin wrapper around the Milestone 2 passenger simulator."""

    def __init__(self):
        sys.path.insert(0, str(REPO / "datagen"))
        from bmtc_datagen import demand as dmd
        from bmtc_datagen.common import load_config, load_reference, load_synthetic_defaults, slab_lookup
        from bmtc_datagen.generate import build_static
        from bmtc_datagen.simulate import simulate_route_day
        self._sim = simulate_route_day
        self.cfg = load_config()
        ref = load_reference(self.cfg)
        self.bus_type, slabs = load_synthetic_defaults()
        self.static = build_static(self.cfg, ref, dmd.route_profiles(self.cfg, ref.routes))
        self.slab_of = slab_lookup(slabs, int(ref.route_stops.groupby(["route_id", "direction"]).size().max()))
        self.fares = np.array([s.fare_inr for s in slabs])
        truth = REPO / "datagen" / "output" / "_demand_truth.csv"
        if not truth.exists():
            raise FileNotFoundError("datagen/output/_demand_truth.csv missing: run `python -m bmtc_datagen generate`")
        t = pd.read_csv(truth, parse_dates=["cal_date"])
        self.latent = {(int(r.route_id), r.cal_date.date()): float(r.expected_demand) for r in t.itertuples()}

    def run(self, d: date, assignment: dict[int, int]) -> dict[int, dict]:
        by_route: dict[int, list[int]] = {}
        for bus, rid in assignment.items():
            by_route.setdefault(rid, []).append(bus)
        out = {}
        for rid, st in self.static.items():
            buses = sorted(by_route.get(rid, []))
            roster = {(b, s): (1, 2) for b in buses for s in (0, 1)}
            res = self._sim(self.cfg, st, d, buses, self.latent[(rid, d)], self.bus_type.crush,
                            self.bus_type.seating, self.slab_of, self.fares, roster)
            standing = [t["standing"] for t in res.trips]
            out[rid] = {"standee_trips": float(sum(standing)), "trips": len(standing),
                        "trips_with_standees": int(sum(1 for s in standing if s > 0)),
                        "constrained_trips": res.constrained_trips}
        return out


def plain(problem):
    """Same problem with the plain band model (every trip assumed equally full)."""
    return replace(problem, routes=[replace(r, bands=[replace(b, load_ratios=(1.0,)) for b in r.bands])
                                    for r in problem.routes])


def run(start: date, end: date, cfg: dict, simulate: bool = True) -> pd.DataFrame:
    cn = mysql_conn()
    mv = deployed_model_version()
    sim = Simulator() if simulate else None
    limit = cfg["solver"]["time_limit_s"]
    rows = []
    d = start
    while d <= end:
        problem, ctx = build_problem(cn, d, 0.0, mv, profile_window_days=cfg["profile_window_days"],
                                     n_quantiles=cfg["load_quantiles"])
        loads = actual_loads(cn, problem, d)
        current = dict(problem.current)
        allocations = {"current": current, "optimized": solve(problem, limit).assignment,
                       "plain_band": solve(plain(problem), limit).assignment}
        problem.max_buses = len(current)
        allocations["same_fleet"] = solve(problem, limit).assignment
        problem.max_buses = None
        flat = plain(problem)
        for name, alloc in allocations.items():
            sim_res = sim.run(d, alloc) if sim else {}
            for r in problem.routes:
                one = {k: v for k, v in alloc.items() if v == r.route_id}
                route_loads = {k: v for k, v in loads.items() if k[0] == r.route_id}
                row = {"cal_date": d, "allocation": name, "route_id": r.route_id, "route_no": r.route_no,
                       "buses": len(one),
                       "model_standee_trips_actual_demand": sum(
                           v for k, v in _band_standee(problem, one, route_loads).items() if k[0] == r.route_id),
                       "plain_model_standee_trips_actual_demand": sum(
                           v for k, v in _band_standee(flat, one, route_loads).items() if k[0] == r.route_id)}
                if sim:
                    row.update({f"sim_{k}": v for k, v in sim_res[r.route_id].items()})
                rows.append(row)
        d += timedelta(days=1)
    cn.close()
    return pd.DataFrame(rows)


def summarise(df: pd.DataFrame) -> dict:
    agg = {"buses": ("buses", "sum"), "model": ("model_standee_trips_actual_demand", "sum"),
           "plain_model": ("plain_model_standee_trips_actual_demand", "sum")}
    if "sim_standee_trips" in df:
        agg.update({"sim": ("sim_standee_trips", "sum"), "trips": ("sim_trips", "sum"),
                    "trips_with_standees": ("sim_trips_with_standees", "sum")})
    tot = df.groupby("allocation").agg(**agg)
    days = df.cal_date.nunique()
    tot["buses_per_day"] = tot.buses / days
    if "sim" in tot:
        tot["share_trips_with_standees"] = tot.trips_with_standees / tot.trips
    per_route = df.pivot_table(index="route_no", columns="allocation",
                               values=["buses", "model_standee_trips_actual_demand"] +
                                      (["sim_standee_trips"] if "sim_standee_trips" in df else []),
                               aggfunc="sum")
    per_day = df.groupby(["cal_date", "allocation"])[
        "sim_standee_trips" if "sim_standee_trips" in df else "model_standee_trips_actual_demand"].sum().unstack()
    not_worse = {a: int((per_day[a] <= per_day["current"]).sum()) for a in per_day.columns if a != "current"}
    return {"totals": tot, "per_route": per_route, "days": days, "days_not_worse": not_worse,
            "days_optimized_not_worse": not_worse["optimized"]}
