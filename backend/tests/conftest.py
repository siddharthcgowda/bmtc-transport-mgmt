"""API test fixtures.

A separate `bmtc_api_test` database (MySQL and MongoDB) is built from the init scripts and seeded
with a small, deterministic network: 3 routes, 14 buses, 28 days of operated trips (1-28 June
2026), demand predictions for 29 and 30 June from a registered model, and two admin accounts.
Application data is never touched. Requires `docker compose up -d`.
"""

from __future__ import annotations

import os
import subprocess
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import bcrypt
import mysql.connector
import pymongo
import pytest

from backend.app import config as app_config
from backend.app import create_app
from backend.app.config import _env_file

ROOT = Path(__file__).resolve().parents[2]
DB = "bmtc_api_test"
ENV = {**_env_file(), **os.environ}
PASSWORD = "correct-horse-battery"
D29, D30 = date(2026, 6, 29), date(2026, 6, 30)


def _mysql_root(sql=None, stdin=None, database=""):
    cmd = ["docker", "exec", "-i", "-e", f"MYSQL_PWD={ENV['MYSQL_ROOT_PASSWORD']}",
           os.environ.get("BMTC_MYSQL_CONTAINER", "bmtc-mysql"), "mysql", "-uroot", "--default-character-set=utf8mb4"]
    if database:
        cmd.append(database)
    if sql is not None:
        cmd += ["-e", sql]
    subprocess.run(cmd, input=stdin, check=True, capture_output=True)


