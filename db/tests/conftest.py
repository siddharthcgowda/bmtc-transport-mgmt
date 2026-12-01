"""Shared fixtures for database tests.

The tests run against the Docker Compose services (``docker compose up -d``).
They never touch the application database: a separate ``bmtc_test`` database is
created in MySQL and MongoDB, the init scripts from ``db/*/init`` are applied to
it, and every test starts from the same small baseline dataset.
"""

from __future__ import annotations

import os
import subprocess
from datetime import date
from pathlib import Path

import mysql.connector
import pymongo
import pytest

ROOT = Path(__file__).resolve().parents[2]
MYSQL_INIT = sorted((ROOT / "db" / "mysql" / "init").glob("*.sql"))
MONGO_INIT = ROOT / "db" / "mongo" / "init" / "01_collections.js"
TEST_DB = "bmtc_test"
MYSQL_CONTAINER = os.environ.get("BMTC_MYSQL_CONTAINER", "bmtc-mysql")
MONGO_CONTAINER = os.environ.get("BMTC_MONGO_CONTAINER", "bmtc-mongo")

# A syntactically valid bcrypt hash (of a throw-away test value)
BCRYPT = "$2b$12$abcdefghijklmnopqrstuuJxD0rH2b6uYhJQ9kS3xC1pY8n5bFq6e"


def _env() -> dict[str, str]:
    env = dict(os.environ)
    path = ROOT / ".env"
    if path.exists():
        for line in path.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                env.setdefault(k.strip(), v.strip())
    return env


ENV = _env()


def _mysql_root(sql: str | None = None, stdin: bytes | None = None, database: str = "") -> None:
    cmd = ["docker", "exec", "-i", "-e", f"MYSQL_PWD={ENV['MYSQL_ROOT_PASSWORD']}", MYSQL_CONTAINER,
           "mysql", "-uroot", "--default-character-set=utf8mb4"]
    if database:
        cmd.append(database)
    if sql is not None:
        cmd += ["-e", sql]
    subprocess.run(cmd, input=stdin, check=True, capture_output=True)


@pytest.fixture(scope="session")
def mysql_schema():
    user = ENV.get("MYSQL_USER", "bmtc_app")
    _mysql_root(f"DROP DATABASE IF EXISTS {TEST_DB}; CREATE DATABASE {TEST_DB}; "
                f"GRANT ALL PRIVILEGES ON {TEST_DB}.* TO '{user}'@'%';")
    for f in MYSQL_INIT:
        _mysql_root(stdin=f.read_bytes(), database=TEST_DB)
    # Snapshot the configured synthetic defaults (05_synthetic_defaults.sql) before any
    # test truncates them; the per-test baseline re-inserts exactly these rows.
    c = connect()
    cur = c.cursor(dictionary=True)
    for table in ("bus_type", "fare_slab"):
        cur.execute(f"SELECT * FROM {table} ORDER BY 1")
        DEFAULTS[table] = cur.fetchall()
    c.close()
    yield TEST_DB
    _mysql_root(f"DROP DATABASE IF EXISTS {TEST_DB};")


def connect(autocommit: bool = True):
    return mysql.connector.connect(
        host=ENV.get("MYSQL_HOST", "127.0.0.1"), port=int(ENV.get("MYSQL_PORT", 3306)),
        user=ENV.get("MYSQL_USER", "bmtc_app"), password=ENV["MYSQL_PASSWORD"],
        database=TEST_DB, autocommit=autocommit)


DEFAULTS: dict[str, list[dict]] = {}

BASE_TABLES_SQL = ("SELECT table_name FROM information_schema.tables "
                   "WHERE table_schema = %s AND table_type = 'BASE TABLE'")


@pytest.fixture()
def cn(mysql_schema):
    """Connection to a freshly reset database containing the baseline dataset."""
    c = connect()
    cur = c.cursor()
    cur.execute(BASE_TABLES_SQL, (TEST_DB,))
    tables = [r[0] for r in cur.fetchall()]
    cur.execute("SET FOREIGN_KEY_CHECKS = 0")
    for t in tables:
        cur.execute(f"TRUNCATE TABLE `{t}`")
    cur.execute("SET FOREIGN_KEY_CHECKS = 1")
    seed(cur)
    yield c
    c.close()


@pytest.fixture()
def cur(cn):
    c = cn.cursor(dictionary=True)
    yield c
    c.close()


D1 = date(2026, 6, 1)  # Monday
D2 = date(2026, 6, 2)
D6 = date(2026, 6, 6)  # Saturday


