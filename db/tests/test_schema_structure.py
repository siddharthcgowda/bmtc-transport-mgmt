"""Structural and normalization checks on the catalogue (information_schema)."""

import pytest

from conftest import TEST_DB

EXPECTED_TABLES = {
    "service_policy", "time_band", "calendar_date", "stop", "depot", "bus_type", "bus", "route",
    "route_stop", "route_bus_type_compat", "fare_slab", "staff", "timetable", "app_user",
    "bus_availability", "maintenance_record", "model_version", "demand_prediction",
    "allocation_recommendation", "recommendation_line", "recommendation_route_summary",
    "daily_allocation", "allocation_history", "trip", "trip_ticket_summary",
    "daily_route_demand", "route_band_profile",
}
EXPECTED_VIEWS = {"v_trip_load", "v_route_daily_summary", "v_fleet_status", "v_route_stops_ordered",
                  "v_route_min_service", "v_allocation_conflicts", "v_trip_ticket_mismatch"}
EXPECTED_PROCS = {"sp_available_buses", "sp_min_service", "sp_refresh_daily_demand",
                  "sp_refresh_route_profiles", "sp_approve_recommendation", "sp_reject_recommendation",
                  "sp_swap_buses", "sp_routes_between_stops", "sp_check_recommendation_line",
                  "sp_check_trip_crew", "sp_quote_fare"}
EXPECTED_FUNCS = {"fn_allocation_error", "fn_stop_intervals", "fn_fare_slab_for", "fn_journey_fare"}

# Tables allowed to hold derived values (documented denormalisation, docs/NORMALIZATION.md)
SUMMARY_TABLES = {"daily_route_demand", "route_band_profile", "recommendation_route_summary"}


def names(cur, sql):
    cur.execute(sql, (TEST_DB,))
    return {next(iter(r.values())) for r in cur.fetchall()}


def test_all_expected_objects_exist(cur):
    assert names(cur, "SELECT table_name FROM information_schema.tables "
                      "WHERE table_schema=%s AND table_type='BASE TABLE'") == EXPECTED_TABLES
    assert names(cur, "SELECT table_name FROM information_schema.views WHERE table_schema=%s") == EXPECTED_VIEWS
    assert names(cur, "SELECT routine_name FROM information_schema.routines "
                      "WHERE routine_schema=%s AND routine_type='PROCEDURE'") == EXPECTED_PROCS
    assert names(cur, "SELECT routine_name FROM information_schema.routines "
                      "WHERE routine_schema=%s AND routine_type='FUNCTION'") == EXPECTED_FUNCS


def test_every_table_has_primary_key(cur):
    cur.execute("""SELECT t.table_name FROM information_schema.tables t
                   LEFT JOIN information_schema.table_constraints c
                     ON c.table_schema = t.table_schema AND c.table_name = t.table_name
                    AND c.constraint_type = 'PRIMARY KEY'
                   WHERE t.table_schema = %s AND t.table_type = 'BASE TABLE' AND c.constraint_name IS NULL""",
                (TEST_DB,))
    assert cur.fetchall() == []


def test_all_tables_innodb_utf8mb4(cur):
    cur.execute("SELECT table_name, engine, table_collation FROM information_schema.tables "
                "WHERE table_schema=%s AND table_type='BASE TABLE'", (TEST_DB,))
    for r in cur.fetchall():
        assert r["ENGINE"] == "InnoDB", r
        assert r["TABLE_COLLATION"].startswith("utf8mb4"), r