def _seed(cur) -> None:
    cur.executemany("INSERT INTO service_policy (service_type, display_name, is_ac, max_headway_min, service_start, "
                    "service_end) VALUES (%s,%s,%s,%s,'05:00','23:00')",
                    [("ORDINARY", "Ordinary", 0, 60), ("VAJRA", "Vajra", 1, 90)])
    cur.executemany("INSERT INTO time_band VALUES (%s,%s,%s,%s)",
                    [(1, "EARLY", "00:00", "07:00"), (2, "AM_PEAK", "07:00", "10:30"), (3, "MIDDAY", "10:30", "16:30"),
                     (4, "PM_PEAK", "16:30", "20:00"), (5, "LATE", "20:00", "23:59:59")])
    cur.executemany("INSERT INTO calendar_date (cal_date) VALUES (%s)",
                    [(date(2026, 6, 1) + timedelta(days=i),) for i in range(30)])
    stops = [(1, "T", "Banashankari Bus Station", 1), (2, "A", "Stop A", 0), (3, "B", "Stop B", 0),
             (4, "C", "Stop C", 0), (5, "D", "Stop D", 0), (6, "E", "Stop E", 0)]
    cur.executemany("INSERT INTO stop (stop_id, gtfs_stop_id, stop_name, latitude, longitude, is_ttmc, provenance, "
                    "source_url) VALUES (%s,%s,%s,12.9,77.5,%s,'verified','https://example.org/gtfs')", stops)
    cur.execute("INSERT INTO depot (depot_id, name, stop_id) VALUES (1, 'Test depot', 1)")
    routes = [(1, "R-1", "ORDINARY", 3), (2, "R-2", "ORDINARY", 5), (3, "V-3", "VAJRA", 6)]
    cur.executemany("INSERT INTO route (route_id, route_no, service_type, origin_stop_id, destination_stop_id, "
                    "distance_km, round_trip_min, layover_min, provenance, source_url) "
                    "VALUES (%s,%s,%s,1,%s,10,100,20,'verified','https://example.org/gtfs')", routes)
    patterns = {1: [1, 2, 3], 2: [1, 2, 4, 5], 3: [1, 4, 6]}
    rs = []
    for rid, seq in patterns.items():
        for i, s in enumerate(seq):
            rs.append((rid, "FROM_TTMC", i + 1, s, i * 3, i * 8))
        for i, s in enumerate(reversed(seq)):
            rs.append((rid, "TO_TTMC", i + 1, s, i * 3, i * 8))
    cur.executemany("INSERT INTO route_stop (route_id, direction, stop_sequence, stop_id, distance_from_origin_km, "
                    "scheduled_offset_min) VALUES (%s,%s,%s,%s,%s,%s)", rs)
    cur.executemany("INSERT INTO route_bus_type_compat VALUES (%s, 1)", [(1,), (2,), (3,)])
    cur.executemany("INSERT INTO timetable (route_id, direction, day_type, departure_time, provenance) "
                    "VALUES (%s,%s,'WEEKDAY',%s,'verified')",
                    [(r, d, t) for r in (1, 2, 3) for d in ("FROM_TTMC", "TO_TTMC") for t in ("06:00", "08:00", "18:00")])
    cur.executemany("INSERT INTO bus (bus_id, registration_no, bus_type_id, depot_id, commissioned_on) "
                    "VALUES (%s, %s, 1, 1, '2020-01-01')", [(i, f"SYN-BUS-{i:04d}") for i in range(1, 15)])
    cur.executemany("INSERT INTO staff (staff_id, employee_code, full_name, role, depot_id, licence_no, "
                    "licence_valid_until, hired_on) VALUES (%s,%s,%s,%s,1,%s,%s,'2020-01-01')",
                    [(1, "SYN-D-1", "Synthetic Driver", "DRIVER", "SYN-L-1", "2030-01-01"),
                     (2, "SYN-C-1", "Synthetic Conductor", "CONDUCTOR", None, None)])
    home = {1: [1, 2, 3, 4], 2: [5, 6, 7], 3: [8, 9, 10]}          # buses 11-14 are spares
    alloc, trips = [], []
    peak = {1: 70, 2: 55, 3: 45}                                    # route 1 is the most crowded
    for k in range(28):
        d = date(2026, 6, 1) + timedelta(days=k)
        for rid, buses in home.items():
            for b in buses:
                alloc.append((d, b, rid))
            for band_t, mult in (("06:00", .5), ("08:00", 1.0), ("09:30", 1.0), ("12:00", .4), ("18:00", .9),
                                 ("21:00", .3)):
                for di, direction in enumerate(("FROM_TTMC", "TO_TTMC")):
                    for j, b in enumerate(buses):
                        onboard = int(peak[rid] * mult * (1.0 + 0.25 * ((j + k) % 3 - 1)) * (0.8 if di else 1.0))
                        trips.append((d, b, rid, direction, band_t, int(onboard * 1.8) + 1, onboard))
    cur.executemany("INSERT INTO daily_allocation (cal_date, bus_id, route_id, source) VALUES (%s,%s,%s,'MANUAL')", alloc)
    cur.executemany("INSERT INTO trip (cal_date, bus_id, route_id, direction, driver_id, conductor_id, "
                    "scheduled_departure, total_boarded, max_onboard) VALUES (%s,%s,%s,%s,1,2,%s,%s,%s)", trips)
    cur.callproc("sp_refresh_daily_demand", (date(2026, 6, 1), date(2026, 6, 28)))
    cur.execute("INSERT INTO model_version (model_version_id, algorithm, train_start, train_end, mae, rmse, wape, r2, "
                "artifact_path) VALUES (1, 'RandomForestRegressor', '2026-06-01', '2026-06-28', 50, 70, 0.05, 0.9, "
                "'ml/artifacts/test/random_forest.joblib')")
    demand = {1: 1900.0, 2: 1000.0, 3: 650.0}
    cur.executemany("INSERT INTO demand_prediction (route_id, cal_date, model_version_id, predicted_demand, lower_bound, "
                    "upper_bound) VALUES (%s,%s,1,%s,%s,%s)",
                    [(r, d, v, v * 0.9, v * 1.15) for d in (D29, D30) for r, v in demand.items()])
    h = bcrypt.hashpw(PASSWORD.encode(), bcrypt.gensalt(rounds=4)).decode()
    cur.executemany("INSERT INTO app_user (user_id, username, password_hash, full_name, is_active) VALUES (%s,%s,%s,%s,%s)",
                    [(1, "admin_test", h, "Test Admin", 1), (2, "disabled_admin", h, "Disabled Admin", 0)])


