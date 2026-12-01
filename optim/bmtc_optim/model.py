"""Two-stage integer linear program for daily bus-to-route allocation (architecture §6, N1–N3).

Pure functions on plain data: no database access, so it is unit-testable.

Model (per bus; `solve` uses the equivalent per-class counts, see its docstring)

Stage 1   minimise  M · Σ_r u[r]  +  Σ_{r,b,dir} (1/J) Σ_j S[r,b,dir,j]
          s.t.      S[r,b,dir,j] ≥ ρ_j · L[r,b,dir] − Σ_i seats[i] · τ[r,b] · x[i,r]   (seat capacity, per direction)
                    Σ_r x[i,r] ≤ 1                                              (one route per bus per day)
                    x[i,r] exists only for compatible (bus, route) pairs        (compatibility)
                    Σ_i x[i,r] + u[r] ≥ m[r]                                    (minimum service, soft)
                    Σ_{i,r} x[i,r] ≤ |A| − ⌈ρ·|A|⌉   (and ≤ max_buses if set)    (reserve floor)
Stage 2   keep Σu ≤ u*, ΣS ≤ S*·(1 + tol); minimise (|A| + 1) · changes + buses_used,
          i.e. fewest changes versus the current allocation first, then fewest buses.

Uneven loading (sample-average approximation). Trips in a band are not equally full. ρ_j are
J quantiles of a trip's peak load relative to its band's average (from recent history), so
(1/J) Σ_j max(0, ρ_j·L − capacity) estimates Σ_trips max(0, peak load − seats). With a single
ρ = 1 this reduces to the plain band model, which only sees standees when the *average* trip
in a band is over seating capacity.
"""

from __future__ import annotations

import math
import time
from dataclasses import dataclass, field

import pulp

DIRECTIONS = ("FROM_TTMC", "TO_TTMC")


@dataclass(frozen=True)
class Band:
    band_id: int
    direction: str
    load: float              # L[r,b,dir]: expected sum over trips of peak onboard (passengers)
    trips_per_bus: float     # tau[r,b]: trips one bus makes in this band, per direction
    load_ratios: tuple[float, ...] = (1.0,)   # rho_j: relative trip-load quantiles (mean ~ 1)


@dataclass
class RouteInput:
    route_id: int
    route_no: str
    min_buses: int
    bands: list[Band]
    predicted_demand: float = 0.0


@dataclass(frozen=True)
class BusInput:
    bus_id: int
    seats: int
    compatible: frozenset[int]   # route_ids this bus may serve


@dataclass
class Problem:
    routes: list[RouteInput]
    buses: list[BusInput]                        # available buses only
    current: dict[int, int] = field(default_factory=dict)   # bus_id -> route_id (status quo)
    reserve_fraction: float = 0.0
    max_buses: int | None = None                 # optional cap (e.g. compare at equal fleet size)


@dataclass
class Solution:
    assignment: dict[int, int]                   # bus_id -> route_id (buses not listed stay in reserve)
    standee_trips: float                         # Stage-1 optimum, recomputed exactly
    shortfall: dict[int, int]                    # route_id -> buses below minimum service
    changes: int
    buses_used: int
    status: tuple[str, str]
    stage1_objective: float
    runtime_s: float


# ---------------------------------------------------------------------------- evaluation helpers
def seat_capacity(problem: Problem, assignment: dict[int, int]) -> dict[int, float]:
    seats = {b.bus_id: b.seats for b in problem.buses}
    out = {r.route_id: 0.0 for r in problem.routes}
    for bus, route in assignment.items():
        out[route] += seats.get(bus, 0)
    return out


def standee_by_band(problem: Problem, assignment: dict[int, int],
                    loads: dict[tuple[int, int, str], float] | None = None) -> dict[tuple[int, int, str], dict]:
    """Expected standee-trips per (route, band, direction) for a given assignment:
    max(0, L − seats · τ). `loads` overrides L (e.g. actual or upper-bound demand)."""
    cap = seat_capacity(problem, assignment)
    out = {}
    for r in problem.routes:
        for b in r.bands:
            key = (r.route_id, b.band_id, b.direction)
            load = b.load if loads is None else loads.get(key, 0.0)
            seat_trips = cap[r.route_id] * b.trips_per_bus
            standees = sum(max(0.0, q * load - seat_trips) for q in b.load_ratios) / len(b.load_ratios)
            out[key] = {"expected_load": load, "seat_trips": seat_trips, "standee_trips": standees}
    return out


def total_standee(problem: Problem, assignment: dict[int, int], loads=None) -> float:
    return sum(v["standee_trips"] for v in standee_by_band(problem, assignment, loads).values())


def route_standee(problem: Problem, assignment: dict[int, int], loads=None) -> dict[int, float]:
    out = {r.route_id: 0.0 for r in problem.routes}
    for (rid, _, _), v in standee_by_band(problem, assignment, loads).items():
        out[rid] += v["standee_trips"]
    return out


