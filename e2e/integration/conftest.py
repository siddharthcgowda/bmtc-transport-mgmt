"""Fixtures for the system integration suite (Milestone 7).

These tests talk to a *running* API over HTTP (Flask on E2E_API, started by `e2e/run.py`) that is
pointed at the cloned full dataset `bmtc_e2e`, and they check the effects directly in MySQL and
MongoDB. Run them through `python e2e/run.py --only api`; they are skipped otherwise.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import mysql.connector
import pymongo
import pytest
import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import stack  # noqa: E402

API = os.environ.get("E2E_API")
DB = os.environ.get("E2E_DATABASE", stack.E2E_DB)

if not API:
    pytest.skip("E2E_API is not set: run `python e2e/run.py`", allow_module_level=True)
if DB == stack.SOURCE:
    raise RuntimeError("The integration suite must never run against the application database")


class Client:
    """HTTP client with the browser's session rules: cookies, and the CSRF header on writes."""

    def __init__(self):
        self.s = requests.Session()

    def _url(self, path: str) -> str:
        return API + path

    def get(self, path, **kw):
        return self.s.get(self._url(path), timeout=120, **kw)

    def _send(self, method, path, csrf=True, **kw):
        headers = kw.pop("headers", {})
        token = self.s.cookies.get("csrf_access_token")
        if csrf and token:
            headers["X-CSRF-TOKEN"] = token
        return self.s.request(method, self._url(path), headers=headers, timeout=180, **kw)

    def post(self, path, **kw):
        return self._send("POST", path, **kw)

    def put(self, path, **kw):
        return self._send("PUT", path, **kw)

    def patch(self, path, **kw):
        return self._send("PATCH", path, **kw)

    def delete(self, path, **kw):
        return self._send("DELETE", path, **kw)

    def login(self, username=None, password=None):
        return self.post("/auth/login", json={"username": username or os.environ["E2E_ADMIN_USER"],
                                              "password": password or os.environ["E2E_ADMIN_PASSWORD"]})


@pytest.fixture()
def anon() -> Client:
    return Client()


@pytest.fixture(scope="session")
def admin() -> Client:
    c = Client()
    r = c.login()
    assert r.status_code == 200, r.text
    return c


@pytest.fixture(scope="session")
def sql():
    e = stack.env()
    cn = mysql.connector.connect(host=e.get("MYSQL_HOST", "127.0.0.1"), port=int(e.get("MYSQL_PORT", 3306)),
                                 user=e.get("MYSQL_USER", "bmtc_app"), password=e["MYSQL_PASSWORD"], database=DB,
                                 autocommit=True)

    def run(q, params=()):
        cur = cn.cursor(dictionary=True)
        cur.execute(q, params)
        rows = cur.fetchall() if cur.with_rows else []
        cur.close()
        return rows

    yield run
    cn.close()


@pytest.fixture(scope="session")
def mongo():
    e = stack.env()
    client = pymongo.MongoClient(host=e.get("MONGO_HOST", "127.0.0.1"), port=int(e.get("MONGO_PORT", 27017)),
                                 username=e["MONGO_INITDB_ROOT_USERNAME"], password=e["MONGO_INITDB_ROOT_PASSWORD"],
                                 authSource="admin")
    yield client[DB]
    client.close()


@pytest.fixture()
def allocation_state(sql):
    """Fingerprint of the whole official allocation (and its audit trail)."""
    def snap():
        a = sql("SELECT COUNT(*) AS n, COALESCE(SUM(CRC32(CONCAT_WS(',', cal_date, bus_id, route_id, source))), 0) AS h "
                "FROM daily_allocation")[0]
        hist = sql("SELECT COUNT(*) AS n FROM allocation_history")[0]["n"]
        return int(a["n"]), int(a["h"]), int(hist)
    return snap