def test_every_foreign_key_is_indexed(cur):
    """Each FK's columns must be the leading columns of some index (join/delete performance)."""
    cur.execute("""SELECT k.table_name, k.constraint_name,
                          GROUP_CONCAT(k.column_name ORDER BY k.ordinal_position) AS cols
                   FROM information_schema.key_column_usage k
                   WHERE k.table_schema = %s AND k.referenced_table_name IS NOT NULL
                   GROUP BY k.table_name, k.constraint_name""", (TEST_DB,))
    fks = cur.fetchall()
    cur.execute("""SELECT table_name, index_name, GROUP_CONCAT(column_name ORDER BY seq_in_index) AS cols
                   FROM information_schema.statistics WHERE table_schema = %s
                   GROUP BY table_name, index_name""", (TEST_DB,))
    idx = {}
    for r in cur.fetchall():
        idx.setdefault(r["TABLE_NAME"], []).append(r["cols"])
    missing = [(f["TABLE_NAME"], f["cols"]) for f in fks
               if not any(i.startswith(f["cols"]) for i in idx[f["TABLE_NAME"]])]
    assert missing == []


@pytest.mark.parametrize("table,forbidden", [
    # 3NF: these would be transitively dependent on the key via another attribute
    ("trip", {"seating_capacity", "standing_passengers", "route_no", "service_type", "bus_type_id"}),
    ("bus", {"seating_capacity", "rated_capacity", "service_type", "is_ac"}),
    ("route_stop", {"stop_name", "latitude", "longitude", "route_no", "fare_stage", "fare_inr"}),
    ("trip_ticket_summary", {"from_stage", "to_stage", "min_intervals", "max_intervals"}),
    ("daily_allocation", {"route_no", "registration_no", "bus_type_id"}),
    ("recommendation_line", {"target_date"}),
    ("calendar_date", {"is_holiday", "holiday_name"}),  # holidays out of scope (D11)
])
def test_no_transitively_dependent_columns(cur, table, forbidden):
    cur.execute("SELECT column_name FROM information_schema.columns WHERE table_schema=%s AND table_name=%s",
                (TEST_DB, table))
    cols = {r["COLUMN_NAME"] for r in cur.fetchall()}
    assert not (cols & forbidden)


def test_standing_passengers_not_stored_anywhere(cur):
    cur.execute("SELECT table_name FROM information_schema.columns c "
                "JOIN information_schema.tables t USING (table_schema, table_name) "
                "WHERE c.table_schema=%s AND t.table_type='BASE TABLE' AND c.column_name LIKE %s",
                (TEST_DB, "%standing%"))
    assert cur.fetchall() == []


def test_derived_calendar_attributes_are_generated(cur):
    cur.execute("SELECT column_name, extra FROM information_schema.columns "
                "WHERE table_schema=%s AND table_name='calendar_date' AND column_name IN ('day_of_week','is_weekend')",
                (TEST_DB,))
    rows = cur.fetchall()
    assert len(rows) == 2 and all("GENERATED" in r["EXTRA"] for r in rows)


def test_natural_keys_are_unique(cur):
    """Candidate keys identified in docs/NORMALIZATION.md are enforced."""
    cur.execute("SELECT table_name, GROUP_CONCAT(column_name ORDER BY seq_in_index) cols "
                "FROM information_schema.statistics WHERE table_schema=%s AND non_unique=0 "
                "GROUP BY table_name, index_name", (TEST_DB,))
    uniques = {(r["TABLE_NAME"], r["cols"]) for r in cur.fetchall()}
    for key in [("route", "route_no"), ("bus", "registration_no"), ("bus_type", "model_name"),
                ("stop", "gtfs_stop_id"), ("staff", "employee_code"), ("app_user", "username"),
                ("daily_allocation", "cal_date,bus_id"), ("time_band", "band_code"),
                ("recommendation_line", "recommendation_id,bus_id"),
                ("route_stop", "route_id,direction,stop_id"), ("fare_slab", "min_intervals")]:
        assert key in uniques, key


def test_trip_query_uses_index(cur):
    cur.execute("EXPLAIN SELECT * FROM trip WHERE cal_date = '2026-06-01' AND route_id = 1")
    plan = cur.fetchone()
    assert plan["key"] is not None and plan["type"] in ("ref", "range")
