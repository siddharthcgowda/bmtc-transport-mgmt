"""Passenger demand model.

Daily demand per route (docs/SYNTHETIC_DATA_DESIGN.md §2):

    D[r, d] = Base[r] * DOW[profile(r), weekday(d)] * exp(u[r, d])
    u[r, d] = phi * u[r, d-1] + eta,   eta ~ N(0, sigma_r^2)

Within a day, demand is split by direction and spread over time with a smooth
intensity curve (base level + morning and evening peaks) per route profile.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import date

import numpy as np
import pandas as pd

from .common import DIRECTIONS, rng

MINUTES = np.arange(0, 24 * 60 + 1, dtype=float)  # minute grid for the cumulative intensity


def route_profiles(cfg: dict, routes: pd.DataFrame) -> dict[int, str]:
    by_no = {no: prof for prof, nos in cfg["demand"]["route_profile"].items() for no in nos}
    missing = set(routes.route_no) - set(by_no)
    if missing:
        raise ValueError(f"routes without a demand profile: {sorted(missing)}")
    return {int(r.route_id): by_no[r.route_no] for r in routes.itertuples()}


@dataclass
class DemandModel:
    base: dict[int, float]                 # weekday base demand per route
    route_factor: dict[int, float]
    sigma: dict[int, float]
    expected: pd.DataFrame                 # route_id, cal_date, expected_demand (latent mean)


def build_daily_demand(cfg: dict, routes: pd.DataFrame, planned_buses: dict[int, int],
                       trips_per_bus: dict[int, int], seats: int, dates: list[date]) -> DemandModel:
    """Latent expected demand per route and day (the realised count is Poisson around it)."""
    dm = cfg["demand"]
    seed = cfg["seed"]
    profiles = route_profiles(cfg, routes)
    base, factor, sigma, rows = {}, {}, {}, []
    lo, hi = dm["route_factor_range"]
    slo, shi = dm["noise_sigma_range"]
    for r in routes.itertuples():
        rid = int(r.route_id)
        g = rng(seed, "route_factor", rid)
        factor[rid] = float(g.uniform(lo, hi))
        sigma[rid] = float(g.uniform(slo, shi))
        weekday_trips = planned_buses[rid] * trips_per_bus[rid]
        base[rid] = weekday_trips * seats * dm["load_factor"] * factor[rid]
        dow = dm["day_of_week"][profiles[rid]]
        noise = rng(seed, "demand_noise", rid)
        u = 0.0
        for d in dates:
            u = dm["ar1_phi"] * u + noise.normal(0.0, sigma[rid])
            rows.append((rid, d, base[rid] * dow[d.weekday()] * float(np.exp(u))))
    expected = pd.DataFrame(rows, columns=["route_id", "cal_date", "expected_demand"])
    return DemandModel(base, factor, sigma, expected)


def intensity_cdf(cfg: dict, profile: str, direction: str, weekend: bool,
                  start_min: float, end_min: float) -> np.ndarray:
    """Normalised cumulative arrival intensity on the minute grid, zero outside service hours."""
    tod = cfg["demand"]["time_of_day"][profile]
    am, pm = tod["am"], tod["pm"]
    if direction == "TO_TTMC":          # mirror: the evening peak dominates the return direction
        am, pm = ({**am, "weight": pm["weight"]}, {**pm, "weight": am["weight"]})
    damp = cfg["demand"]["weekend_peak_damping"] if weekend else 1.0
    h = MINUTES / 60.0
    lam = np.full_like(h, tod["base"])
    for peak in (am, pm):
        lam += damp * peak["weight"] * np.exp(-0.5 * ((h - peak["centre"]) / peak["width"]) ** 2)
    if weekend:
        b = cfg["demand"]["weekend_midday_bump"]
        lam += b["weight"] * np.exp(-0.5 * ((h - b["centre"]) / b["width"]) ** 2)
    lam[(MINUTES < start_min) | (MINUTES > end_min)] = 0.0
    cdf = np.concatenate([[0.0], np.cumsum((lam[1:] + lam[:-1]) / 2)])
    return cdf / cdf[-1]


def cdf_at(cdf: np.ndarray, minutes: np.ndarray) -> np.ndarray:
    return np.interp(minutes, MINUTES, cdf)


@dataclass
class StopModel:
    board_weight: np.ndarray   # (S,) probability that a boarding happens at stop i
    dest_prob: np.ndarray      # (S, S) P[destination j | boarding at i], zero for j <= i


def build_stop_model(cfg: dict, route_id: int, direction: str, n_stops: int) -> StopModel:
    sc = cfg["demand"]["stops"]
    g = rng(cfg["seed"], "stop_weights", route_id, DIRECTIONS.index(direction))
    origin = g.lognormal(0.0, sc["stop_weight_lognormal_sigma"], n_stops)
    attract = g.lognormal(0.0, sc["stop_weight_lognormal_sigma"], n_stops)
    origin[0] *= sc["origin_terminal_weight"]
    origin[-1] = 0.0                                 # nobody boards at the last stop
    attract[-1] *= sc["destination_terminal_weight"]
    board = origin / origin.sum()
    decay = max(3.0, sc["trip_length_decay_fraction"] * n_stops)
    idx = np.arange(n_stops)
    gap = idx[None, :] - idx[:, None]
    p = np.where(gap > 0, attract[None, :] * np.exp(-gap / decay), 0.0)
    rows = p.sum(axis=1, keepdims=True)
    p = np.divide(p, rows, out=np.zeros_like(p), where=rows > 0)
    return StopModel(board, p)
