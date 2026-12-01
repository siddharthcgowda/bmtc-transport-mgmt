"""Validate reference/data/*.csv for integrity and provenance.

Usage (from repository root):
    python reference/scripts/validate_reference.py

Exits non-zero if any check fails. Prints one line per check.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

import pandas as pd

DATA = Path(__file__).resolve().parents[1] / "data"
PROVENANCE = {"verified", "approximate", "synthetic"}
TTMC = "station:banashankari"
DIRECTIONS = {"FROM_TTMC", "TO_TTMC"}
DAY_TYPES = {"WEEKDAY", "SATURDAY", "SUNDAY"}

failures: list[str] = []


def check(name: str, ok: bool, detail: str = "") -> None:
    print(f"[{'PASS' if ok else 'FAIL'}] {name}{(' — ' + detail) if detail and not ok else ''}")
    if not ok:
        failures.append(name)


def load(name: str) -> pd.DataFrame:
    return pd.read_csv(DATA / name, dtype={"gtfs_stop_id": str, "stop_code": str, "departure_time": str})


routes = load("routes.csv")
stops = load("stops.csv")
rs = load("route_stops.csv")
tt = load("timetable.csv")
fares = load("fares_ttmc.csv")
sel = load("route_selection.csv")

# ---- provenance on every record
for name, df in [("routes", routes), ("stops", stops), ("route_stops", rs), ("timetable", tt), ("fares", fares)]:
    check(f"{name}: provenance values valid", df.provenance.isin(PROVENANCE).all())
    v = df[df.provenance == "verified"]
    check(f"{name}: every verified row has source_url", v.source_url.fillna("").str.startswith("http").all())
    check(f"{name}: every row has ISO accessed_on",
          df.accessed_on.astype(str).str.fullmatch(r"\d{4}-\d{2}-\d{2}").all())

# ---- scope
check("routes: count within approved 15-25", 15 <= len(routes) <= 25, str(len(routes)))
check("routes: route numbers unique", routes.route_no.is_unique)
check("selection: selected rows equal routes.csv",
      set(sel[sel.selected].route_no) == set(routes.route_no))
check("selection: no selected route passes through TTMC",
      (sel[sel.selected].pass_through_trips == 0).all())
check("selection: every selected route is eligible", sel[sel.selected].eligible.all())

# Decision D13: 500-A and V-500A (duplicate service identities in the source) are excluded.
# Exact string comparison only, so the distinct routes 500-CA and V-500CA are not affected.
EXCLUDED_BY_DECISION = {"500-A", "V-500A"}
check("selection: 500-A and V-500A excluded", not (set(routes.route_no) & EXCLUDED_BY_DECISION))
check("selection: 500-A and V-500A are recorded as ambiguous in route_selection.csv",
      sel[sel.route_no.isin(EXCLUDED_BY_DECISION)].exclusion_reason.str.contains("ambiguous").all()
      and set(sel.route_no) >= EXCLUDED_BY_DECISION)
check("selection: 500-CA and V-500CA kept as distinct routes", {"500-CA", "V-500CA"} <= set(routes.route_no))

# ---- referential integrity
check("route_stops: route_no -> routes", rs.route_no.isin(routes.route_no).all())
check("route_stops: gtfs_stop_id -> stops", rs.gtfs_stop_id.isin(stops.gtfs_stop_id).all())
check("stops: every stop is used", stops.gtfs_stop_id.isin(rs.gtfs_stop_id).all())
check("stops: ids unique", stops.gtfs_stop_id.is_unique)
check("timetable: route_no -> routes", tt.route_no.isin(routes.route_no).all())
check("fares: (route, direction, stop) -> route_stops",
      fares.merge(rs, on=["route_no", "direction", "gtfs_stop_id"]).shape[0] == len(fares))

# ---- structure of each route pattern
check("route_stops: directions valid", rs.direction.isin(DIRECTIONS).all())
check("route_stops: every route has both directions",
      (rs.groupby("route_no").direction.nunique() == 2).all())
seq_ok = rs.groupby(["route_no", "direction"]).stop_sequence.apply(
    lambda s: list(s) == list(range(1, len(s) + 1))).all()
check("route_stops: sequences contiguous from 1", seq_ok)
first = rs.sort_values("stop_sequence").groupby(["route_no", "direction"]).first()
last = rs.sort_values("stop_sequence").groupby(["route_no", "direction"]).last()
check("route_stops: FROM_TTMC patterns start at TTMC",
      (first.xs("FROM_TTMC", level="direction").gtfs_stop_id == TTMC).all())
check("route_stops: TO_TTMC patterns end at TTMC",
      (last.xs("TO_TTMC", level="direction").gtfs_stop_id == TTMC).all())
check("route_stops: TTMC appears only at a terminal",
      rs[rs.gtfs_stop_id == TTMC].merge(
          pd.concat([first.reset_index(), last.reset_index()])[["route_no", "direction", "stop_sequence"]],
          on=["route_no", "direction", "stop_sequence"]).shape[0] == (rs.gtfs_stop_id == TTMC).sum())
mono = rs.sort_values("stop_sequence").groupby(["route_no", "direction"]).distance_from_origin_km.apply(
    lambda s: s.is_monotonic_increasing).all()
check("route_stops: distance non-decreasing along route", mono)
check("route_stops: scheduled offsets non-negative", (rs.scheduled_offset_min >= 0).all())
check("route_stops: a stop appears once per route and direction (needed by the fare model)",
      not rs.duplicated(["route_no", "direction", "gtfs_stop_id"]).any())

# Decision D15: the source name is preserved; the stop is flagged as the TTMC.
ttmc_rows = stops[stops.gtfs_stop_id == TTMC]
check("stops: TTMC keeps the original source name 'Banashankari Bus Station'",
      len(ttmc_rows) == 1 and ttmc_rows.stop_name.iloc[0] == "Banashankari Bus Station"
      and bool(ttmc_rows.is_ttmc.iloc[0]) and int(stops.is_ttmc.sum()) == 1)

# ---- plausibility of route attributes
for col in ["from_ttmc_distance_km", "to_ttmc_distance_km"]:
    check(f"routes: {col} in (1, 80) km", routes[col].between(1, 80).all())
check("routes: round trip running time positive", (routes.round_trip_running_min > 0).all())
speed = (routes.from_ttmc_distance_km + routes.to_ttmc_distance_km) / (routes.round_trip_running_min / 60)
check("routes: implied average speed 8-40 km/h", speed.between(8, 40).all(), speed.round(1).tolist().__str__())
check("stops: coordinates inside Bengaluru region",
      stops.latitude.between(12.6, 13.4).all() and stops.longitude.between(77.2, 78.0).all())

# ---- timetable
check("timetable: day types valid", tt.day_type.isin(DAY_TYPES).all())
check("timetable: times HH:MM", tt.departure_time.str.fullmatch(r"\d{2}:\d{2}").all())
counts = tt.groupby(["route_no", "direction", "day_type"]).size()
expected_ok = True
for _, r in routes.iterrows():
    for d in DIRECTIONS:
        for day in DAY_TYPES:
            exp = r[f"{d.lower()}_trips_{day.lower()}"]
            if counts.get((r.route_no, d, day), 0) != exp:
                expected_ok = False
check("timetable: departure counts match routes.csv", expected_ok)

# ---- fares
check("fares: positive", (fares.fare_inr > 0).all())
check("fares: no conflicting values", not fares.conflicting_values.any(),
      f"{int(fares.conflicting_values.sum())} rows")

# ---- no synthetic-looking identifiers in reference data
check("reference data contains no synthetic fleet IDs",
      not any(df.astype(str).apply(lambda c: c.str.contains(r"SYN-", regex=False)).any().any()
              for df in [routes, stops, rs, tt, fares]))

print()
if failures:
    print(f"{len(failures)} check(s) FAILED")
    sys.exit(1)
print("All reference data checks passed.")
