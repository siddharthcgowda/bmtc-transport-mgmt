"""Generate six months of synthetic operational data into datagen/output/.

    python -m bmtc_datagen generate [--days N] [--workers W]
"""

from __future__ import annotations

import hashlib
import json
import math
import multiprocessing as mp
import string
import time
from collections import defaultdict
from datetime import date, datetime, timedelta
from pathlib import Path

import numpy as np
import pandas as pd

from . import demand as dmd
from .common import (DIRECTIONS, OUTPUT_DIR, TTMC_GTFS_ID, date_range, hhmm_to_min, load_config,
                     load_reference, load_synthetic_defaults, min_to_hms, rng, slab_lookup)
from .fleet import (Planner, build_fleet, build_maintenance, build_staff, initial_plan, min_service,
                    roster_day, trips_per_bus, unavailable_by_date)
from .simulate import Pattern, RouteStatic, simulate_route_day

# Worker state, set once per worker process by _init (portable: works with "spawn" on Windows)
_W: dict = {}


def _init(state: dict) -> None:
    _W.update(state)


def _worker(task):
    route_id, days = task
    st = _W["static"][route_id]
    out = []
    for d, buses, mean_demand, roster in days:
        out.append((d, simulate_route_day(_W["cfg"], st, d, buses, mean_demand, _W["crush"], _W["seats"],
                                          _W["slab_of"], _W["fares"], roster)))
    return route_id, out


def build_static(cfg, ref, profiles) -> dict[int, RouteStatic]:
    statics = {}
    for r in ref.routes.itertuples():
        rid = int(r.route_id)
        pol = cfg["service_policy"][r.service_code]
        start, end = hhmm_to_min(pol["start"]), hhmm_to_min(pol["end"])
        pats = {}
        for direction in DIRECTIONS:
            p = ref.route_stops[(ref.route_stops.route_id == rid) & (ref.route_stops.direction == direction)]
            running = float(getattr(r, f"{direction.lower()}_running_time_min"))
            off = p.scheduled_offset_min.to_numpy(float)
            off = off / off[-1] * running if off[-1] > 0 else np.linspace(0, running, len(off))
            pats[direction] = Pattern(p.stop_id.to_numpy(), off, running,
                                      dmd.build_stop_model(cfg, rid, direction, len(p)))
        cdf = {(direction, wk): dmd.intensity_cdf(cfg, profiles[rid], direction, wk, start, end)
               for direction in DIRECTIONS for wk in (False, True)}
        statics[rid] = RouteStatic(rid, r.service_code, float(r.cycle_min), float(r.layover_min),
                                   pats, cdf, start, end)
    return statics


