"""Unit tests for the synthetic data generator (no database required)."""

from __future__ import annotations

import hashlib
from datetime import date

import numpy as np
import pytest

from bmtc_datagen import demand as dmd
from bmtc_datagen.common import load_config, load_reference, load_synthetic_defaults, slab_lookup
from bmtc_datagen.fleet import Planner, build_fleet, initial_plan, min_service, trips_per_bus
from bmtc_datagen.generate import generate
from bmtc_datagen.simulate import Pattern, RouteStatic, bus_trips, simulate_route_day

CFG = load_config()
BT, SLABS = load_synthetic_defaults()


# ---------------------------------------------------------------- configured defaults (D12, D14)
def test_defaults_come_from_the_single_sql_source():
    assert (BT.seating, BT.rated, BT.crush) == (40, 60, 80)
    assert [s.fare_inr for s in SLABS] == [10, 15, 20, 25, 30, 35]
    lookup = slab_lookup(SLABS, 70)
    assert lookup[3] == 0 and lookup[4] == 1 and lookup[70] == 5


# ---------------------------------------------------------------- demand model
def test_intensity_cdf_shape_and_mirroring():
    start, end = 300, 1380
    out = dmd.intensity_cdf(CFG, "IT_CORRIDOR", "FROM_TTMC", False, start, end)
    back = dmd.intensity_cdf(CFG, "IT_CORRIDOR", "TO_TTMC", False, start, end)
    assert out[start - 1] == 0 and out[-1] == pytest.approx(1.0) and np.all(np.diff(out) >= 0)
    morning = lambda c: c[630] - c[420]          # 07:00-10:30
    evening = lambda c: c[1200] - c[990]         # 16:30-20:00
    assert morning(out) > evening(out)           # outbound: morning peak dominates
    assert evening(back) > morning(back)         # return: evening peak dominates


def test_stop_model_probabilities():
    sm = dmd.build_stop_model(CFG, 1, "FROM_TTMC", 12)
    assert sm.board_weight.sum() == pytest.approx(1) and sm.board_weight[-1] == 0
    assert np.allclose(sm.dest_prob[:-1].sum(axis=1), 1)
    assert np.all(np.tril(sm.dest_prob) == 0)    # destinations only further along the pattern


def test_daily_demand_reproducible_and_weekend_lower_on_it_corridor():
    ref = load_reference(CFG)
    tpb = trips_per_bus(CFG, ref.routes)
    plan = initial_plan(CFG, ref.routes, tpb)
    days = [date(2026, 6, 1 + i) for i in range(14)]
    a = dmd.build_daily_demand(CFG, ref.routes, plan, tpb, 40, days).expected
    b = dmd.build_daily_demand(CFG, ref.routes, plan, tpb, 40, days).expected
    assert a.equals(b)
    it = ref.routes[ref.routes.route_no == "V-500CA"].route_id.iloc[0]
    x = a[a.route_id == it].assign(wd=lambda d: [c.weekday() for c in d.cal_date])
    assert x[x.wd >= 5].expected_demand.mean() < 0.7 * x[x.wd < 5].expected_demand.mean()


# ---------------------------------------------------------------- fleet & planner
def test_plan_meets_minimum_service_and_spares_cover_breakdowns():
    ref = load_reference(CFG)
    tpb = trips_per_bus(CFG, ref.routes)
    plan = initial_plan(CFG, ref.routes, tpb)
    ms = min_service(CFG, ref.routes)
    assert all(plan[r] >= ms[r] for r in plan)
    fleet = build_fleet(CFG, sum(plan.values()) + 5, 1)
    p = Planner(CFG, ref.routes, plan, fleet)
    home_bus = p.home[1][0]
    alloc = dict((b, r) for b, r in p.allocate_day(date(2026, 6, 1), {home_bus}))
    assert home_bus not in alloc
    assert sum(1 for r in alloc.values() if r == 1) == plan[1]       # a spare replaced it
    assert len(alloc) == len(set(alloc))                              # one route per bus


# ---------------------------------------------------------------- simulation on a toy route
def toy_static(n_stops=6):
    pats = {}
    for i, d in enumerate(("FROM_TTMC", "TO_TTMC")):
        sm = dmd.build_stop_model(CFG, 99, d, n_stops)
        pats[d] = Pattern(np.arange(1, n_stops + 1), np.linspace(0, 30, n_stops), 30.0, sm)
    cdf = {(d, w): dmd.intensity_cdf(CFG, "CITY", d, w, 300, 1380)
           for d in ("FROM_TTMC", "TO_TTMC") for w in (False, True)}
    return RouteStatic(99, "ORDINARY", 70.0, 10.0, pats, cdf, 300.0, 1380.0)


def test_bus_schedule_within_service_hours_and_staggered():
    st = toy_static()                                   # cycle 70: 30 + 30 min running, 10 layover
    sched = bus_trips(st, [1, 2])
    deps = [t for t, b in sched["FROM_TTMC"] if b == 1]
    assert deps[0] == 300 and np.allclose(np.diff(deps), 70)
    assert min(t for t, b in sched["FROM_TTMC"] if b == 2) == pytest.approx(335)
    assert sched["TO_TTMC"][0][0] == pytest.approx(300)  # bus 2 starts the day at the far terminal
    assert all(t + 30 <= 1380 for d in sched for t, _ in sched[d])


@pytest.mark.parametrize("n", [2, 3, 5, 8, 9])
def test_headways_are_even_in_both_directions(n):
    """Regular spacing whatever the number of buses (odd counts used to bunch departures)."""
    st = toy_static()
    sched = bus_trips(st, list(range(1, n + 1)))
    for d in ("FROM_TTMC", "TO_TTMC"):
        deps = np.array([t for t, _ in sched[d] if 480 <= t <= 1200])
        assert np.allclose(np.diff(deps), 70 / n), (d, np.diff(deps))
    assert all(t + 30 <= 1380 for d in sched for t, _ in sched[d])


@pytest.mark.parametrize("demand", [800, 9000])
def test_conservation_and_capacity(demand):
    """Every arrival boards once; loads never exceed crush; heavy demand forces waiting."""
    st = toy_static()
    roster = {(b, s): (1, 2) for b in (1, 2) for s in (0, 1)}
    res = simulate_route_day(CFG, st, date(2026, 6, 1), [1, 2], float(demand), BT.crush, BT.seating,
                             slab_lookup(SLABS, 10), np.array([s.fare_inr for s in SLABS]), roster)
    assert res.arrivals == res.boarded == sum(t["total_boarded"] for t in res.trips)
    assert all(t["max_onboard"] <= BT.crush for t in res.trips[:-1])
    assert sum(t[3] for t in res.tickets) == res.boarded               # tickets reconcile
    if demand > 5000:
        assert res.constrained_trips > 0                               # capacity binds, queue carried


# ---------------------------------------------------------------- reproducibility
def test_generation_is_deterministic(tmp_path):
    a, b = tmp_path / "a", tmp_path / "b"
    generate(days=3, workers=2, out_dir=a)
    generate(days=3, workers=3, out_dir=b)   # different parallelism, same result
    for f in sorted(p.name for p in a.iterdir() if p.name != "manifest.json"):
        assert hashlib.sha256((a / f).read_bytes()).hexdigest() == hashlib.sha256((b / f).read_bytes()).hexdigest(), f
