"""Shared helpers: configuration, reproducible seeding, synthetic defaults, reference data."""

from __future__ import annotations

import re
from dataclasses import dataclass
from datetime import date, timedelta
from pathlib import Path

import numpy as np
import pandas as pd
import yaml

REPO = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO / "datagen" / "config.yaml"
DEFAULTS_SQL = REPO / "db" / "mysql" / "init" / "05_synthetic_defaults.sql"
REFERENCE_DIR = REPO / "reference" / "data"
OUTPUT_DIR = REPO / "datagen" / "output"

DIRECTIONS = ("FROM_TTMC", "TO_TTMC")
TTMC_GTFS_ID = "station:banashankari"

# Stage identifiers for seeding. Every random draw is keyed by (global seed, stage, keys...),
# so results do not depend on processing order or on parallelism.
STAGES = {name: i for i, name in enumerate(
    ["fleet", "staff", "maintenance", "route_factor", "demand_noise", "stop_weights",
     "passengers", "operations", "tickets", "complaints", "planner"])}


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path) as fh:
        return yaml.safe_load(fh)


def rng(seed: int, stage: str, *keys: int) -> np.random.Generator:
    """Independent, reproducible generator for one stage and key tuple."""
    return np.random.default_rng(np.random.SeedSequence([seed, STAGES[stage], *[int(k) for k in keys]]))


def date_range(start: date, end: date) -> list[date]:
    return [start + timedelta(days=i) for i in range((end - start).days + 1)]


def hhmm_to_min(s: str) -> float:
    parts = [int(p) for p in str(s).split(":")]
    return parts[0] * 60 + parts[1] + (parts[2] / 60 if len(parts) > 2 else 0)


def min_to_hms(m: float) -> str:
    total = int(round(m * 60))
    return f"{total // 3600:02d}:{total % 3600 // 60:02d}:{total % 60:02d}"


# ---------------------------------------------------------------------------- synthetic defaults
@dataclass(frozen=True)
class BusType:
    bus_type_id: int
    model_name: str
    seating: int
    rated: int
    crush: int


@dataclass(frozen=True)
class FareSlab:
    fare_slab_id: int
    min_intervals: int
    max_intervals: int | None
    fare_inr: float


def load_synthetic_defaults(path: Path = DEFAULTS_SQL) -> tuple[BusType, list[FareSlab]]:
    """Read the bus type and fare slabs from the single configured source (D12, D14).

    The SQL file is the one place these values are set; the generator parses it so
    data generation and the database always agree.
    """
    sql = path.read_text()
    bt = re.search(r"INSERT INTO bus_type .*?VALUES\s*\((.*?)\);", sql, re.S)
    if not bt:
        raise ValueError("bus_type INSERT not found in 05_synthetic_defaults.sql")
    vals = [v.strip().strip("'") for v in re.split(r",(?=(?:[^']*'[^']*')*[^']*$)", bt.group(1))]
    bus_type = BusType(int(vals[0]), vals[1], int(vals[5]), int(vals[6]), int(vals[7]))

    block = re.search(r"INSERT INTO fare_slab .*?VALUES(.*?);", sql, re.S)
    if not block:
        raise ValueError("fare_slab INSERT not found in 05_synthetic_defaults.sql")
    slabs = []
    for m in re.finditer(r"\(\s*(\d+),\s*(\d+),\s*(\d+|NULL),\s*([\d.]+)", block.group(1)):
        slabs.append(FareSlab(int(m[1]), int(m[2]), None if m[3] == "NULL" else int(m[3]), float(m[4])))
    if bus_type.seating >= bus_type.rated or bus_type.rated >= bus_type.crush:
        raise ValueError("capacities must satisfy seating < rated < crush")
    return bus_type, sorted(slabs, key=lambda s: s.min_intervals)


def slab_lookup(slabs: list[FareSlab], max_intervals: int) -> np.ndarray:
    """Array mapping number of stop intervals -> index into `slabs`."""
    out = np.full(max_intervals + 1, -1, dtype=np.int64)
    for k, s in enumerate(slabs):
        hi = max_intervals if s.max_intervals is None else min(s.max_intervals, max_intervals)
        out[s.min_intervals:hi + 1] = k
    if (out[1:] < 0).any():
        raise ValueError("fare slabs do not cover every possible number of stop intervals")
    return out


# ---------------------------------------------------------------------------- reference data
@dataclass
class Reference:
    routes: pd.DataFrame       # one row per route, with route_id assigned
    stops: pd.DataFrame        # one row per stop, with stop_id assigned
    route_stops: pd.DataFrame  # ordered patterns
    timetable: pd.DataFrame


def load_reference(cfg: dict, directory: Path = REFERENCE_DIR) -> Reference:
    routes = pd.read_csv(directory / "routes.csv").sort_values("selection_rank").reset_index(drop=True)
    routes["route_id"] = routes["selection_rank"].astype(int)
    routes["service_code"] = routes["service_type"].map(cfg["service_type_codes"])
    if routes.service_code.isna().any():
        raise ValueError("unmapped service type in reference routes")
    lay = cfg["layover"]
    routes["layover_min"] = np.maximum(lay["minimum_min"],
                                       (lay["fraction_of_round_trip"] * routes.round_trip_running_min).round())
    routes["cycle_min"] = routes.round_trip_running_min + routes.layover_min

    stops = pd.read_csv(directory / "stops.csv", dtype={"gtfs_stop_id": str, "stop_code": str},
                        keep_default_na=False).sort_values("gtfs_stop_id").reset_index(drop=True)
    stops["stop_id"] = np.arange(1, len(stops) + 1)

    rs = pd.read_csv(directory / "route_stops.csv", dtype={"gtfs_stop_id": str})
    rs = rs.merge(routes[["route_no", "route_id"]], on="route_no").merge(
        stops[["gtfs_stop_id", "stop_id"]], on="gtfs_stop_id")
    rs = rs.sort_values(["route_id", "direction", "stop_sequence"]).reset_index(drop=True)

    tt = pd.read_csv(directory / "timetable.csv", dtype={"departure_time": str})
    tt = tt.merge(routes[["route_no", "route_id"]], on="route_no")
    return Reference(routes, stops, rs, tt)
