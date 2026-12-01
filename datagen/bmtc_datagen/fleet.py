"""Fleet, staff, maintenance and the historical ("current practice") allocation planner."""

from __future__ import annotations

import math
from datetime import date, timedelta

import numpy as np
import pandas as pd

from .common import hhmm_to_min, rng


# ---------------------------------------------------------------------------- planning quantities
def trips_per_bus(cfg: dict, routes: pd.DataFrame) -> dict[int, int]:
    """One-way trips one bus completes per day: two per full cycle within service hours."""
    out = {}
    for r in routes.itertuples():
        pol = cfg["service_policy"][r.service_code]
        span = hhmm_to_min(pol["end"]) - hhmm_to_min(pol["start"])
        out[int(r.route_id)] = 2 * int(span // r.cycle_min)
    return out


def min_service(cfg: dict, routes: pd.DataFrame) -> dict[int, int]:
    """N3: m[r] = max(1, ceil(cycle / max_headway))."""
    return {int(r.route_id): max(1, math.ceil(r.cycle_min / cfg["service_policy"][r.service_code]["max_headway_min"]))
            for r in routes.itertuples()}


def initial_plan(cfg: dict, routes: pd.DataFrame, tpb: dict[int, int]) -> dict[int, int]:
    """Buses per route needed to run the real GTFS weekday timetable, at least the policy minimum."""
    ms = min_service(cfg, routes)
    plan = {}
    for r in routes.itertuples():
        weekday_trips = r.from_ttmc_trips_weekday + r.to_ttmc_trips_weekday
        plan[int(r.route_id)] = max(ms[int(r.route_id)], math.ceil(weekday_trips / tpb[int(r.route_id)]))
    return plan


# ---------------------------------------------------------------------------- fleet & staff
def build_fleet(cfg: dict, n_buses: int, bus_type_id: int) -> pd.DataFrame:
    g = rng(cfg["seed"], "fleet")
    y0, y1 = cfg["fleet"]["commissioned_years"]
    days = (date(y1, 12, 31) - date(y0, 1, 1)).days
    commissioned = sorted(date(y0, 1, 1) + timedelta(days=int(x)) for x in g.integers(0, days, n_buses))
    return pd.DataFrame({
        "bus_id": np.arange(1, n_buses + 1),
        "registration_no": [f"SYN-BUS-{i:04d}" for i in range(1, n_buses + 1)],
        "bus_type_id": bus_type_id,
        "depot_id": 1,
        "commissioned_on": commissioned,
        "lifecycle": "ACTIVE",
    })


def build_staff(cfg: dict, n_buses: int) -> pd.DataFrame:
    """Drivers and conductors, each with one fixed weekly day off."""
    sc = cfg["staff"]
    per_role = math.ceil(n_buses * sc["shifts_per_bus_day"] * (1 + sc["pool_margin"]))
    g = rng(cfg["seed"], "staff")
    rows, sid = [], 1
    for role, prefix in (("DRIVER", "D"), ("CONDUCTOR", "C")):
        for i in range(1, per_role + 1):
            hired = date(2010, 1, 1) + timedelta(days=int(g.integers(0, 15 * 365)))
            rows.append({
                "staff_id": sid,
                "employee_code": f"SYN-{prefix}-{i:04d}",
                "full_name": f"Synthetic {role.title()} {i:04d}",
                "role": role,
                "depot_id": 1,
                "licence_no": f"SYN-LIC-{i:05d}" if role == "DRIVER" else None,
                "licence_valid_until": date(2030, 1, 1) + timedelta(days=int(g.integers(0, 5 * 365)))
                                       if role == "DRIVER" else None,
                "hired_on": hired,
                "is_active": 1,
                "weekly_off": int(g.integers(0, 7)),     # generator-only attribute (not loaded)
            })
            sid += 1
    return pd.DataFrame(rows)


def build_maintenance(cfg: dict, fleet: pd.DataFrame, dates: list[date]) -> pd.DataFrame:
    """Scheduled one-day services (staggered) and random breakdowns, without overlaps."""
    mc = cfg["maintenance"]
    every = mc["scheduled_every_days"]
    start, end = dates[0], dates[-1]
    rows = []
    for b in fleet.itertuples():
        g = rng(cfg["seed"], "maintenance", b.bus_id)
        busy: set[date] = set()
        for k, d in enumerate(dates):
            if (k + b.bus_id) % every == 0:
                rows.append((b.bus_id, "SCHEDULED", d, d, round(float(g.uniform(3000, 9000)), 2),
                             "Synthetic periodic service"))
                busy.add(d)
        d = start
        while d <= end:
            if d not in busy and g.random() < mc["breakdown_daily_probability"]:
                length = 1 + int(g.poisson(mc["breakdown_mean_extra_days"]))
                last = min(end, d + timedelta(days=length - 1))
                span = {d + timedelta(days=i) for i in range((last - d).days + 1)}
                if not span & busy:
                    rows.append((b.bus_id, "BREAKDOWN", d, last, round(float(g.uniform(2000, 25000)), 2),
                                 "Synthetic breakdown"))
                    busy |= span
                    d = last
            d += timedelta(days=1)
    m = pd.DataFrame(rows, columns=["bus_id", "maint_type", "start_date", "end_date", "cost_inr", "notes"])
    m = m.sort_values(["start_date", "bus_id", "maint_type"]).reset_index(drop=True)
    m.insert(0, "maintenance_id", np.arange(1, len(m) + 1))
    return m


def unavailable_by_date(maint: pd.DataFrame) -> dict[date, set[int]]:
    out: dict[date, set[int]] = {}
    for m in maint.itertuples():
        d = m.start_date
        while d <= m.end_date:
            out.setdefault(d, set()).add(int(m.bus_id))
            d += timedelta(days=1)
    return out


# ---------------------------------------------------------------------------- planner
class Planner:
    """Imitates current practice: a fixed monthly plan of buses per route, specific buses
    kept on the same route, spares substituting for unavailable buses, and a small
    monthly adjustment towards the most crowded route."""

    def __init__(self, cfg: dict, routes: pd.DataFrame, plan: dict[int, int], fleet: pd.DataFrame):
        self.cfg = cfg
        self.min_service = min_service(cfg, routes)
        self.plan = dict(plan)
        self.route_ids = sorted(plan)
        bus_ids = list(fleet.bus_id)
        self.home: dict[int, list[int]] = {}
        i = 0
        for rid in self.route_ids:                      # deterministic initial assignment
            self.home[rid] = bus_ids[i:i + plan[rid]]
            i += plan[rid]
        self.spares = bus_ids[i:]
        self.history: list[dict] = []

    def adjust_month(self, month: str, standee_per_bus: dict[int, float]) -> None:
        """Move up to `monthly_moves` buses from the least to the most crowded route."""
        moves = []
        for _ in range(self.cfg["planner"]["monthly_moves"]):
            donors = [r for r in self.route_ids if len(self.home[r]) > self.min_service[r]]
            if not donors:
                break
            src = min(donors, key=lambda r: (standee_per_bus.get(r, 0.0), r))
            dst = max(self.route_ids, key=lambda r: (standee_per_bus.get(r, 0.0), -r))
            if src == dst or standee_per_bus.get(dst, 0.0) <= standee_per_bus.get(src, 0.0):
                break
            bus = self.home[src].pop()
            self.home[dst].append(bus)
            moves.append((src, dst, bus))
            standee_per_bus[dst] = standee_per_bus[dst] * (len(self.home[dst]) - 1) / len(self.home[dst])
        self.history.append({"month": month, "moves": moves,
                             "buses": {r: len(self.home[r]) for r in self.route_ids}})

    def allocate_day(self, d: date, unavailable: set[int]) -> list[tuple[int, int]]:
        """(bus_id, route_id) pairs for one day; spares replace unavailable home buses."""
        spares = [b for b in self.spares if b not in unavailable]
        out = []
        for rid in self.route_ids:
            for bus in self.home[rid]:
                if bus not in unavailable:
                    out.append((bus, rid))
                elif spares:
                    out.append((spares.pop(0), rid))
        return out


# ---------------------------------------------------------------------------- crew
def roster_day(d: date, bus_ids: list[int], drivers: pd.DataFrame, conductors: pd.DataFrame,
               shifts: int) -> dict[tuple[int, int], tuple[int, int]]:
    """Assign one driver and one conductor per (bus, shift); nobody works twice a day or on
    their weekly day off. Rotates deterministically with the date."""
    wd = d.weekday()
    dr = [s for s, off in zip(drivers.staff_id, drivers.weekly_off) if off != wd]
    co = [s for s, off in zip(conductors.staff_id, conductors.weekly_off) if off != wd]
    need = len(bus_ids) * shifts
    if len(dr) < need or len(co) < need:
        raise RuntimeError(f"not enough staff on {d}")
    k = d.toordinal()
    dr = dr[k % len(dr):] + dr[:k % len(dr)]
    co = co[k % len(co):] + co[:k % len(co)]
    out, i = {}, 0
    for bus in sorted(bus_ids):
        for s in range(shifts):
            out[(bus, s)] = (int(dr[i]), int(co[i]))
            i += 1
    return out