def count_changes(problem: Problem, assignment: dict[int, int]) -> int:
    """Buses whose assignment differs from the status quo (available buses only)."""
    return sum(1 for b in problem.buses if assignment.get(b.bus_id) != problem.current.get(b.bus_id))


def marginal_benefit(problem: Problem, assignment: dict[int, int], seats: int) -> dict[int, float]:
    """Reduction in expected standee-trips if one more bus with `seats` seats joined each route."""
    cap = seat_capacity(problem, assignment)
    out = {}
    def s(b, c):
        return sum(max(0.0, q * b.load - c * b.trips_per_bus) for q in b.load_ratios) / len(b.load_ratios)
    for r in problem.routes:
        c = cap[r.route_id]
        out[r.route_id] = sum(s(b, c) - s(b, c + seats) for b in r.bands)
    return out


def bus_limit(problem: Problem) -> int:
    limit = len(problem.buses) - math.ceil(problem.reserve_fraction * len(problem.buses) - 1e-9)
    return min(limit, problem.max_buses) if problem.max_buses is not None else limit


# ---------------------------------------------------------------------------- the ILP
def bus_classes(problem: Problem) -> dict[tuple, list[int]]:
    """Interchangeable buses: same seats and same set of compatible routes."""
    classes: dict[tuple, list[int]] = {}
    for b in problem.buses:
        classes.setdefault((b.seats, b.compatible), []).append(b.bus_id)
    return {k: sorted(v) for k, v in sorted(classes.items(), key=lambda kv: (kv[0][0], sorted(kv[0][1])))}


def solve(problem: Problem, time_limit_s: int = 120, tolerance: float = 1e-6) -> Solution:
    """Solve the two-stage ILP exactly on *counts* of interchangeable buses, then name the buses.

    Buses of one class (same seats, same compatible routes) are interchangeable, so the model
    decides y[c,r] = how many buses of class c serve route r. This is an exact reformulation of
    the per-bus model x[i,r] without its symmetry (which made branch-and-bound slow). For Stage 2,
    the number of buses whose assignment differs from the status quo is, per class,
        n_c − Σ_r k[c,r] − w[c],   k[c,r] ≤ min(y[c,r], current[c,r]) kept in place,
                                    w[c] ≤ min(current reserve, new reserve) kept in reserve,
    which `_name_buses` then achieves exactly.
    """
    t0 = time.time()
    routes = {r.route_id: r for r in problem.routes}
    classes = bus_classes(problem)
    keys = list(classes)
    solver = pulp.PULP_CBC_CMD(msg=False, timeLimit=time_limit_s, threads=1)
    cur_route = problem.current

    prob = pulp.LpProblem("allocation", pulp.LpMinimize)
    y = {(c, rid): pulp.LpVariable(f"y_{c}_{rid}", lowBound=0, upBound=len(classes[key]), cat="Integer")
         for c, key in enumerate(keys) for rid in sorted(key[1]) if rid in routes}
    u = {rid: pulp.LpVariable(f"u_{rid}", lowBound=0, cat="Integer") for rid in routes}
    S = {(r.route_id, b.band_id, b.direction, j): pulp.LpVariable(f"S_{r.route_id}_{b.band_id}_{b.direction}_{j}",
                                                                   lowBound=0)
         for r in problem.routes for b in r.bands for j in range(len(b.load_ratios))}
    weight_of = {(r.route_id, b.band_id, b.direction, j): 1.0 / len(b.load_ratios)
                 for r in problem.routes for b in r.bands for j in range(len(b.load_ratios))}

    for r in problem.routes:
        on_route = [(c, v) for (c, rid), v in y.items() if rid == r.route_id]
        for b in r.bands:
            capacity = pulp.lpSum(keys[c][0] * b.trips_per_bus * v for c, v in on_route)
            for j, q in enumerate(b.load_ratios):
                prob += (S[(r.route_id, b.band_id, b.direction, j)] >= q * b.load - capacity,
                         f"seats_{r.route_id}_{b.band_id}_{b.direction}_{j}")
        prob += pulp.lpSum(v for _, v in on_route) + u[r.route_id] >= r.min_buses, f"minsvc_{r.route_id}"
    for c, key in enumerate(keys):                     # each bus serves at most one route
        prob += pulp.lpSum(v for (cc, _), v in y.items() if cc == c) <= len(classes[key]), f"class_{c}"
    prob += pulp.lpSum(y.values()) <= bus_limit(problem), "fleet_and_reserve"

    big_m = sum(max(b.load_ratios) * b.load for r in problem.routes for b in r.bands) + 1.0  # > any attainable S
    sum_s = pulp.lpSum(weight_of[k] * v for k, v in S.items())
    sum_u = pulp.lpSum(u.values())
    prob.setObjective(big_m * sum_u + sum_s)
    st1 = pulp.LpStatus[prob.solve(solver)]
    if st1 != "Optimal":
        raise RuntimeError(f"Stage 1 not optimal: {st1}")
    u_star = int(round(sum(v.value() for v in u.values())))
    s_star = float(sum(weight_of[k] * v.value() for k, v in S.items()))
    stage1_objective = float(pulp.value(prob.objective))

    # ---- Stage 2: keep the Stage-1 result; fewest changes, then fewest buses
    prob += sum_u <= u_star, "keep_shortfall"
    prob += sum_s <= s_star * (1 + tolerance) + 1e-6, "keep_standees"
    changes = []
    for c, key in enumerate(keys):
        members = classes[key]
        current_on = {rid: sum(1 for b in members if cur_route.get(b) == rid) for rid in routes}
        current_reserve = sum(1 for b in members if b not in cur_route)
        kept = []
        for (cc, rid), v in y.items():
            if cc == c and current_on[rid] > 0:
                k = pulp.LpVariable(f"k_{c}_{rid}", lowBound=0, upBound=current_on[rid], cat="Integer")
                prob += k <= v, f"kept_{c}_{rid}"
                kept.append(k)
        w = pulp.LpVariable(f"w_{c}", lowBound=0, upBound=current_reserve, cat="Integer")
        prob += w <= len(members) - pulp.lpSum(v for (cc, _), v in y.items() if cc == c), f"reserve_kept_{c}"
        changes.append(len(members) - pulp.lpSum(kept) - w)
    weight = len(problem.buses) + 1
    prob.setObjective(weight * pulp.lpSum(changes) + pulp.lpSum(y.values()))
    st2 = pulp.LpStatus[prob.solve(solver)]
    if st2 != "Optimal":
        raise RuntimeError(f"Stage 2 not optimal: {st2}")

    counts = {(keys[c], rid): int(round(v.value())) for (c, rid), v in y.items() if v.value() > 0.5}
    assignment = _name_buses(classes, counts, cur_route)
    shortfall = {rid: max(0, routes[rid].min_buses - sum(1 for r in assignment.values() if r == rid)) for rid in routes}
    return Solution(assignment=assignment, standee_trips=total_standee(problem, assignment), shortfall=shortfall,
                    changes=count_changes(problem, assignment), buses_used=len(assignment), status=(st1, st2),
                    stage1_objective=stage1_objective, runtime_s=round(time.time() - t0, 3))


