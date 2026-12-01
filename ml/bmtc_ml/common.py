"""Configuration, database connections and data access for the ML pipeline."""

from __future__ import annotations

import os
from datetime import date
from pathlib import Path

import mysql.connector
import pandas as pd
import pymongo
import yaml

REPO = Path(__file__).resolve().parents[2]
CONFIG_PATH = REPO / "ml" / "config.yaml"


def load_config(path: Path = CONFIG_PATH) -> dict:
    with open(path) as fh:
        cfg = yaml.safe_load(fh)
    for split in cfg["splits"].values():
        split["start"] = date.fromisoformat(str(split["start"]))
        split["end"] = date.fromisoformat(str(split["end"]))
    return cfg


def env() -> dict[str, str]:
    e = dict(os.environ)
    p = REPO / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                e.setdefault(k.strip(), v.strip())
    return e


def mysql_conn(database: str | None = None):
    e = env()
    return mysql.connector.connect(
        host=e.get("MYSQL_HOST", "127.0.0.1"), port=int(e.get("MYSQL_PORT", 3306)),
        user=e.get("MYSQL_USER", "bmtc_app"), password=e["MYSQL_PASSWORD"],
        database=database or e.get("MYSQL_DATABASE", "bmtc_ttmc"))


def mongo_db(database: str | None = None):
    e = env()
    client = pymongo.MongoClient(host=e.get("MONGO_HOST", "127.0.0.1"), port=int(e.get("MONGO_PORT", 27017)),
                                 username=e["MONGO_INITDB_ROOT_USERNAME"], password=e["MONGO_INITDB_ROOT_PASSWORD"],
                                 authSource="admin")
    return client, client[database or e.get("MONGO_DATABASE", "bmtc_ttmc")]


def read_history(cn) -> pd.DataFrame:
    """Observed daily demand and crowding per route (the ML target and its history).

    Joins the summary table to the calendar and route dimensions through the
    v_route_daily_summary view.
    """
    cur = cn.cursor()
    cur.execute("""SELECT route_id, cal_date, total_boarded, standee_trips, overcrowded_trips, trips_operated
                   FROM v_route_daily_summary ORDER BY route_id, cal_date""")
    df = pd.DataFrame(cur.fetchall(), columns=["route_id", "cal_date", "total_boarded", "standee_trips",
                                               "overcrowded_trips", "trips_operated"])
    cur.close()
    df["cal_date"] = pd.to_datetime(df.cal_date)
    for c in ("total_boarded", "standee_trips", "overcrowded_trips", "trips_operated"):
        df[c] = df[c].astype(float)
    return df


def read_routes(cn) -> pd.DataFrame:
    """Static route attributes known in advance (reference network + policy)."""
    cur = cn.cursor()
    cur.execute("""SELECT r.route_id, r.route_no, r.service_type, r.distance_km, r.round_trip_min,
                          (SELECT COUNT(*) FROM route_stop rs
                            WHERE rs.route_id = r.route_id AND rs.direction = 'FROM_TTMC') AS n_stops
                   FROM route r ORDER BY r.route_id""")
    df = pd.DataFrame(cur.fetchall(), columns=["route_id", "route_no", "service_type", "distance_km",
                                               "round_trip_min", "n_stops"])
    cur.close()
    for c in ("distance_km", "round_trip_min", "n_stops"):
        df[c] = df[c].astype(float)
    return df
