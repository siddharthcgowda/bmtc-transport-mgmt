"""Database access: a MySQL connection pool and a MongoDB client, plus small query helpers.

All SQL is parameterised. Transactions are explicit: `transaction()` commits on success and
rolls back on any error; stored procedures that manage their own transaction are called with
`call()`. The acting admin is passed to triggers through the session variable @app_user_id
(allocation audit trail).
"""

from __future__ import annotations

from contextlib import contextmanager
from datetime import date, datetime, time, timedelta
from decimal import Decimal

import mysql.connector
import mysql.connector.pooling
import pymongo
from flask import current_app, g


def init(app) -> None:
    m = app.config["MYSQL"]
    app.extensions["mysql_pool"] = mysql.connector.pooling.MySQLConnectionPool(
        pool_name=f"bmtc_{id(app)}", pool_size=app.config["MYSQL_POOL_SIZE"], pool_reset_session=True,
        host=m["host"], port=m["port"], user=m["user"], password=m["password"], database=m["database"],
        autocommit=False, charset="utf8mb4", collation="utf8mb4_0900_ai_ci", time_zone="+05:30")
    mg = app.config["MONGO"]
    client = pymongo.MongoClient(host=mg["host"], port=mg["port"], username=mg["username"] or None,
                                 password=mg["password"] or None, authSource="admin", tz_aware=True,
                                 serverSelectionTimeoutMS=5000)
    app.extensions["mongo_client"] = client
    app.extensions["mongo_db"] = client[mg["database"]]

    @app.teardown_appcontext
    def _release(_exc):
        cn = g.pop("mysql", None)
        if cn is not None:
            try:
                cn.rollback()            # never leave an open transaction in the pool
            finally:
                cn.close()


def conn():
    """The request's MySQL connection (taken from the pool on first use)."""
    if "mysql" not in g:
        g.mysql = current_app.extensions["mysql_pool"].get_connection()
    return g.mysql


def mongo():
    return current_app.extensions["mongo_db"]


def _clean(v):
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, (datetime, date)):
        return v.isoformat()
    if isinstance(v, timedelta):                                 # MySQL TIME
        s = int(v.total_seconds())
        return f"{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"
    if isinstance(v, time):
        return v.strftime("%H:%M:%S")
    if isinstance(v, (bytes, bytearray)):
        return v.decode()
    return v


def _rows(cur) -> list[dict]:
    cols = [c[0] for c in cur.description]
    return [{c: _clean(v) for c, v in zip(cols, row)} for row in cur.fetchall()]


def query(sql: str, params: tuple | dict = ()) -> list[dict]:
    cur = conn().cursor()
    try:
        cur.execute(sql, params)
        return _rows(cur)
    finally:
        cur.close()


def one(sql: str, params: tuple | dict = ()) -> dict | None:
    rows = query(sql, params)
    return rows[0] if rows else None


def call(proc: str, args: tuple, user_id: int | None = None) -> list[dict]:
    """Call a stored procedure; returns the rows of its result sets. Procedures that manage their
    own transaction (approve, reject, swap) commit or roll back themselves."""
    cn = conn()
    cn.commit()                                                  # start from a clean state
    cur = cn.cursor()
    try:
        cur.execute("SET @app_user_id = %s", (user_id,))
        cur.callproc(proc, args)
        rows = []
        for res in cur.stored_results():
            rows += _rows(res)
        cn.commit()
        return rows
    except Exception:
        cn.rollback()
        raise
    finally:
        try:
            cur.execute("SET @app_user_id = NULL")
        finally:
            cur.close()


@contextmanager
def transaction(user_id: int | None = None):
    """Run several statements atomically: commit on success, roll back on any error."""
    cn = conn()
    cn.commit()
    cur = cn.cursor()
    try:
        cur.execute("SET @app_user_id = %s", (user_id,))
        yield cur
        cn.commit()
    except Exception:
        cn.rollback()
        raise
    finally:
        try:
            cur.execute("SET @app_user_id = NULL")
        finally:
            cur.close()


def log_event(event_type: str, actor_kind: str, user_id: int | None = None, payload: dict | None = None) -> None:
    """Append an audit event to MongoDB (best effort: never breaks the request)."""
    doc = {"event_type": event_type, "at": datetime.now().astimezone(),
           "actor": {"kind": actor_kind, **({"user_id": int(user_id)} if user_id is not None else {})},
           "payload": payload or {}}
    try:
        mongo().event_logs.insert_one(doc)
    except Exception:                                            # noqa: BLE001 - logging must not fail requests
        current_app.logger.warning("could not write event log %s", event_type)
