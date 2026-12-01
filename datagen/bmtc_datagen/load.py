"""Load datagen/output/ into MySQL (bulk LOAD DATA) and MongoDB (complaints).

Triggers stay active during the load, so the database itself re-checks the generated
data: every allocation must be for an available, compatible bus, every trip must match
its allocation and crew roles, and maintenance records populate bus_availability.

Idempotent: operational tables are emptied first. The synthetic defaults (bus_type,
fare_slab from 05_synthetic_defaults.sql) and app_user are kept.
"""

from __future__ import annotations

import json
import os
from datetime import datetime
from pathlib import Path

import mysql.connector
import pymongo

from .common import OUTPUT_DIR, REPO, load_synthetic_defaults

LOAD_ORDER = [
    ("service_policy", None), ("time_band", None), ("calendar_date", None), ("stop", None),
    ("depot", None), ("route", None), ("route_stop", None), ("route_bus_type_compat", None),
    ("timetable", None), ("bus", None), ("staff", None), ("maintenance_record", None),
    ("daily_allocation", None), ("trip", None), ("trip_ticket_summary", None),
]
KEEP = {"bus_type", "fare_slab", "app_user"}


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
        database=database or e.get("MYSQL_DATABASE", "bmtc_ttmc"),
        allow_local_infile=True, allow_local_infile_in_path=str(OUTPUT_DIR))


def mongo_db(database: str | None = None):
    e = env()
    client = pymongo.MongoClient(host=e.get("MONGO_HOST", "127.0.0.1"), port=int(e.get("MONGO_PORT", 27017)),
                                 username=e["MONGO_INITDB_ROOT_USERNAME"], password=e["MONGO_INITDB_ROOT_PASSWORD"],
                                 authSource="admin", tz_aware=False)
    return client, client[database or e.get("MONGO_DATABASE", "bmtc_ttmc")]


def _check_defaults(cur) -> None:
    """The database must hold exactly the defaults the generator used."""
    bt, slabs = load_synthetic_defaults()
    cur.execute("SELECT bus_type_id, seating_capacity, rated_capacity, crush_capacity FROM bus_type")
    rows = cur.fetchall()
    if rows != [(bt.bus_type_id, bt.seating, bt.rated, bt.crush)]:
        raise RuntimeError(f"bus_type in database {rows} differs from 05_synthetic_defaults.sql")
    cur.execute("SELECT fare_slab_id, min_intervals, max_intervals, fare_inr FROM fare_slab ORDER BY min_intervals")
    db = [(a, b, c, float(d)) for a, b, c, d in cur.fetchall()]
    if db != [(s.fare_slab_id, s.min_intervals, s.max_intervals, s.fare_inr) for s in slabs]:
        raise RuntimeError("fare_slab in database differs from 05_synthetic_defaults.sql")


def load_mysql(out_dir: Path = OUTPUT_DIR, database: str | None = None) -> dict[str, int]:
    manifest = json.loads((out_dir / "manifest.json").read_text())
    cn = mysql_conn(database)
    cur = cn.cursor()
    _check_defaults(cur)
    cur.execute("SELECT table_name FROM information_schema.tables "
                "WHERE table_schema = DATABASE() AND table_type = 'BASE TABLE'")
    tables = [r[0] for r in cur.fetchall() if r[0] not in KEEP]
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for t in tables:
        cur.execute(f"TRUNCATE TABLE `{t}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    cur.execute("SET @app_user_id = NULL")
    counts = {}
    for table, _ in LOAD_ORDER:
        path = out_dir / f"{table}.csv"
        header = path.open().readline().strip().split(",")
        cols = ", ".join(f"`{c}`" for c in header)
        cur.execute(
            f"LOAD DATA LOCAL INFILE '{path.as_posix()}' INTO TABLE `{table}` CHARACTER SET utf8mb4 "
            f"FIELDS TERMINATED BY ',' OPTIONALLY ENCLOSED BY '\"' LINES TERMINATED BY '\\n' "
            f"IGNORE 1 LINES ({cols})")
        cur.execute("SHOW WARNINGS")
        warnings = [w for w in cur.fetchall() if w[0] != "Note"]
        if warnings:
            raise RuntimeError(f"{table}: {warnings[:5]}")
        cur.execute(f"SELECT COUNT(*) FROM `{table}`")
        counts[table] = cur.fetchone()[0]
        expected = manifest["files"][f"{table}.csv"]["rows"]
        if counts[table] != expected:
            raise RuntimeError(f"{table}: loaded {counts[table]} rows, expected {expected}")
        cn.commit()
    start, end = manifest["period"]
    cur.callproc("sp_refresh_daily_demand", (start, end))
    cur.callproc("sp_refresh_route_profiles", (start, end))
    cn.commit()
    for t in ("bus_availability", "allocation_history", "daily_route_demand", "route_band_profile"):
        cur.execute(f"SELECT COUNT(*) FROM `{t}`")
        counts[t] = cur.fetchone()[0]
    cn.close()
    return counts


DATE_FIELDS = ("created_at", "updated_at", "incident_at")


def _to_dates(doc: dict) -> dict:
    for f in DATE_FIELDS:
        if f in doc:
            doc[f] = datetime.fromisoformat(doc[f])
    for h in doc.get("status_history", []):
        h["at"] = datetime.fromisoformat(h["at"])
    return doc


def load_mongo(out_dir: Path = OUTPUT_DIR, database: str | None = None) -> int:
    client, db = mongo_db(database)
    try:
        db.complaints.delete_many({"data_origin": "synthetic"})
        docs = [_to_dates(json.loads(line)) for line in (out_dir / "complaints.jsonl").open()]
        if docs:
            db.complaints.insert_many(docs, ordered=True)
        return db.complaints.count_documents({"data_origin": "synthetic"})
    finally:
        client.close()


def load_all() -> None:
    counts = load_mysql()
    counts["complaints (MongoDB)"] = load_mongo()
    for k, v in counts.items():
        print(f"{k:28s} {v:>10,}")
