"""Validate the loaded synthetic dataset and write datagen/output/validation_report.md.

Checks consistency between the generator output, MySQL and MongoDB, and the realism
targets documented in docs/SYNTHETIC_DATA_DESIGN.md. Returns True when every check passes.
"""

from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .common import OUTPUT_DIR, load_config, load_synthetic_defaults
from .demand import route_profiles
from .load import mongo_db, mysql_conn

DAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]


class Report:
    def __init__(self):
        self.lines, self.failed = [], 0

    def check(self, name: str, ok: bool, detail: str = "") -> None:
        self.lines.append(f"| {'PASS' if ok else '**FAIL**'} | {name} | {detail} |")
        self.failed += 0 if ok else 1


def q(cur, sql, params=()):
    cur.execute(sql, params)
    return cur.fetchall()


def run(out_dir: Path = OUTPUT_DIR, database: str | None = None) -> bool:
    cfg = load_config()
    bt, slabs = load_synthetic_defaults()
    manifest = json.loads((out_dir / "manifest.json").read_text())
    sim = manifest["simulation"]
    cn = mysql_conn(database)
    cur = cn.cursor()
    r = Report()

    # ------------------------------------------------------------ row counts
    for name, meta in manifest["files"].items():
        table = name.removesuffix(".csv")
        if name.endswith(".csv") and not table.startswith("_"):
            if table == "calendar_date":
                # forecasting and admin planning add later days to the date dimension (D44);
                # count only the generated period
                days = pd.read_csv(out_dir / name, usecols=["cal_date"])["cal_date"]
                n = q(cur, "SELECT COUNT(*) FROM calendar_date WHERE cal_date BETWEEN %s AND %s",
                      (days.min(), days.max()))[0][0]
                later = q(cur, "SELECT COUNT(*) FROM calendar_date WHERE cal_date > %s", (days.max(),))[0][0]
                r.check(f"row count `{table}`", n == meta["rows"],
                        f"{n:,}" + (f" (+{later} later planning day(s))" if later else ""))
                continue
            n = q(cur, f"SELECT COUNT(*) FROM `{table}`")[0][0]
            r.check(f"row count `{table}`", n == meta["rows"], f"{n:,}")

    # ------------------------------------------------------------ passenger conservation (D2)
    truth = pd.read_csv(out_dir / "_demand_truth.csv", parse_dates=["cal_date"])
    db = pd.DataFrame(q(cur, "SELECT route_id, cal_date, total_boarded FROM daily_route_demand"),
                      columns=["route_id", "cal_date", "total_boarded"])
    db["cal_date"] = pd.to_datetime(db.cal_date)
    m = truth.merge(db, on=["route_id", "cal_date"], how="left")
    r.check("every passenger generated boards exactly once (per route-day)",
            bool((m.realised_boardings == m.total_boarded).all()) and sim["arrivals"] == sim["boarded"],
            f"{sim['boarded']:,} passengers")
    ratio = m.total_boarded.sum() / m.expected_demand.sum()
    r.check("realised demand matches the latent expected demand (Poisson)", abs(ratio - 1) < 0.01, f"ratio {ratio:.4f}")
    r.check("no passengers left waiting / end-of-day over-crush trips", sim["over_crush_end_of_day"] == 0,
            f"{sim['over_crush_end_of_day']} trips")

    # ------------------------------------------------------------ trip-level invariants
    n_over = q(cur, "SELECT COUNT(*) FROM trip WHERE max_onboard > %s", (bt.crush,))[0][0]
    r.check(f"max_onboard never exceeds crush capacity ({bt.crush})", n_over == 0, f"{n_over} trips")
    n_bad = q(cur, "SELECT COUNT(*) FROM trip WHERE max_onboard > total_boarded OR actual_arrival <= actual_departure")[0][0]
    r.check("max_onboard <= total_boarded and arrival after departure", n_bad == 0)
    n_mis = q(cur, "SELECT COUNT(*) FROM v_trip_ticket_mismatch")[0][0]
    r.check("ticket counts reconcile with total_boarded (v_trip_ticket_mismatch empty)", n_mis == 0, f"{n_mis} trips")
    n_rev = q(cur, """SELECT COUNT(*) FROM trip_ticket_summary x JOIN fare_slab f USING (fare_slab_id)
                      WHERE (x.fare_category = 'REGULAR' AND x.revenue_inr <> x.ticket_count * f.fare_inr)
                         OR (x.fare_category <> 'REGULAR' AND x.revenue_inr <> 0)""")[0][0]
    r.check("revenue = tickets x slab fare (REGULAR), 0 for Shakti/pass", n_rev == 0)
    n_shakti = q(cur, """SELECT COUNT(*) FROM trip_ticket_summary x JOIN trip t USING (trip_id)
                         JOIN route rt ON rt.route_id = t.route_id
                         WHERE x.fare_category = 'SHAKTI' AND rt.service_type <> 'ORDINARY'""")[0][0]
    r.check("Shakti tickets only on Ordinary services", n_shakti == 0)

    # ------------------------------------------------------------ allocation and crew
    r.check("no stale allocation conflicts (v_allocation_conflicts empty)",
            q(cur, "SELECT COUNT(*) FROM v_allocation_conflicts")[0][0] == 0)
    n_days = manifest["days"]
    served = q(cur, "SELECT COUNT(*) FROM (SELECT route_id, cal_date FROM daily_allocation GROUP BY route_id, cal_date) x")[0][0]
    r.check("every route has at least one bus every day", served == 20 * n_days, f"{served} route-days")
    short = q(cur, """SELECT COUNT(*) FROM (SELECT da.cal_date, da.route_id, COUNT(*) n FROM daily_allocation da
                      GROUP BY da.cal_date, da.route_id) a JOIN v_route_min_service m USING (route_id)
                      WHERE a.n < m.min_buses""")[0][0]
    r.check("historical allocation meets the minimum-service policy (N3)", short == 0, f"{short} route-days short")
    dbl = q(cur, """SELECT COUNT(*) FROM (SELECT cal_date, driver_id FROM trip GROUP BY cal_date, driver_id
                    HAVING COUNT(DISTINCT bus_id) > 1) x""")[0][0]
    r.check("no driver works on two buses on the same day", dbl == 0)
    trips_off = q(cur, """SELECT COUNT(*) FROM trip t JOIN bus_availability a
                          ON a.cal_date = t.cal_date AND a.bus_id = t.bus_id WHERE a.status <> 'AVAILABLE'""")[0][0]
    r.check("no trips by buses under maintenance or broken down", trips_off == 0)

    # ------------------------------------------------------------ demand patterns (weekday / weekend)
    dem = pd.DataFrame(q(cur, "SELECT route_id, cal_date, total_boarded FROM daily_route_demand"),
                       columns=["route_id", "cal_date", "boarded"])
    dem["dow"] = pd.to_datetime(dem.cal_date).dt.weekday
    profiles = route_profiles(cfg, pd.DataFrame({"route_id": sorted(dem.route_id.unique()),
                                                 "route_no": [x[0] for x in q(cur, "SELECT route_no FROM route ORDER BY route_id")]}))
    dem["profile"] = dem.route_id.map(profiles)
    pattern_rows = []
    for prof, g in dem.groupby("profile"):
        mult = np.array(cfg["demand"]["day_of_week"][prof])
        obs = g.groupby(["route_id", "dow"]).boarded.mean().unstack()
        obs = (obs.div(obs[[0, 1, 2, 3, 4]].mean(axis=1), axis=0)).mean()
        exp = mult / mult[:5].mean()
        we_obs, we_exp = obs[[5, 6]].mean(), exp[5:].mean()
        ok = abs(we_obs / we_exp - 1) < 0.06
        r.check(f"weekend/weekday ratio, {prof}", ok, f"observed {we_obs:.3f} vs configured {we_exp:.3f}")
        pattern_rows.append(f"| {prof} | " + " | ".join(f"{obs[i]:.2f} ({exp[i]:.2f})" for i in range(7)) + " |")

    # ------------------------------------------------------------ crowding realism
    band = pd.DataFrame(q(cur, """SELECT band_code, direction, COUNT(*), AVG(standing_passengers > 0),
                                  AVG(standing_passengers), AVG(total_boarded), AVG(max_onboard)
                                  FROM v_trip_load GROUP BY band_code, direction"""),
                        columns=["band", "direction", "trips", "share", "mean_standing", "boarded", "onboard"])
    for c in ("share", "mean_standing", "boarded", "onboard"):
        band[c] = band[c].astype(float)
    peak = band[band.band.isin(["AM_PEAK", "PM_PEAK"])]
    peak_share = float((peak.share * peak.trips).sum() / peak.trips.sum())
    off = band[~band.band.isin(["AM_PEAK", "PM_PEAK", "EARLY"])]
    off_share = float((off.share * off.trips).sum() / off.trips.sum())
    r.check("peak-band trips with standees in plausible range (10-45 %)", 0.10 <= peak_share <= 0.45, f"{peak_share:.1%}")
    r.check("midday/late trips rarely have standees (< 10 %)", off_share < 0.10, f"{off_share:.1%}")
    route_share = pd.DataFrame(q(cur, "SELECT route_no, AVG(standing_passengers > 0) FROM v_trip_load GROUP BY route_no"),
                               columns=["route", "share"]).astype({"share": float})
    r.check("crowding differs between routes", route_share.share.max() - route_share.share.min() > 0.05,
            f"{route_share.share.min():.1%} - {route_share.share.max():.1%}")

    # ------------------------------------------------------------ optimizer inputs
    prof = pd.DataFrame(q(cur, "SELECT route_id, SUM(demand_share), MIN(critical_load_ratio), MAX(critical_load_ratio) "
                               "FROM route_band_profile GROUP BY route_id"), columns=["route_id", "h", "amin", "amax"])
    r.check("route_band_profile: shares sum to 1 per route", bool(np.allclose(prof.h.astype(float), 1, atol=1e-4)),
            f"{len(prof)} routes")
    r.check("route_band_profile: 0 < alpha <= 1", bool((prof.amin.astype(float) > 0).all() and (prof.amax.astype(float) <= 1).all()))

    # ------------------------------------------------------------ MongoDB complaints
    client, mdb = mongo_db(database)
    try:
        docs = list(mdb.complaints.find({"data_origin": "synthetic"}, {"refs": 1, "category": 1}))
    finally:
        client.close()
    r.check("complaints loaded into MongoDB", len(docs) == manifest["files"]["complaints.jsonl"]["rows"], f"{len(docs):,}")
    refs = pd.DataFrame([d["refs"] for d in docs])
    if len(refs):
        t = pd.DataFrame(q(cur, "SELECT trip_id, route_id, bus_id FROM trip WHERE trip_id IN (%s)" %
                           ",".join(str(int(x)) for x in refs.trip_id.unique())), columns=["trip_id", "route_id", "bus_id"])
        mm = refs.merge(t, on="trip_id", how="left", suffixes=("", "_db"))
        r.check("complaint references resolve to MySQL trips (same route and bus)",
                bool((mm.route_id == mm.route_id_db).all() and (mm.bus_id == mm.bus_id_db).all()))
    cats = pd.Series([d["category"] for d in docs]).value_counts()

    cn.close()

    # ------------------------------------------------------------ report
    band = band.sort_values(["band", "direction"])
    text = [
        "# Synthetic Data Validation Report", "",
        f"Seed `{manifest['seed']}`, period {manifest['period'][0]} to {manifest['period'][1]} "
        f"({manifest['days']} days), fleet {manifest['fleet_size']} buses, {manifest['staff']} staff. "
        "All data is synthetic except the reference network (routes, stops, timetable).", "",
        f"**Result: {len(r.lines) - r.failed} of {len(r.lines)} checks passed.**", "",
        "| Result | Check | Detail |", "|---|---|---|", *r.lines, "",
        "## Row counts", "", "| File | Rows |", "|---|---|",
        *[f"| `{k}` | {v['rows']:,} |" for k, v in manifest["files"].items()], "",
        "## Day-of-week demand (observed relative to weekday mean; configured in brackets)", "",
        "| Profile | " + " | ".join(DAY_NAMES) + " |", "|---" * 8 + "|", *pattern_rows, "",
        "## Crowding by time band and direction (seating capacity 40)", "",
        "| Band | Direction | Trips | Share with standees | Mean standing | Mean boarded | Mean max onboard |",
        "|---|---|---|---|---|---|---|",
        *[f"| {b.band} | {b.direction} | {b.trips:,} | {b.share:.1%} | {b.mean_standing:.1f} | {b.boarded:.1f} | {b.onboard:.1f} |"
          for b in band.itertuples()], "",
        "## Planner (historical allocation)", "",
        f"Trips simulated with capacity binding (crush {bt.crush}): {sim['constrained_trips']:,}; "
        f"trips with standees: {sim['trips_with_standees']:,} of {sim['trips']:,}.", "",
        "| Month | Buses moved (from route → to route) |", "|---|---|",
        *[f"| {h['month']} | {', '.join(f'{a}→{b}' for a, b, _ in h['moves']) or '—'} |" for h in sim["planner_history"]], "",
        "## Complaints by category (MongoDB)", "", "| Category | Count |", "|---|---|",
        *[f"| {k} | {v:,} |" for k, v in cats.items()], "",
    ]
    (out_dir / "validation_report.md").write_text("\n".join(text))
    print("\n".join(text[:8 + len(r.lines)]))
    return r.failed == 0
