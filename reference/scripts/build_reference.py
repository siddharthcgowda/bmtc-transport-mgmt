"""Build the real-world reference dataset for routes terminating at Banashankari TTMC.

Source: bmtc-gtfs (unofficial GTFS of BMTC services, derived from the official
Namma BMTC app), pinned to a specific commit and verified by SHA-256, licensed
under the Open Database License (ODbL) 1.0. See reference/SOURCES.md.

Usage (from repository root):
    python reference/scripts/build_reference.py            # downloads the pinned feed
    python reference/scripts/build_reference.py --zip PATH # use an already-downloaded copy

Outputs (reference/data/):
    route_selection.csv  every GTFS route touching the TTMC, with eligibility decision
    routes.csv           selected routes (identity, distance, running time, trip counts)
    stops.csv            stops served by the selected routes' canonical stop patterns
    route_stops.csv      ordered canonical stop pattern per route and direction
    timetable.csv        scheduled departures per route, direction and day type
    fares_ttmc.csv       published fare between the TTMC and each stop, per route and direction

The script is deterministic: the same feed produces byte-identical CSVs.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import sys
import urllib.request
import zipfile
from pathlib import Path

import pandas as pd

# ----------------------------------------------------------------------------
# Pinned source
# ----------------------------------------------------------------------------
GTFS_REPO = "https://github.com/Vonter/bmtc-gtfs"
GTFS_COMMIT = "a4702664d65bfbb37290a5f75effaa24ead1d9dd"
GTFS_URL = f"https://raw.githubusercontent.com/Vonter/bmtc-gtfs/{GTFS_COMMIT}/gtfs/bmtc.zip"
GTFS_SHA256 = "812c7d472ff116024ca1e0a7ff6e28662f762ca09265da8d5c7e9f6241cf8a45"
SOURCE_URL = f"{GTFS_REPO}/tree/{GTFS_COMMIT}"
ACCESSED_ON = "2026-11-29"

# ----------------------------------------------------------------------------
# Selection rule (documented in reference/SOURCES.md)
# ----------------------------------------------------------------------------
TTMC_PARENT = "station:banashankari"
TTMC_NAME = "Banashankari Bus Station"
N_ROUTES = 20                 # approved scope: 15-25 routes
MIN_TERMINAL_SHARE = 0.90     # >= 90 % of a route's trips must start or end at the TTMC
REPRESENTATIVE_DAYS = {"WEEKDAY": "wednesday", "SATURDAY": "saturday", "SUNDAY": "sunday"}

OUT_DIR = Path(__file__).resolve().parents[1] / "data"


def load_feed(zip_path: Path | None) -> zipfile.ZipFile:
    if zip_path is None:
        print(f"Downloading {GTFS_URL} ...", file=sys.stderr)
        with urllib.request.urlopen(GTFS_URL, timeout=600) as resp:  # noqa: S310 (pinned URL)
            data = resp.read()
    else:
        data = zip_path.read_bytes()
    digest = hashlib.sha256(data).hexdigest()
    if digest != GTFS_SHA256:
        raise SystemExit(f"SHA-256 mismatch: expected {GTFS_SHA256}, got {digest}")
    return zipfile.ZipFile(io.BytesIO(data))


def read(z: zipfile.ZipFile, name: str, **kw) -> pd.DataFrame:
    with z.open(name) as fh:
        return pd.read_csv(fh, dtype=str, keep_default_na=False, **kw)


def to_minutes(hhmmss: pd.Series) -> pd.Series:
    parts = hhmmss.str.split(":", expand=True).astype(int)
    return parts[0] * 60 + parts[1] + parts[2] / 60.0


def service_type(desc: str) -> str:
    tokens = [t.strip() for t in desc.split(";") if t.strip() and t.strip() != "Mobile ticketing"]
    return tokens[0] if tokens else "Unknown"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--zip", type=Path, help="path to a local copy of the pinned bmtc.zip")
    args = ap.parse_args()

    z = load_feed(args.zip)
    stops = read(z, "stops.txt")
    routes = read(z, "routes.txt")
    trips = read(z, "trips.txt")
    calendar = read(z, "calendar.txt")
    st = read(z, "stop_times.txt",
              usecols=["trip_id", "arrival_time", "stop_id", "stop_sequence", "shape_dist_traveled"])
    st["stop_sequence"] = st["stop_sequence"].astype(int)
    st["dist_m"] = pd.to_numeric(st["shape_dist_traveled"], errors="coerce")
    st = st.sort_values(["trip_id", "stop_sequence"], kind="mergesort")

    # --- TTMC stop set: all stops named "Banashankari Bus Station" + its platforms
    ttmc_mask = stops.stop_name.str.startswith(TTMC_NAME) | (stops.parent_station == TTMC_PARENT)
    ttmc_ids = set(stops.loc[ttmc_mask, "stop_id"])

    # --- Per-trip first / last stop and whether TTMC appears mid-trip
    g = st.groupby("trip_id", sort=True)
    first = g.first()
    last = g.last()
    st["is_ttmc"] = st.stop_id.isin(ttmc_ids)
    st["pos"] = g.cumcount()
    st["n"] = g.stop_id.transform("size")
    mid_ttmc = st[st.is_ttmc & (st.pos > 0) & (st.pos < st.n - 1)].trip_id.unique()

    t = trips.set_index("trip_id").copy()
    t["first_stop"] = first.stop_id
    t["last_stop"] = last.stop_id
    t["dep_min"] = to_minutes(first.arrival_time)
    t["arr_min"] = to_minutes(last.arrival_time)
    t["length_km"] = (last.dist_m - first.dist_m) / 1000.0
    t["starts_ttmc"] = t.first_stop.isin(ttmc_ids)
    t["ends_ttmc"] = t.last_stop.isin(ttmc_ids)
    t["passes_ttmc"] = t.index.isin(mid_ttmc)
    t = t.reset_index().merge(routes, on="route_id", how="left")

    # --- Candidate routes: any route with at least one trip touching the TTMC
    touch = t[t.starts_ttmc | t.ends_ttmc | t.passes_ttmc]
    cand_ids = sorted(touch.route_id.unique())
    rows = []
    for rid in cand_ids:
        rt = t[t.route_id == rid]
        r = routes[routes.route_id == rid].iloc[0]
        n_trips = len(rt)
        n_term = int((rt.starts_ttmc ^ rt.ends_ttmc).sum())
        n_circ = int((rt.starts_ttmc & rt.ends_ttmc).sum())
        n_pass = int(rt.passes_ttmc.sum())
        share = n_term / n_trips if n_trips else 0.0
        reasons = []
        if " " in r.route_short_name:
            reasons.append("variant designation (space in route number)")
        if n_circ > 0:
            reasons.append("circular trips (start and end at TTMC)")
        if n_pass > 0:
            reasons.append("passes through TTMC")
        if share < MIN_TERMINAL_SHARE:
            reasons.append(f"terminal share {share:.2f} < {MIN_TERMINAL_SHARE}")
        if (routes.route_short_name == r.route_short_name).sum() > 1:
            reasons.append("ambiguous: route number maps to multiple GTFS routes")
        rows.append({
            "gtfs_route_id": rid, "route_no": r.route_short_name,
            "route_long_name": r.route_long_name, "service_type": service_type(r.route_desc),
            "gtfs_trips": n_trips, "ttmc_terminal_trips": n_term, "circular_trips": n_circ,
            "pass_through_trips": n_pass, "terminal_share": round(share, 3),
            "eligible": not reasons, "exclusion_reason": "; ".join(reasons),
        })
    sel = pd.DataFrame(rows).sort_values(["eligible", "ttmc_terminal_trips", "route_no"],
                                         ascending=[False, False, True], kind="mergesort")
    sel["selected"] = False
    sel.loc[sel[sel.eligible].head(N_ROUTES).index, "selected"] = True
    sel["selection_rank"] = pd.NA
    sel.loc[sel.selected, "selection_rank"] = range(1, int(sel.selected.sum()) + 1)
    sel = sel.reset_index(drop=True)

    chosen = sel[sel.selected]
    cal = calendar.set_index("service_id")

    route_rows, rs_rows, tt_rows, used_stops = [], [], [], set()
    for _, c in chosen.iterrows():
        rt = t[(t.route_id == c.gtfs_route_id) & (t.starts_ttmc ^ t.ends_ttmc)].copy()
        rt["direction"] = rt.starts_ttmc.map({True: "FROM_TTMC", False: "TO_TTMC"})
        far_terminal = None
        rec = {"route_no": c.route_no, "gtfs_route_id": c.gtfs_route_id,
               "service_type": c.service_type, "selection_rank": int(c.selection_rank)}
        for d in ("FROM_TTMC", "TO_TTMC"):
            dt = rt[rt.direction == d]
            # canonical pattern = most frequent ordered stop sequence
            seqs = st[st.trip_id.isin(dt.trip_id)].groupby("trip_id").stop_id.agg(tuple)
            counts = seqs.value_counts()
            top = counts.max()
            pattern = sorted(p for p, n in counts.items() if n == top)[0]  # deterministic tie-break
            pat_trips = seqs[seqs == pattern].index
            ps = st[st.trip_id.isin(pat_trips)].copy()
            ps["t_off"] = to_minutes(ps.arrival_time) - ps.groupby("trip_id").arrival_time.transform(
                lambda s: to_minutes(s).iloc[0])
            ps["d_off"] = ps.dist_m - ps.groupby("trip_id").dist_m.transform("first")
            prof = ps.groupby("pos").agg(stop_id=("stop_id", "first"),
                                         dist_km=("d_off", lambda x: round(x.median() / 1000, 3)),
                                         offset_min=("t_off", lambda x: round(x.median(), 1)))
            for pos, p in prof.iterrows():
                sid = p.stop_id
                is_t = sid in ttmc_ids
                rs_rows.append({"route_no": c.route_no, "direction": d, "stop_sequence": int(pos) + 1,
                                "gtfs_stop_id": TTMC_PARENT if is_t else sid,
                                "distance_from_origin_km": p.dist_km,
                                "scheduled_offset_min": p.offset_min})
                used_stops.add(TTMC_PARENT if is_t else sid)
            end_stop = pattern[-1] if d == "FROM_TTMC" else pattern[0]
            far_terminal = stops.set_index("stop_id").stop_name.get(end_stop, "")
            run = (dt.arr_min - dt.dep_min)
            rec[f"{d.lower()}_pattern_trips"] = int(top)
            rec[f"{d.lower()}_pattern_share"] = round(top / len(dt), 3)
            rec[f"{d.lower()}_distance_km"] = round(float(dt.length_km.median()), 2)
            rec[f"{d.lower()}_running_time_min"] = round(float(run.median()), 1)
            for day_type, col in REPRESENTATIVE_DAYS.items():
                active = dt[dt.service_id.map(lambda s: cal.at[s, col] == "1")]
                rec[f"{d.lower()}_trips_{day_type.lower()}"] = len(active)
                for dep in sorted(active.dep_min):
                    h, m = divmod(int(round(dep)), 60)
                    tt_rows.append({"route_no": c.route_no, "direction": d, "day_type": day_type,
                                    "departure_time": f"{h:02d}:{m:02d}"})
        rec["ttmc_terminal"] = TTMC_NAME
        rec["far_terminal"] = far_terminal
        rec["round_trip_running_min"] = round(rec["from_ttmc_running_time_min"]
                                              + rec["to_ttmc_running_time_min"], 1)
        rec["provenance"] = "verified"
        rec["source_url"] = SOURCE_URL
        rec["accessed_on"] = ACCESSED_ON
        rec["notes"] = ("Distances, running times and trip counts are medians/counts computed "
                        "from the scheduled GTFS timetable. Layover time is not published and "
                        "is NOT included.")
        route_rows.append(rec)

    # --- Stops
    s = stops.set_index("stop_id")
    stop_rows = []
    for sid in sorted(used_stops):
        if sid == TTMC_PARENT:
            r = s.loc[TTMC_PARENT]
            stop_rows.append({"gtfs_stop_id": sid, "stop_code": "", "stop_name": TTMC_NAME,
                              "latitude": round(float(r.stop_lat), 6), "longitude": round(float(r.stop_lon), 6),
                              "is_ttmc": True, "provenance": "verified", "source_url": SOURCE_URL,
                              "accessed_on": ACCESSED_ON,
                              "notes": "All GTFS stop IDs/platforms named 'Banashankari Bus Station' "
                                       "merged into the parent station."})
        else:
            r = s.loc[sid]
            stop_rows.append({"gtfs_stop_id": sid, "stop_code": r.stop_code, "stop_name": r.stop_name.strip(),
                              "latitude": round(float(r.stop_lat), 6), "longitude": round(float(r.stop_lon), 6),
                              "is_ttmc": False, "provenance": "verified", "source_url": SOURCE_URL,
                              "accessed_on": ACCESSED_ON, "notes": ""})

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    common = {"index": False, "lineterminator": "\n"}
    sel.to_csv(OUT_DIR / "route_selection.csv", **common)
    pd.DataFrame(route_rows).sort_values("selection_rank").to_csv(OUT_DIR / "routes.csv", **common)
    pd.DataFrame(stop_rows).to_csv(OUT_DIR / "stops.csv", **common)
    rs = pd.DataFrame(rs_rows)
    rs["provenance"] = "verified"
    rs["source_url"] = SOURCE_URL
    rs["accessed_on"] = ACCESSED_ON
    rs.to_csv(OUT_DIR / "route_stops.csv", **common)
    tt = pd.DataFrame(tt_rows).sort_values(["route_no", "direction", "day_type", "departure_time"],
                                           kind="mergesort")
    tt["provenance"] = "verified"
    tt["source_url"] = SOURCE_URL
    tt["accessed_on"] = ACCESSED_ON
    tt.to_csv(OUT_DIR / "timetable.csv", **common)

    # --- Published fares between the TTMC and every stop of the canonical patterns
    fare_price = read(z, "fare_attributes.txt").set_index("fare_id").price.astype(float)
    sel_ids = set(chosen.gtfs_route_id)
    parts = []
    with z.open("fare_rules.txt") as fh:
        for ch in pd.read_csv(fh, dtype=str, keep_default_na=False, chunksize=2_000_000):
            parts.append(ch[ch.route_id.isin(sel_ids)
                            & (ch.origin_id.isin(ttmc_ids) | ch.destination_id.isin(ttmc_ids))])
    fr = pd.concat(parts)
    fr["fare_inr"] = fr.fare_id.map(fare_price)
    rid_to_no = dict(zip(chosen.gtfs_route_id, chosen.route_no))
    fr["route_no"] = fr.route_id.map(rid_to_no)
    out = fr[fr.origin_id.isin(ttmc_ids) & ~fr.destination_id.isin(ttmc_ids)].assign(
        direction="FROM_TTMC", gtfs_stop_id=lambda d: d.destination_id)
    inb = fr[fr.destination_id.isin(ttmc_ids) & ~fr.origin_id.isin(ttmc_ids)].assign(
        direction="TO_TTMC", gtfs_stop_id=lambda d: d.origin_id)
    fares = pd.concat([out, inb])
    # several TTMC platform IDs can carry the same fare; keep one value, flag conflicts
    fares = fares.groupby(["route_no", "direction", "gtfs_stop_id"]).fare_inr.agg(["min", "max"]).reset_index()
    fares = fares.merge(rs[["route_no", "direction", "gtfs_stop_id", "stop_sequence"]],
                        on=["route_no", "direction", "gtfs_stop_id"], how="inner")
    fares = fares.rename(columns={"min": "fare_inr"})
    fares["conflicting_values"] = fares["max"] != fares["fare_inr"]
    fares = fares.drop(columns="max").sort_values(["route_no", "direction", "stop_sequence"], kind="mergesort")
    fares["fare_scope"] = fares.direction.map({"FROM_TTMC": "TTMC to stop", "TO_TTMC": "stop to TTMC"})
    fares["provenance"] = "verified"
    fares["source_url"] = SOURCE_URL
    fares["accessed_on"] = ACCESSED_ON
    fares.to_csv(OUT_DIR / "fares_ttmc.csv", **common)

    print(f"candidates={len(sel)} eligible={int(sel.eligible.sum())} selected={int(sel.selected.sum())}")
    print(f"stops={len(stop_rows)} route_stops={len(rs)} timetable={len(tt)} fares={len(fares)}")


if __name__ == "__main__":
    main()
