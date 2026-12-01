"""Triggers: cross-table business rules and audit trail."""

import mysql.connector
import pytest

from conftest import D1, D2, add_trip, allocate, new_recommendation

SIGNAL = 1644  # ER_SIGNAL_EXCEPTION (SQLSTATE 45000)


def rejected(fn, *args, match=""):
    with pytest.raises(mysql.connector.Error) as e:
        fn(*args)
    assert e.value.errno == SIGNAL, e.value.msg
    assert match in e.value.msg
    return e.value.msg


# ---------------------------------------------------------------- allocation rules
def test_allocation_of_valid_bus_succeeds(cur):
    allocate(cur, D1, 1, 1)
    cur.execute("SELECT COUNT(*) n FROM daily_allocation")
    assert cur.fetchone()["n"] == 1


def test_incompatible_bus_type_rejected(cur):
    rejected(allocate, cur, D1, 5, 1, match="not compatible")   # Vajra bus on ordinary route
    rejected(allocate, cur, D1, 1, 3, match="not compatible")   # ordinary bus on Vajra route


def test_retired_bus_rejected(cur):
    rejected(allocate, cur, D1, 6, 1, match="retired")


def test_not_yet_commissioned_bus_rejected(cur):
    rejected(allocate, cur, D1, 4, 1, match="not commissioned")   # commissioned 2026-06-05


def test_unavailable_bus_rejected(cur):
    cur.execute("INSERT INTO bus_availability VALUES (%s, 2, 'OFF_ROAD', 'test')", (D1,))
    rejected(allocate, cur, D1, 2, 1, match="unavailable")
    allocate(cur, D2, 2, 1)   # other days unaffected


def test_explicitly_available_row_is_allowed(cur):
    cur.execute("INSERT INTO bus_availability VALUES (%s, 2, 'AVAILABLE', NULL)", (D1,))
    allocate(cur, D1, 2, 1)


def test_update_to_incompatible_route_rejected(cur):
    allocate(cur, D1, 1, 1)
    rejected(cur.execute, "UPDATE daily_allocation SET route_id = 3 WHERE cal_date=%s AND bus_id=1", (D1,),
             match="not compatible")


# ---------------------------------------------------------------- maintenance
def test_maintenance_marks_whole_period_unavailable(cur):
    cur.execute("INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) "
                "VALUES (3, 'SCHEDULED', '2026-06-02', '2026-06-04')")
    cur.execute("SELECT cal_date, status FROM bus_availability WHERE bus_id = 3 ORDER BY cal_date")
    rows = [(str(r["cal_date"]), r["status"]) for r in cur.fetchall()]
    assert rows == [("2026-06-02", "MAINTENANCE"), ("2026-06-03", "MAINTENANCE"), ("2026-06-04", "MAINTENANCE")]
    rejected(allocate, cur, "2026-06-03", 3, 1, match="MAINTENANCE")


def test_breakdown_overrides_existing_status(cur):
    cur.execute("INSERT INTO bus_availability VALUES (%s, 3, 'AVAILABLE', NULL)", (D1,))
    cur.execute("INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) "
                "VALUES (3, 'BREAKDOWN', %s, %s)", (D1, D1))
    cur.execute("SELECT status FROM bus_availability WHERE bus_id = 3 AND cal_date = %s", (D1,))
    assert cur.fetchone()["status"] == "BREAKDOWN"


# ---------------------------------------------------------------- audit trail
def test_history_records_insert_update_delete_with_actor(cur):
    cur.execute("SET @app_user_id = 2")
    allocate(cur, D1, 1, 1)
    cur.execute("UPDATE daily_allocation SET route_id = 2 WHERE cal_date=%s AND bus_id=1", (D1,))
    cur.execute("DELETE FROM daily_allocation WHERE cal_date=%s AND bus_id=1", (D1,))
    cur.execute("SELECT action, old_route_id, new_route_id, changed_by FROM allocation_history ORDER BY history_id")
    assert [tuple(r.values()) for r in cur.fetchall()] == [
        ("INSERT", None, 1, 2), ("UPDATE", 1, 2, 2), ("DELETE", 2, None, 2)]


def test_history_is_append_only(cur):
    allocate(cur, D1, 1, 1)
    rejected(cur.execute, "UPDATE allocation_history SET new_route_id = 2", match="append-only")
    rejected(cur.execute, "DELETE FROM allocation_history", match="append-only")


# ---------------------------------------------------------------- recommendations
def test_recommendation_line_validated(cur):
    cur.execute("INSERT INTO allocation_recommendation (target_date) VALUES (%s)", (D1,))
    rec = cur.lastrowid
    rejected(cur.execute, "INSERT INTO recommendation_line VALUES (%s, 5, 1, 0)", (rec,), match="not compatible")


def test_non_pending_recommendation_is_frozen(cur):
    rec = new_recommendation(cur, D1, [(1, 1)])
    cur.execute("UPDATE allocation_recommendation SET status='REJECTED', reviewed_by=1, reviewed_at=NOW() "
                "WHERE recommendation_id=%s", (rec,))
    rejected(cur.execute, "INSERT INTO recommendation_line VALUES (%s, 2, 1, 1)", (rec,), match="PENDING")
    rejected(cur.execute, "UPDATE recommendation_line SET route_id = 2 WHERE recommendation_id=%s", (rec,),
             match="PENDING")
    rejected(cur.execute, "DELETE FROM recommendation_line WHERE recommendation_id=%s", (rec,), match="PENDING")


# ---------------------------------------------------------------- time bands
def test_overlapping_time_band_rejected(cur):
    rejected(cur.execute, "INSERT INTO time_band VALUES (9, 'X', '07:00', '09:00')", match="overlaps")
    rejected(cur.execute, "UPDATE time_band SET end_time = '12:00' WHERE band_id = 2", match="overlaps")
    cur.execute("UPDATE time_band SET end_time = '10:30' WHERE band_id = 2")  # shrinking is fine


# ---------------------------------------------------------------- trip crew
def test_trip_crew_roles_enforced(cur):
    allocate(cur, D1, 1, 1)
    rejected(add_trip, cur, D1, 1, 1, "FROM_TTMC", "08:00", 10, 5, 2, None, match="DRIVER")     # conductor as driver
    rejected(add_trip, cur, D1, 1, 1, "FROM_TTMC", "08:00", 10, 5, 1, 1, match="CONDUCTOR")     # driver as conductor
    add_trip(cur, D1, 1, 1, conductor=None)  # driver-only trip allowed
