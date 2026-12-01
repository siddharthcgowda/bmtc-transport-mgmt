"""Trip schedule and passenger simulation for one route and one day.

For each direction, trips are processed in departure order. Passengers arrive at each
stop between consecutive bus passings, choose a destination further along the pattern,
and board up to the bus's crush capacity. Anyone left behind waits at that stop for the
next bus in the same direction (decision D2). Every generated passenger boards exactly
once, so the day's boardings equal the day's realised demand.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta

import numpy as np

from .common import DIRECTIONS, rng
from .demand import StopModel, cdf_at


@dataclass
class Pattern:
    stop_ids: np.ndarray        # (S,) database stop ids in order
    offsets: np.ndarray         # (S,) minutes from first stop, scaled to the running time
    running_min: float
    stops: StopModel


@dataclass
class RouteStatic:
    route_id: int
    service_code: str
    cycle_min: float
    layover_min: float
    patterns: dict[str, Pattern]
    cdf: dict[tuple[str, bool], np.ndarray]   # (direction, weekend) -> cumulative intensity
    service_start: float
    service_end: float


@dataclass
class DayResult:
    trips: list[dict] = field(default_factory=list)
    tickets: list[tuple] = field(default_factory=list)   # (trip_key, category, slab_idx, count, revenue)
    arrivals: int = 0
    boarded: int = 0
    over_crush_end_of_day: int = 0
    constrained_trips: int = 0


def bus_trips(static: RouteStatic, buses: list[int]) -> dict[str, list[tuple[float, int]]]:
    """Evenly spaced round trips. With n buses and cycle C (both running times + layover), bus j
    departs the TTMC at start + j*C/n + k*C and the far terminal half a layover after arriving
    there, so each direction has a regular headway of C/n. A bus whose far-terminal departure in
    this rhythm falls at or after the start of service begins the day at the far terminal (parked
    there overnight) and runs that trip first, so both directions have service from the start.

    (An earlier version alternated start terminals by bus index, which bunched departures into
    uneven gaps whenever n was odd; fixed in Milestone 4, see docs/DECISIONS.md D27.)"""
    n = len(buses)
    out: dict[str, list[tuple[float, int]]] = {d: [] for d in DIRECTIONS}
    if n == 0:
        return out
    f, t = static.patterns["FROM_TTMC"].running_min, static.patterns["TO_TTMC"].running_min
    cycle, half = static.cycle_min, static.layover_min / 2
    start, end = static.service_start, static.service_end
    for j, bus in enumerate(sorted(buses)):
        phase = start + j * cycle / n
        back = phase + f + half - cycle            # far-terminal departure one cycle earlier
        if back >= start and back + t <= end:
            out["TO_TTMC"].append((back, bus))
        k = 0
        while True:
            dep = phase + k * cycle
            if dep + f > end:
                break
            out["FROM_TTMC"].append((dep, bus))
            ret = dep + f + half
            if ret + t > end:
                break
            out["TO_TTMC"].append((ret, bus))
            k += 1
    for d in DIRECTIONS:
        out[d].sort()
    return out


def _band_factor(ops: dict, minute: float) -> float:
    h = minute / 60
    peak = 7.0 <= h < 10.5 or 16.5 <= h < 20.0
    return ops["peak_running_time_factor"] if peak else ops["offpeak_running_time_factor"]


def simulate_route_day(cfg: dict, static: RouteStatic, d: date, buses: list[int], demand: float,
                       crush: int, seats: int, slab_of: np.ndarray, fares: np.ndarray,
                       roster: dict[tuple[int, int], tuple[int, int]]) -> DayResult:
    seed = cfg["seed"]
    weekend = d.weekday() >= 5
    res = DayResult()
    schedule = bus_trips(static, buses)
    ops = cfg["operations"]
    split = 14 * 60
    shares = cfg["tickets"]["category_shares"][static.service_code]
    cats = [c for c in ("REGULAR", "SHAKTI", "PASS") if shares.get(c, 0) > 0]
    cat_p = np.array([shares[c] for c in cats])
    cat_p = cat_p / cat_p.sum()
    day_key = d.toordinal()

    for di, direction in enumerate(DIRECTIONS):
        trips = schedule[direction]
        if not trips:
            continue
        pat = static.patterns[direction]
        S, K = len(pat.stop_ids), len(trips)
        g = rng(seed, "passengers", static.route_id, di, day_key)
        go = rng(seed, "operations", static.route_id, di, day_key)
        gt = rng(seed, "tickets", static.route_id, di, day_key)

        dep = np.array([t[0] for t in trips])
        passing = dep[:, None] + pat.offsets[None, :]                    # (K, S)
        # Arrival windows at each stop: (previous passing, this passing]. Passengers plan around
        # the timetable, so each stop's daily intensity is renormalised over the hours that stop
        # is actually served (service start .. last passing). The daily total is unchanged.
        lower = np.vstack([np.full((1, S), static.service_start), passing[:-1]])
        cdf = static.cdf[(direction, weekend)]
        c_lo, c_hi = cdf_at(cdf, lower), cdf_at(cdf, passing)
        served = c_hi[-1] - c_lo[0]                                       # (S,) mass inside service at s
        mass = np.clip(c_hi - c_lo, 0.0, None) / np.where(served > 0, served, 1.0)[None, :]
        share = cfg["demand"]["direction_share_from_ttmc"]
        d_dir = demand * (share if direction == "FROM_TTMC" else 1 - share)
        n_arr = g.poisson(d_dir * pat.stops.board_weight[None, :] * mass)  # (K, S)
        pv = pat.stops.dest_prob.copy()
        pv[-1, -1] = 1.0                                                  # unused row (no boarding at last stop)
        pv = pv / pv.sum(axis=1, keepdims=True)
        arrivals = g.multinomial(n_arr, pv)                               # (K, S, S): by destination
        res.arrivals += int(n_arr.sum())

        queue = np.zeros((S, S), dtype=np.int64)
        tri = np.triu(np.ones((S, S), dtype=bool), 1)
        for k, (t_dep, bus) in enumerate(trips):
            last = k == K - 1
            want = arrivals[k] + queue                                    # waiting, by (stop, destination)
            board_tot = want.sum(axis=1)
            alight_tot = want.sum(axis=0)
            load = np.cumsum(board_tot) - np.cumsum(alight_tot)
            if last or load.max() <= crush:                               # fast path: everyone boards
                boarded = want
                queue[:] = 0
                peak = int(load.max())
                if last and peak > crush:
                    res.over_crush_end_of_day += 1
            else:                                                         # stop-by-stop with capacity
                res.constrained_trips += 1
                boarded = np.zeros((S, S), dtype=np.int64)
                onboard = np.zeros(S, dtype=np.int64)
                peak = 0
                for s in range(S):
                    onboard[s] = 0
                    w = want[s]
                    n_w = int(w.sum())
                    if n_w:
                        cap = crush - int(onboard.sum())
                        if n_w <= cap:
                            b = w
                        else:
                            b = g.multivariate_hypergeometric(w, max(cap, 0))
                        boarded[s] = b
                        queue[s] = w - b
                        onboard += b
                    else:
                        queue[s] = 0
                    peak = max(peak, int(onboard.sum()))
            total = int(boarded.sum())
            res.boarded += total

            # stop intervals travelled -> fare slab histogram (D14)
            gaps = np.nonzero(boarded)
            hist = np.bincount(gaps[1] - gaps[0], weights=boarded[gaps], minlength=S).astype(np.int64)
            slab_counts = np.bincount(slab_of[np.nonzero(hist)[0]], weights=hist[hist > 0],
                                      minlength=len(fares)).astype(np.int64)

            delay = float(go.gamma(ops["departure_delay_gamma"]["shape"], ops["departure_delay_gamma"]["scale_min"]))
            run = pat.running_min * _band_factor(ops, t_dep) * float(np.exp(go.normal(0, 0.05)))
            base = datetime(d.year, d.month, d.day)
            act_dep = base + timedelta(minutes=t_dep + delay)
            act_arr = act_dep + timedelta(minutes=run)
            shift = 0 if t_dep < split else 1
            driver, conductor = roster[(bus, shift)]
            key = (direction, round(t_dep, 4), bus)
            res.trips.append({
                "key": key, "cal_date": d, "bus_id": bus, "route_id": static.route_id,
                "direction": direction, "driver_id": driver, "conductor_id": conductor,
                "scheduled_departure": t_dep, "actual_departure": act_dep.replace(microsecond=0),
                "actual_arrival": act_arr.replace(microsecond=0),
                "total_boarded": total, "max_onboard": peak,
                "standing": max(0, peak - seats), "delay_min": delay,
            })
            for slab_idx in np.nonzero(slab_counts)[0]:
                n = int(slab_counts[slab_idx])
                split_counts = gt.multinomial(n, cat_p)
                for c, cnt in zip(cats, split_counts):
                    if cnt:
                        revenue = float(cnt * fares[slab_idx]) if c == "REGULAR" else 0.0
                        res.tickets.append((key, c, int(slab_idx), int(cnt), revenue))
        if int(queue.sum()) != 0:
            raise AssertionError("passengers left waiting at end of day")
    if res.arrivals != res.boarded:
        raise AssertionError(f"conservation violated: {res.arrivals} arrivals vs {res.boarded} boarded")
    return res