def seed(cur) -> None:
    """Small, hand-checkable baseline. IDs are fixed so tests can refer to them."""
    cur.executemany(
        "INSERT INTO service_policy (service_type, display_name, is_ac, max_headway_min, "
        "service_start, service_end, default_reserve_fraction) VALUES (%s,%s,%s,%s,%s,%s,%s)",
        [("ORDINARY", "Ordinary", False, 30, "05:00", "23:00", 0),
         ("VAJRA", "Vajra", True, 60, "06:00", "22:00", 0)])
    cur.executemany("INSERT INTO time_band VALUES (%s,%s,%s,%s)",
                    [(1, "EARLY", "05:00", "08:00"), (2, "AM_PEAK", "08:00", "11:00"),
                     (3, "MIDDAY", "11:00", "17:00"), (4, "PM_PEAK", "17:00", "20:00"),
                     (5, "LATE", "20:00", "23:59:59")])
    cur.executemany("INSERT INTO calendar_date (cal_date) VALUES (%s)",
                    [(date(2026, 6, d),) for d in range(1, 8)])
    cur.executemany(
        "INSERT INTO stop (stop_id, gtfs_stop_id, stop_name, latitude, longitude, is_ttmc, provenance, source_url) "
        "VALUES (%s,%s,%s,%s,%s,%s,%s,%s)",
        [(1, "T", "Banashankari Bus Station", 12.9176, 77.5729, True, "verified", "https://example.org/gtfs"),
         (2, "A", "Stop A", 12.93, 77.58, False, "verified", "https://example.org/gtfs"),
         (3, "B", "Stop B", 12.95, 77.59, False, "verified", "https://example.org/gtfs"),
         (4, "C", "Stop C", 12.90, 77.55, False, "verified", "https://example.org/gtfs"),
         (5, "D", "Stop D", 12.89, 77.54, False, "verified", "https://example.org/gtfs"),
         (6, "E", "Stop E", 12.88, 77.53, False, "verified", "https://example.org/gtfs"),
         (7, "F", "Stop F", 12.87, 77.52, False, "verified", "https://example.org/gtfs")])
    cur.execute("INSERT INTO depot (depot_id, name, stop_id) VALUES (1, 'Notional TTMC depot', 1)")
    cur.executemany(
        "INSERT INTO route (route_id, route_no, service_type, origin_stop_id, destination_stop_id, distance_km, "
        "round_trip_min, layover_min, provenance, source_url) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)",
        [(1, "R-1", "ORDINARY", 1, 3, 10, 100, 20, "verified", "https://example.org/gtfs"),   # cycle 120 -> m=4
         (2, "R-2", "ORDINARY", 1, 4, 5, 50, 10, "verified", "https://example.org/gtfs"),     # cycle 60  -> m=2
         (3, "V-3", "VAJRA", 1, 3, 10, 100, 20, "verified", "https://example.org/gtfs"),      # cycle 120 -> m=2
         (4, "R-7", "ORDINARY", 1, 7, 12, 70, 20, "verified", "https://example.org/gtfs")])   # 7-stop fare route
    rs = [(1, "FROM_TTMC", 1, 1, 0, 0), (1, "FROM_TTMC", 2, 2, 4, 12), (1, "FROM_TTMC", 3, 3, 10, 30),
          (1, "TO_TTMC", 1, 3, 0, 0), (1, "TO_TTMC", 2, 2, 6, 18), (1, "TO_TTMC", 3, 1, 10, 30),
          (2, "FROM_TTMC", 1, 1, 0, 0), (2, "FROM_TTMC", 2, 4, 5, 20),
          (2, "TO_TTMC", 1, 4, 0, 0), (2, "TO_TTMC", 2, 1, 5, 20),
          (3, "FROM_TTMC", 1, 1, 0, 0), (3, "FROM_TTMC", 2, 3, 10, 25),
          (3, "TO_TTMC", 1, 3, 0, 0), (3, "TO_TTMC", 2, 1, 10, 25)]
    # R-7: Stop 1 (TTMC) -> 2 (A) -> 3 (B) -> 4 (C) -> 5 (D) -> 6 (E) -> 7 (F); TO_TTMC is the reverse
    rs += [(4, "FROM_TTMC", seq, seq, (seq - 1) * 2, (seq - 1) * 4) for seq in range(1, 8)]
    rs += [(4, "TO_TTMC", seq, 8 - seq, (seq - 1) * 2, (seq - 1) * 4) for seq in range(1, 8)]
    cur.executemany("INSERT INTO route_stop (route_id, direction, stop_sequence, stop_id, "
                    "distance_from_origin_km, scheduled_offset_min) VALUES (%s,%s,%s,%s,%s,%s)", rs)
    # The project fleet uses ONE bus type (D12), inserted from the configured defaults.
    # The tests add a second, test-only type purely to exercise the compatibility
    # mechanism, which stays in the schema.
    for table in ("bus_type", "fare_slab"):
        for row in DEFAULTS[table]:
            cols = ", ".join(row)
            cur.execute(f"INSERT INTO {table} ({cols}) VALUES ({', '.join(['%s'] * len(row))})",
                        tuple(row.values()))
    cur.execute("INSERT INTO bus_type (bus_type_id, model_name, fuel, is_ac, seating_capacity, "
                "rated_capacity, crush_capacity, provenance) "
                "VALUES (2, 'TEST-ONLY second type', 'DIESEL', TRUE, 35, 50, 70, 'synthetic')")
    cur.executemany("INSERT INTO route_bus_type_compat VALUES (%s,%s)", [(1, 1), (2, 1), (3, 2), (4, 1)])
    cur.executemany(
        "INSERT INTO bus (bus_id, registration_no, bus_type_id, depot_id, commissioned_on, lifecycle) "
        "VALUES (%s,%s,%s,1,%s,%s)",
        [(1, "SYN-BUS-0001", 1, "2020-01-01", "ACTIVE"), (2, "SYN-BUS-0002", 1, "2020-01-01", "ACTIVE"),
         (3, "SYN-BUS-0003", 1, "2020-01-01", "ACTIVE"), (4, "SYN-BUS-0004", 1, "2026-06-05", "ACTIVE"),
         (5, "SYN-BUS-0005", 2, "2020-01-01", "ACTIVE"), (6, "SYN-BUS-0006", 1, "2015-01-01", "RETIRED")])
    cur.executemany(
        "INSERT INTO staff (staff_id, employee_code, full_name, role, depot_id, licence_no, "
        "licence_valid_until, hired_on) VALUES (%s,%s,%s,%s,1,%s,%s,'2020-01-01')",
        [(1, "SYN-D-001", "Synthetic Driver One", "DRIVER", "SYN-LIC-1", "2030-01-01"),
         (2, "SYN-C-001", "Synthetic Conductor One", "CONDUCTOR", None, None)])
    cur.executemany("INSERT INTO app_user (user_id, username, password_hash, full_name) VALUES (%s,%s,%s,%s)",
                    [(1, "admin1", BCRYPT, "Admin One"), (2, "admin2", BCRYPT, "Admin Two")])


