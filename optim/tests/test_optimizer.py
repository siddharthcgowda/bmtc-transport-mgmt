"""Optimizer tests on small, hand-checkable problems (no database needed)."""

from __future__ import annotations

import pathlib
import random
import re

import pytest

from bmtc_optim.model import (Band, BusInput, Problem, RouteInput, count_changes, greedy, marginal_benefit,
                              solve, total_standee)

SEATS = 40


def route(rid, min_buses, load, tau=2.0, ratios=(1.0,)):
    """One route with one band per direction; `load` = expected sum of peak loads per direction."""
    return RouteInput(rid, f"R{rid}", min_buses,
                      [Band(1, "FROM_TTMC", load, tau, ratios), Band(1, "TO_TTMC", load / 2, tau, ratios)])


def buses(n, routes=(1, 2, 3), seats=SEATS, start=1):
    return [BusInput(i, seats, frozenset(routes)) for i in range(start, start + n)]


def per_route(sol):
    out = {}
    for rid in sol.assignment.values():
        out[rid] = out.get(rid, 0) + 1
    return out


# ---------------------------------------------------------------- priorities
def test_minimum_service_comes_before_standees():
    """Route 2 is very crowded, but route 1 still gets its minimum of 2 buses."""
    p = Problem([route(1, 2, 0.0), route(2, 1, 10_000.0)], buses(4, (1, 2)))
    sol = solve(p)
    assert per_route(sol) == {1: 2, 2: 2}
    assert sum(sol.shortfall.values()) == 0


def test_shortfall_is_reported_not_invented():
    """Not enough buses for every minimum: still a solution, with the shortfall reported."""
    p = Problem([route(1, 2, 100.0), route(2, 2, 100.0)], buses(3, (1, 2)))
    sol = solve(p)
    assert sol.status == ("Optimal", "Optimal")
    assert sol.buses_used == 3 and sum(sol.shortfall.values()) == 1


def test_buses_go_where_they_remove_most_standees():
    # one bus covers 80 seat-trips per direction (40 seats x 2 trips)
    p = Problem([route(1, 1, 100.0), route(2, 1, 400.0)], buses(5, (1, 2)))
    sol = solve(p)
    assert per_route(sol)[2] > per_route(sol)[1]
    assert sol.standee_trips == pytest.approx(total_standee(p, sol.assignment))


# ---------------------------------------------------------------- constraints
def test_compatibility_is_respected():
    p = Problem([route(1, 1, 1000.0), route(2, 1, 0.0)],
                [BusInput(1, SEATS, frozenset({2})), BusInput(2, SEATS, frozenset({1, 2})),
                 BusInput(3, SEATS, frozenset({1, 2}))])
    sol = solve(p)
    assert sol.assignment[1] == 2                      # bus 1 can only serve route 2


def test_each_bus_serves_at_most_one_route():
    p = Problem([route(1, 1, 500.0), route(2, 1, 500.0)], buses(6, (1, 2)))
    sol = solve(p)
    assert len(sol.assignment) == sum(per_route(sol).values()) <= 6


def test_reserve_floor_holds_buses_back():
    p = Problem([route(1, 1, 10_000.0)], buses(10, (1,)), reserve_fraction=0.2)
    assert solve(p).buses_used == 8                    # 10 - ceil(0.2 * 10)


def test_max_buses_cap():
    p = Problem([route(1, 1, 10_000.0)], buses(10, (1,)), max_buses=6)
    assert solve(p).buses_used == 6


def test_unneeded_buses_stay_in_reserve():
    p = Problem([route(1, 2, 10.0), route(2, 1, 10.0)], buses(12, (1, 2)))
    sol = solve(p)
    assert sol.standee_trips == 0 and sol.buses_used == 3   # only the minimum service is used


# ---------------------------------------------------------------- stage 2
def test_stage2_keeps_an_equally_good_current_allocation():
    p = Problem([route(1, 1, 150.0), route(2, 1, 150.0)], buses(4, (1, 2)),
                current={1: 1, 2: 1, 3: 2, 4: 2})
    sol = solve(p)
    assert sol.assignment == {1: 1, 2: 1, 3: 2, 4: 2} and sol.changes == 0