@pytest.fixture(scope="session")
def databases():
    user = ENV.get("MYSQL_USER", "bmtc_app")
    _mysql_root(f"DROP DATABASE IF EXISTS {DB}; CREATE DATABASE {DB}; GRANT ALL PRIVILEGES ON {DB}.* TO '{user}'@'%';")
    for f in sorted((ROOT / "db" / "mysql" / "init").glob("*.sql")):
        _mysql_root(stdin=f.read_bytes(), database=DB)
    cn = mysql.connector.connect(host=ENV.get("MYSQL_HOST", "127.0.0.1"), port=int(ENV.get("MYSQL_PORT", 3306)),
                                 user=user, password=ENV["MYSQL_PASSWORD"], database=DB)
    cur = cn.cursor()
    _seed(cur)
    cn.commit()
    cn.close()

    subprocess.run(["docker", "exec", "-i", "-e", f"MONGO_INITDB_DATABASE={DB}",
                    os.environ.get("BMTC_MONGO_CONTAINER", "bmtc-mongo"), "mongosh", "--quiet",
                    "-u", ENV["MONGO_INITDB_ROOT_USERNAME"], "-p", ENV["MONGO_INITDB_ROOT_PASSWORD"],
                    "--authenticationDatabase", "admin", "--file", "/docker-entrypoint-initdb.d/01_collections.js"],
                   check=True, capture_output=True)
    client = pymongo.MongoClient(host=ENV.get("MONGO_HOST", "127.0.0.1"), port=int(ENV.get("MONGO_PORT", 27017)),
                                 username=ENV["MONGO_INITDB_ROOT_USERNAME"], password=ENV["MONGO_INITDB_ROOT_PASSWORD"],
                                 authSource="admin")
    mdb = client[DB]
    for c in ("complaints", "ml_runs", "optimization_runs", "event_logs"):
        mdb[c].delete_many({})
    now = datetime.now(timezone.utc)
    mdb.ml_runs.insert_one({"run_id": str(uuid.uuid4()), "model_version_id": 1, "algorithm": "RandomForestRegressor",
                            "created_at": now, "train_window": {"start": now, "end": now},
                            "metrics": {"random_forest": {"test": {"mae": 50.0}}}, "features": ["lag_7"],
                            "feature_importances": [{"feature": "lag_7", "importance": 1.0}]})
    yield {"mysql": DB, "mongo": mdb}
    client.drop_database(DB)
    client.close()
    _mysql_root(f"DROP DATABASE IF EXISTS {DB};")


@pytest.fixture(scope="session")
def app(databases):
    base = app_config.load({"ENV": "testing"})
    return create_app({"ENV": "testing", "TESTING": True, "SECRET_KEY": "t" * 40, "JWT_SECRET_KEY": "j" * 40,
                       "MYSQL": {**base["MYSQL"], "database": DB}, "MONGO": {**base["MONGO"], "database": DB},
                       "LOGIN_MAX_ATTEMPTS": 3, "MYSQL_POOL_SIZE": 4})


@pytest.fixture()
def client(app):
    return app.test_client()


class Admin:
    """Logged-in client that sends the CSRF header on state-changing requests."""

    def __init__(self, client):
        self.c = client
        r = client.post("/api/auth/login", json={"username": "admin_test", "password": PASSWORD})
        assert r.status_code == 200, r.get_json()
        self.csrf = client.get_cookie("csrf_access_token").value

    def get(self, url, **kw):
        return self.c.get(url, **kw)

    def _send(self, method, url, **kw):
        kw.setdefault("headers", {})["X-CSRF-TOKEN"] = self.csrf
        return getattr(self.c, method)(url, **kw)

    def post(self, url, **kw):
        return self._send("post", url, **kw)

    def put(self, url, **kw):
        return self._send("put", url, **kw)

    def patch(self, url, **kw):
        return self._send("patch", url, **kw)

    def delete(self, url, **kw):
        return self._send("delete", url, **kw)


@pytest.fixture()
def admin(app):
    return Admin(app.test_client())


@pytest.fixture()
def sql(databases):
    """Direct read access to the test database for assertions."""
    cn = mysql.connector.connect(host=ENV.get("MYSQL_HOST", "127.0.0.1"), port=int(ENV.get("MYSQL_PORT", 3306)),
                                 user=ENV.get("MYSQL_USER", "bmtc_app"), password=ENV["MYSQL_PASSWORD"], database=DB,
                                 autocommit=True)

    def run(q, params=()):
        cur = cn.cursor(dictionary=True)
        cur.execute(q, params)
        rows = cur.fetchall()
        cur.close()
        return rows
    yield run
    cn.close()