def _complaints(cfg, trips: pd.DataFrame, route_no: dict[int, str]) -> list[dict]:
    cc = cfg["complaints"]
    g = rng(cfg["seed"], "complaints")
    lam = (cc["base_rate_per_trip"] + cc["per_standing_passenger"] * trips.standing.to_numpy()
           + cc["late_departure_rate"] * (trips.delay_min.to_numpy() > cc["late_departure_threshold_min"]))
    counts = g.poisson(lam)
    others = ["SKIPPED_STOP", "STAFF_BEHAVIOUR", "BUS_CONDITION", "CLEANLINESS", "SAFETY", "FARE_TICKETING", "OTHER"]
    text = {
        "OVERCROWDING": "The bus was overcrowded and many passengers had to stand for most of the journey.",
        "DELAY": "The bus departed much later than scheduled and we waited a long time at the stop.",
        "SKIPPED_STOP": "The bus did not stop at my stop even though passengers were waiting.",
        "STAFF_BEHAVIOUR": "The staff member was rude when I asked for help with my ticket.",
        "BUS_CONDITION": "Several seats were broken and a window would not close.",
        "CLEANLINESS": "The bus floor and seats were dirty during the trip.",
        "SAFETY": "The bus was driven too fast and braked very suddenly several times.",
        "FARE_TICKETING": "I was charged an incorrect fare for my journey.",
        "OTHER": "General feedback about this bus service.",
    }
    alphabet = np.array(list(string.ascii_uppercase + string.digits))
    seen, docs = set(), []
    idx = np.repeat(np.arange(len(trips)), counts)
    for i in idx:
        t = trips.iloc[i]
        if t.standing > 0 and g.random() < min(0.9, 0.3 + t.standing / 40):
            cat = "OVERCROWDING"
        elif t.delay_min > cc["late_departure_threshold_min"] and g.random() < 0.7:
            cat = "DELAY"
        else:
            cat = others[int(g.integers(0, len(others)))]
        created = t.actual_arrival + timedelta(hours=float(g.uniform(0.2, 48)))
        while True:
            code = f"CMP-{created:%Y%m%d}-{''.join(g.choice(alphabet, 6))}"
            if code not in seen:
                seen.add(code)
                break
        history = [{"status": "OPEN", "at": created}]
        u = g.random()
        if u < cc["resolved_share"]:
            history.append({"status": "IN_PROGRESS", "at": created + timedelta(hours=float(g.uniform(2, 48)))})
            history.append({"status": "RESOLVED", "at": history[-1]["at"] + timedelta(hours=float(g.uniform(4, 120))),
                            "note": "Synthetic resolution"})
        elif u < cc["resolved_share"] + 0.15:
            history.append({"status": "IN_PROGRESS", "at": created + timedelta(hours=float(g.uniform(2, 48)))})
        details = {}
        if cat == "OVERCROWDING":
            details = {"standing_passengers_observed": int(t.standing)}
        elif cat == "DELAY":
            details = {"delay_minutes": round(float(t.delay_min), 1)}
        docs.append({
            "tracking_code": code, "kind": "COMPLAINT", "category": cat, "description": text[cat],
            "status": history[-1]["status"],
            "refs": {"route_id": int(t.route_id), "route_no": route_no[int(t.route_id)],
                     "bus_id": int(t.bus_id), "trip_id": int(t.trip_id)},
            "incident_at": t.actual_departure, "details": details, "status_history": history,
            "created_at": created, "updated_at": history[-1]["at"], "data_origin": "synthetic",
        })
    return docs