def test_stage2_preserves_stage1_and_minimises_changes():
    """Route 2 (load 230, 80 seat-trips per bus) needs 3 buses but has 2. Moving one bus from
    route 1 removes every standee; the solver moves exactly that one bus and keeps the spare
    capacity on route 1 rather than also sending a bus to reserve (which would be a 2nd change)."""
    p = Problem([route(1, 1, 50.0), route(2, 1, 230.0)], buses(5, (1, 2)),
                current={1: 1, 2: 1, 3: 1, 4: 2, 5: 2})
    sol = solve(p)
    stage1_only = total_standee(p, solve(Problem(p.routes, p.buses)).assignment)
    assert sol.standee_trips == pytest.approx(stage1_only, abs=1e-6) == 0    # Stage-1 optimum kept
    assert per_route(sol) == {1: 2, 2: 3}
    assert sol.changes == count_changes(p, sol.assignment) == 1


def test_changes_count_new_and_removed_buses():
    p = Problem([route(1, 1, 0.0)], buses(3, (1,)), current={1: 1, 2: 1})
    assert count_changes(p, {1: 1, 3: 1}) == 2           # bus 2 removed, bus 3 added


# ---------------------------------------------------------------- uneven loading
def test_uneven_loading_term_sees_crowding_the_average_hides():
    """One bus, 2 trips x 40 seats = 80 seat-trips, expected load 70: on average nobody stands.
    If half the trips are 50 % fuller than average (ratios 0.5 and 1.5), standees appear."""
    plain = Problem([RouteInput(1, "R1", 1, [Band(1, "FROM_TTMC", 70.0, 2.0)])], buses(1, (1,)))
    uneven = Problem([RouteInput(1, "R1", 1, [Band(1, "FROM_TTMC", 70.0, 2.0, (0.5, 1.5))])], buses(1, (1,)))
    a = {1: 1}
    assert total_standee(plain, a) == 0
    assert total_standee(uneven, a) == pytest.approx((0 + max(0, 1.5 * 70 - 80)) / 2)


def test_marginal_benefit_is_positive_only_where_crowded():
    p = Problem([route(1, 1, 10.0), route(2, 1, 400.0)], buses(2, (1, 2)))
    m = marginal_benefit(p, {1: 1, 2: 2}, SEATS)
    assert m[1] == 0 and m[2] > 0


# ---------------------------------------------------------------- consistency
@pytest.mark.parametrize("seed", range(5))
def test_ilp_matches_greedy_for_identical_buses(seed):
    """With identical, universally compatible buses the problem is separable and convex, so the
    greedy heuristic is optimal; the ILP must reach the same objective."""
    rnd = random.Random(seed)
    routes = [route(r, rnd.randint(1, 2), rnd.uniform(0, 600), rnd.uniform(1, 3), (0.6, 1.0, 1.4))
              for r in range(1, 6)]
    p = Problem(routes, buses(rnd.randint(8, 20), tuple(range(1, 6))))
    assert solve(p).standee_trips == pytest.approx(total_standee(p, greedy(p)), abs=1e-6)


def test_solution_is_deterministic():
    p = Problem([route(1, 1, 300.0), route(2, 1, 300.0), route(3, 1, 50.0)], buses(9))
    assert solve(p).assignment == solve(p).assignment


def test_optimizer_code_never_writes_daily_allocation():
    """Recommendations only: no INSERT/UPDATE/DELETE on daily_allocation anywhere in the package."""
    src = "\n".join(p.read_text() for p in (pathlib.Path(__file__).parents[1] / "bmtc_optim").glob("*.py"))
    assert not re.search(r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+`?daily_allocation", src, re.I)


def test_mixed_bus_types_and_partial_compatibility():
    """Two classes of bus (the schema still supports several types): big buses only fit route 1."""
    p = Problem([route(1, 1, 600.0), route(2, 1, 300.0)],
                [BusInput(i, 60, frozenset({1})) for i in (1, 2)] +
                [BusInput(i, 30, frozenset({1, 2})) for i in (3, 4, 5, 6)],
                current={1: 1, 3: 1, 4: 2})
    sol = solve(p)
    assert all(sol.assignment.get(b) in (None, 1) for b in (1, 2))          # compatibility per class
    brute = min(total_standee(p, a) for a in _all_assignments(p))
    assert sol.standee_trips == pytest.approx(brute, abs=1e-6)              # exact optimum
    assert sol.changes == count_changes(p, sol.assignment)


def _all_assignments(p):
    """Every feasible assignment of a tiny problem (for brute-force checking)."""
    import itertools
    options = [[None] + sorted(b.compatible) for b in p.buses]
    for combo in itertools.product(*options):
        a = {b.bus_id: r for b, r in zip(p.buses, combo) if r is not None}
        if all(sum(1 for v in a.values() if v == r.route_id) >= r.min_buses for r in p.routes):
            yield a
