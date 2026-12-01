"""Store a recommendation: MySQL first (one transaction), then the MongoDB explanation.

Writes only `allocation_recommendation`, `recommendation_line` and
`recommendation_route_summary`. It never writes `daily_allocation`: a recommendation
takes effect only when an administrator approves it (`sp_approve_recommendation`).
The insert triggers on `recommendation_line` re-check availability and compatibility.
"""

from __future__ import annotations

import uuid
from datetime import datetime, timezone

from .data import Context
from .model import Problem, Solution, greedy, marginal_benefit, route_standee, standee_by_band, total_standee


def explain(problem: Problem, ctx: Context, sol: Solution) -> dict:
    """Numbers shown to the administrator (also stored in MongoDB)."""
    current = problem.current
    cur_by_route = route_standee(problem, current)
    rec_by_route = route_standee(problem, sol.assignment)
    upper_rec = route_standee(problem, sol.assignment, ctx.upper_loads)
    upper_cur = route_standee(problem, current, ctx.upper_loads)
    marg = marginal_benefit(problem, sol.assignment, ctx.seats_typical)
    bands = standee_by_band(problem, sol.assignment)
    g = greedy(problem)
    routes = []
    for r in problem.routes:
        routes.append({
            "route_id": r.route_id, "route_no": r.route_no, "predicted_demand": round(r.predicted_demand, 1),
            "min_service_buses": r.min_buses,
            "current_buses": sum(1 for v in current.values() if v == r.route_id),
            "recommended_buses": sum(1 for v in sol.assignment.values() if v == r.route_id),
            "current_standee_trips": round(cur_by_route[r.route_id], 1),
            "recommended_standee_trips": round(rec_by_route[r.route_id], 1),
            "upper_bound_standee_trips": round(upper_rec[r.route_id], 1),
            "min_service_shortfall": sol.shortfall[r.route_id],
            "marginal_benefit_next_bus": round(marg[r.route_id], 1),
            "bands": [{"band_id": b.band_id, "band_code": ctx.band_codes[b.band_id], "direction": b.direction,
                       **{k: round(v, 2) for k, v in bands[(r.route_id, b.band_id, b.direction)].items()}}
                      for b in r.bands],
        })
    return {
        "routes": routes,
        "totals": {
            "current_standee_trips": round(sum(cur_by_route.values()), 1),
            "recommended_standee_trips": round(sol.standee_trips, 1),
            "greedy_standee_trips": round(total_standee(problem, g), 1),
            "upper_bound_current_standee_trips": round(sum(upper_cur.values()), 1),
            "upper_bound_recommended_standee_trips": round(sum(upper_rec.values()), 1),
            "available_buses": len(problem.buses), "current_buses": len(current),
            "recommended_buses": sol.buses_used, "changes_vs_current": sol.changes,
            "min_service_shortfall": sum(sol.shortfall.values()),
        },
    }


def persist(cn, mdb, problem: Problem, ctx: Context, sol: Solution, expl: dict, created_by: int | None = None) -> dict:
    run_id = str(uuid.uuid4())
    cur = cn.cursor()
    cn.commit()                     # end any read transaction; the inserts below form one transaction
    try:
        cur.execute("""INSERT INTO allocation_recommendation
                         (target_date, model_version_id, status, reserve_fraction, expected_standee_trips,
                          min_service_shortfall, buses_used, changes_vs_current, solver_status, mongo_run_id, created_by)
                       VALUES (%s, %s, 'PENDING', %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (ctx.target, ctx.model_version_id, problem.reserve_fraction, round(sol.standee_trips, 1),
                     sum(sol.shortfall.values()), sol.buses_used, sol.changes, "/".join(sol.status), run_id, created_by))
        rec_id = cur.lastrowid
        cur.executemany("INSERT INTO recommendation_line (recommendation_id, bus_id, route_id) VALUES (%s, %s, %s)",
                        [(rec_id, bus, rid) for bus, rid in sorted(sol.assignment.items())])
        cur.executemany("""INSERT INTO recommendation_route_summary
                             (recommendation_id, route_id, predicted_demand, min_service_buses, current_buses,
                              recommended_buses, current_standee_trips, recommended_standee_trips, min_service_shortfall)
                           VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                        [(rec_id, r["route_id"], r["predicted_demand"], r["min_service_buses"], r["current_buses"],
                          r["recommended_buses"], r["current_standee_trips"], r["recommended_standee_trips"],
                          r["min_service_shortfall"]) for r in expl["routes"]])
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    finally:
        cur.close()

    doc = {
        "run_id": run_id,
        "recommendation_id": int(rec_id),
        "target_date": datetime.combine(ctx.target, datetime.min.time()),
        "created_at": datetime.now(timezone.utc).replace(microsecond=0),
        "parameters": {"model_version_id": ctx.model_version_id, "reserve_fraction": problem.reserve_fraction,
                       "max_buses": problem.max_buses, "status_quo_date": str(ctx.current_date),
                       "objective": "stage 1: min 1e6-scale * shortfall + standee-trips; "
                                    "stage 2: min changes vs current, then buses used"},
        "solver": {"name": "CBC (PuLP)", "stage1_status": sol.status[0], "stage2_status": sol.status[1],
                   "stage1_objective": float(sol.stage1_objective), "runtime_s": float(sol.runtime_s)},
        "routes": [{"route_id": int(r["route_id"]), "route_no": r["route_no"],
                    "marginal_benefit_next_bus": float(r["marginal_benefit_next_bus"]),
                    "current_buses": r["current_buses"], "recommended_buses": r["recommended_buses"],
                    "bands": [{"band_id": int(b["band_id"]), "band_code": b["band_code"], "direction": b["direction"],
                               "expected_load": float(b["expected_load"]), "seat_trips": float(b["seat_trips"]),
                               "standee_trips": float(b["standee_trips"])} for b in r["bands"]]}
                   for r in expl["routes"]],
        "totals": expl["totals"],
        "what_if": [
            {"scenario": "demand at the prediction's upper bound",
             "current_standee_trips": expl["totals"]["upper_bound_current_standee_trips"],
             "recommended_standee_trips": expl["totals"]["upper_bound_recommended_standee_trips"]},
            {"scenario": "greedy heuristic allocation", "standee_trips": expl["totals"]["greedy_standee_trips"]},
        ],
    }
    mdb.optimization_runs.insert_one(doc)
    return {"recommendation_id": int(rec_id), "run_id": run_id}