def generate(days: int | None = None, workers: int | None = None, out_dir: Path = OUTPUT_DIR,
             cfg: dict | None = None) -> dict:
    t0 = time.time()
    cfg = cfg or load_config()
    bus_type, slabs = load_synthetic_defaults()
    ref = load_reference(cfg)
    start = date.fromisoformat(str(cfg["period"]["start"]))
    end = date.fromisoformat(str(cfg["period"]["end"]))
    dates = date_range(start, end)
    if days:
        dates = dates[:days]

    routes = ref.routes
    tpb = trips_per_bus(cfg, routes)
    plan = initial_plan(cfg, routes, tpb)
    n_buses = math.ceil(sum(plan.values()) * (1 + cfg["fleet"]["spare_fraction"]))
    fleet = build_fleet(cfg, n_buses, bus_type.bus_type_id)
    staff = build_staff(cfg, n_buses)
    maint = build_maintenance(cfg, fleet, dates)
    unavailable = unavailable_by_date(maint)
    profiles = dmd.route_profiles(cfg, routes)
    model = dmd.build_daily_demand(cfg, routes, plan, tpb, bus_type.seating, dates)
    exp_lookup = {(r.route_id, r.cal_date): r.expected_demand for r in model.expected.itertuples()}

    max_int = int(ref.route_stops.groupby(["route_id", "direction"]).size().max())
    slab_of = slab_lookup(slabs, max_int)
    fares = np.array([s.fare_inr for s in slabs])
    statics = build_static(cfg, ref, profiles)
    state = dict(cfg=cfg, static=statics, crush=bus_type.crush, seats=bus_type.seating, slab_of=slab_of, fares=fares)

    planner = Planner(cfg, routes, plan, fleet)
    drivers = staff[staff.role == "DRIVER"]
    conductors = staff[staff.role == "CONDUCTOR"]
    shifts = cfg["staff"]["shifts_per_bus_day"]

    allocation_rows, trip_rows, ticket_rows = [], [], []
    stats = defaultdict(int)
    realised = {}
    months = sorted({(d.year, d.month) for d in dates})
    ctx = mp.get_context("spawn")
    with ctx.Pool(workers or mp.cpu_count(), initializer=_init, initargs=(state,)) as pool:
        for mi, (y, m) in enumerate(months):
            mdates = [d for d in dates if (d.year, d.month) == (y, m)]
            per_route = defaultdict(list)
            for d in mdates:
                alloc = planner.allocate_day(d, unavailable.get(d, set()))
                roster = roster_day(d, [b for b, _ in alloc], drivers, conductors, shifts)
                by_route = defaultdict(list)
                for bus, rid in alloc:
                    by_route[rid].append(bus)
                    allocation_rows.append((d, bus, rid))
                for rid in planner.route_ids:
                    buses = sorted(by_route[rid])
                    per_route[rid].append((d, buses, exp_lookup[(rid, d)],
                                           {k: v for k, v in roster.items() if k[0] in set(buses)}))
            standees, bus_days = defaultdict(float), defaultdict(int)
            for rid, results in pool.imap_unordered(_worker, sorted(per_route.items())):
                for d, res in results:
                    realised[(rid, d)] = res.boarded
                    stats["arrivals"] += res.arrivals
                    stats["boarded"] += res.boarded
                    stats["over_crush_end_of_day"] += res.over_crush_end_of_day
                    stats["constrained_trips"] += res.constrained_trips
                    for t in res.trips:
                        standees[rid] += t["standing"]
                        trip_rows.append(t)
                    ticket_rows.extend((d, rid) + tk for tk in res.tickets)
                    bus_days[rid] += len({t["bus_id"] for t in res.trips})
            if mi + 1 < len(months):
                per_bus = {r: standees[r] / max(1, bus_days[r]) for r in planner.route_ids}
                planner.adjust_month(f"{months[mi + 1][0]}-{months[mi + 1][1]:02d}", per_bus)

    # ---------------------------------------------------------------- assign trip ids deterministically
    trips = pd.DataFrame(trip_rows)
    trips = trips.sort_values(["cal_date", "route_id", "direction", "scheduled_departure", "bus_id"],
                              kind="mergesort").reset_index(drop=True)
    trips.insert(0, "trip_id", np.arange(1, len(trips) + 1))
    key_to_id = {(r.cal_date, r.route_id, r.key): r.trip_id for r in trips.itertuples()}
    tickets = pd.DataFrame(
        [(key_to_id[(d, rid, key)], cat, slabs[si].fare_slab_id, cnt, round(rev, 2))
         for d, rid, key, cat, si, cnt, rev in ticket_rows],
        columns=["trip_id", "fare_category", "fare_slab_id", "ticket_count", "revenue_inr"])
    tickets = tickets.sort_values(["trip_id", "fare_category", "fare_slab_id"]).reset_index(drop=True)

    # ---------------------------------------------------------------- tables
    out_dir.mkdir(parents=True, exist_ok=True)
    rno = dict(zip(routes.route_id, routes.route_no))
    tables = {
        "service_policy": pd.DataFrame([{
            "service_type": code, "display_name": p["display_name"], "is_ac": int(p["is_ac"]),
            "max_headway_min": p["max_headway_min"], "service_start": p["start"] + ":00",
            "service_end": p["end"] + ":00", "default_reserve_fraction": 0, "provenance": "synthetic",
            "notes": "Synthetic operating policy (datagen/config.yaml)"}
            for code, p in cfg["service_policy"].items()]),
        "time_band": pd.DataFrame([{"band_id": b["id"], "band_code": b["code"], "start_time": b["start"],
                                    "end_time": b["end"]} for b in cfg["time_bands"]]),
        "calendar_date": pd.DataFrame({"cal_date": dates}),
        "stop": ref.stops.assign(is_ttmc=ref.stops.gtfs_stop_id.eq(TTMC_GTFS_ID).astype(int))[
            ["stop_id", "gtfs_stop_id", "stop_code", "stop_name", "latitude", "longitude", "is_ttmc",
             "provenance", "source_url", "accessed_on"]],
        "depot": pd.DataFrame([{"depot_id": 1, "name": cfg["fleet"]["depot_name"],
                                "stop_id": int(ref.stops.loc[ref.stops.gtfs_stop_id == TTMC_GTFS_ID, "stop_id"].iloc[0])}]),
    }
    far = (ref.route_stops[ref.route_stops.direction == "FROM_TTMC"].sort_values("stop_sequence")
           .groupby("route_id").stop_id.last())
    ttmc_id = tables["depot"].stop_id.iloc[0]
    tables["route"] = pd.DataFrame({
        "route_id": routes.route_id, "route_no": routes.route_no, "gtfs_route_id": routes.gtfs_route_id,
        "service_type": routes.service_code, "origin_stop_id": ttmc_id,
        "destination_stop_id": routes.route_id.map(far),
        "distance_km": ((routes.from_ttmc_distance_km + routes.to_ttmc_distance_km) / 2).round(2),
        "round_trip_min": routes.round_trip_running_min, "layover_min": routes.layover_min,
        "layover_provenance": "synthetic", "provenance": routes.provenance, "source_url": routes.source_url,
        "accessed_on": routes.accessed_on})
    tables["route_stop"] = ref.route_stops[["route_id", "direction", "stop_sequence", "stop_id",
                                            "distance_from_origin_km", "scheduled_offset_min"]]
    tables["route_bus_type_compat"] = pd.DataFrame({"route_id": routes.route_id, "bus_type_id": bus_type.bus_type_id})
    tables["timetable"] = ref.timetable.assign(departure_time=ref.timetable.departure_time + ":00")[
        ["route_id", "direction", "day_type", "departure_time", "provenance"]]
    tables["bus"] = fleet
    tables["staff"] = staff.drop(columns="weekly_off")
    tables["maintenance_record"] = maint
    alloc = pd.DataFrame(allocation_rows, columns=["cal_date", "bus_id", "route_id"])
    alloc["source"] = "MANUAL"
    tables["daily_allocation"] = alloc.sort_values(["cal_date", "bus_id"]).reset_index(drop=True)
    trips_out = trips.assign(scheduled_departure=trips.scheduled_departure.map(min_to_hms))
    tables["trip"] = trips_out[["trip_id", "cal_date", "bus_id", "route_id", "direction", "driver_id",
                                "conductor_id", "scheduled_departure", "actual_departure", "actual_arrival",
                                "total_boarded", "max_onboard"]]
    tables["trip_ticket_summary"] = tickets

    truth = model.expected.copy()
    truth["realised_boardings"] = [realised.get((r.route_id, r.cal_date), 0) for r in truth.itertuples()]
    truth = truth[truth.cal_date.isin(dates)]
    tables["_demand_truth"] = truth.assign(expected_demand=truth.expected_demand.round(3))

    manifest = {"seed": cfg["seed"], "period": [str(dates[0]), str(dates[-1])], "days": len(dates),
                "fleet_size": n_buses, "staff": len(staff), "files": {}}
    for name, df in tables.items():
        path = out_dir / f"{name}.csv"
        df.to_csv(path, index=False, lineterminator="\n", na_rep="\\N")
        manifest["files"][path.name] = {"rows": len(df), "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    complaints = _complaints(cfg, trips, rno)
    cpath = out_dir / "complaints.jsonl"
    with open(cpath, "w") as fh:
        for doc in complaints:
            fh.write(json.dumps(doc, default=lambda o: o.isoformat(), sort_keys=True) + "\n")
    manifest["files"][cpath.name] = {"rows": len(complaints), "sha256": hashlib.sha256(cpath.read_bytes()).hexdigest()}

    manifest["simulation"] = {**stats,
                              "trips": len(trips), "trips_with_standees": int((trips.standing > 0).sum()),
                              "planner_history": [{"month": h["month"],
                                                   "moves": [(rno[a], rno[b], bus) for a, b, bus in h["moves"]],
                                                   "buses": {rno[k]: v for k, v in h["buses"].items()}}
                                                  for h in planner.history],
                              "initial_plan": {rno[k]: v for k, v in plan.items()},
                              "min_service": {rno[k]: v for k, v in min_service(cfg, routes).items()},
                              "generation_seconds": round(time.time() - t0, 1)}
    (out_dir / "manifest.json").write_text(json.dumps(manifest, indent=2, default=str) + "\n")
    return manifest