def _name_buses(classes: dict[tuple, list[int]], counts: dict[tuple, int], current: dict[int, int]) -> dict[int, int]:
    """Turn per-class route counts into named buses with the fewest changes: buses keep their
    current route where possible; buses released from other routes fill the remaining places
    before any reserve bus is brought in. Deterministic (lowest bus ids first)."""
    assignment: dict[int, int] = {}
    for key, members in classes.items():
        need = {rid: n for (k, rid), n in counts.items() if k == key}
        free_released, free_reserve = [], []
        for rid in sorted({current.get(b) for b in members if b in current}):
            on = [b for b in members if current.get(b) == rid]
            stay = min(need.get(rid, 0), len(on))
            for b in on[:stay]:
                assignment[b] = rid
            free_released += on[stay:]
            need[rid] = need.get(rid, 0) - stay
        free_reserve = [b for b in members if b not in current]
        pool = sorted(free_released) + free_reserve
        for rid in sorted(need):
            for _ in range(need[rid]):
                assignment[pool.pop(0)] = rid
    return assignment


# ---------------------------------------------------------------------------- greedy comparison
def greedy(problem: Problem) -> dict[int, int]:
    """Heuristic benchmark: satisfy minimum service, then repeatedly give a bus to the route
    where it removes the most expected standee-trips."""
    free = sorted(problem.buses, key=lambda b: (-b.seats, b.bus_id))
    assignment: dict[int, int] = {}
    limit = bus_limit(problem)
    for r in sorted(problem.routes, key=lambda r: r.route_id):
        for _ in range(r.min_buses):
            bus = next((b for b in free if r.route_id in b.compatible), None)
            if bus is None or len(assignment) >= limit:
                break
            assignment[bus.bus_id] = r.route_id
            free.remove(bus)
    while free and len(assignment) < limit:
        best = None
        cache: dict[int, dict[int, float]] = {}
        for bus in free:
            if bus.seats not in cache:
                cache[bus.seats] = marginal_benefit(problem, assignment, bus.seats)
            gains = cache[bus.seats]
            for rid in bus.compatible:
                if rid in gains and gains[rid] > 1e-9 and (best is None or gains[rid] > best[0]):
                    best = (gains[rid], bus, rid)
        if best is None:
            break
        assignment[best[1].bus_id] = best[2]
        free.remove(best[1])
    return assignment