# --------------------------------------------------------------------- helpers
def allocate(cur, d, bus, route, source="MANUAL", rec=None):
    cur.execute("INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, recommendation_id) "
                "VALUES (%s,%s,%s,%s,%s)", (d, bus, route, source, rec))


def add_trip(cur, d, bus, route, direction="FROM_TTMC", dep="08:30", boarded=50, onboard=45,
             driver=1, conductor=2):
    cur.execute("INSERT INTO trip (cal_date, bus_id, route_id, direction, driver_id, conductor_id, "
                "scheduled_departure, total_boarded, max_onboard) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s)",
                (d, bus, route, direction, driver, conductor, dep, boarded, onboard))
    return cur.lastrowid


def new_recommendation(cur, d, lines, status="PENDING"):
    cur.execute("INSERT INTO allocation_recommendation (target_date, status, created_by) VALUES (%s,%s,1)",
                (d, status))
    rec = cur.lastrowid
    for bus, route in lines:
        cur.execute("INSERT INTO recommendation_line (recommendation_id, bus_id, route_id) VALUES (%s,%s,%s)",
                    (rec, bus, route))
    return rec


# --------------------------------------------------------------------- MongoDB
@pytest.fixture(scope="session")
def mongo_db():
    subprocess.run(["docker", "exec", "-i", "-e", f"MONGO_INITDB_DATABASE={TEST_DB}", MONGO_CONTAINER,
                    "mongosh", "--quiet", "-u", ENV["MONGO_INITDB_ROOT_USERNAME"],
                    "-p", ENV["MONGO_INITDB_ROOT_PASSWORD"], "--authenticationDatabase", "admin",
                    "--file", "/docker-entrypoint-initdb.d/01_collections.js"],
                   check=True, capture_output=True)
    client = pymongo.MongoClient(
        host=ENV.get("MONGO_HOST", "127.0.0.1"), port=int(ENV.get("MONGO_PORT", 27017)),
        username=ENV["MONGO_INITDB_ROOT_USERNAME"], password=ENV["MONGO_INITDB_ROOT_PASSWORD"],
        authSource="admin", tz_aware=True)
    yield client[TEST_DB]
    client.drop_database(TEST_DB)
    client.close()


@pytest.fixture()
def mdb(mongo_db):
    for name in mongo_db.list_collection_names():
        mongo_db[name].delete_many({})
    return mongo_db
