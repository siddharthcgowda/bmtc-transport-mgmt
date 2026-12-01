"""Stored procedures (non-transactional behaviour) and views."""

from decimal import Decimal

import mysql.connector
import pytest

from conftest import D1, D2, add_trip, allocate


def call(cn, proc, args):
    c = cn.cursor(dictionary=True)
    c.callproc(proc, args)
    rows = [r for res in c.stored_results() for r in res.fetchall()]
    c.close()
    return rows


def as_dict(rows, key):
    return {r[key]: r for r in rows}


# ---------------------------------------------------------------- sp_available_buses
def test_available_buses_excludes_retired_uncommissioned_and_unavailable(cn, cur):
    cur.execute("INSERT INTO bus_availability VALUES (%s, 2, 'BREAKDOWN', 'test')", (D1,))
    ids = [r["bus_id"] for r in call(cn, "sp_available_buses", (D1,))]
    assert ids == [1, 3, 5]                        # 2 broken down, 4 not commissioned, 6 retired
    ids = [r["bus_id"] for r in call(cn, "sp_available_buses", ("2026-06-06",))]
    assert ids == [1, 2, 3, 4, 5]


# ---------------------------------------------------------------- minimum service (N3)
def test_min_service_from_headway_policy(cn, cur):
    """m = max(1, ceil((round_trip + layover) / H_max))."""
    rows = as_dict(call(cn, "sp_min_service", (D1,)), "route_no")
    assert rows["R-1"]["min_buses"] == 4         # 120 / 30
    assert rows["R-2"]["min_buses"] == 2         # 60 / 30
    assert rows["V-3"]["min_buses"] == 2         # 120 / 60
    assert rows["R-1"]["compatible_available"] == 3   # buses 1,2,3
    assert rows["R-1"]["individually_feasible"] == 0
    assert rows["V-3"]["compatible_available"] == 1
    # changing the policy changes the requirement — nothing is hard-coded
    cur.execute("UPDATE service_policy SET max_headway_min = 120 WHERE service_type='ORDINARY'")
    rows = as_dict(call(cn, "sp_min_service", (D1,)), "route_no")
    assert rows["R-1"]["min_buses"] == 1 and rows["R-1"]["individually_feasible"] == 1


def test_min_service_never_below_one(cur):
    cur.execute("UPDATE service_policy SET max_headway_min = 240 WHERE service_type='ORDINARY'")
    cur.execute("SELECT min_buses FROM v_route_min_service WHERE route_no='R-2'")
    assert cur.fetchone()["min_buses"] == 1


# ---------------------------------------------------------------- summaries
@pytest.fixture()
def operated_day(cur):
    """Two buses on R-1 on D1: four trips in two bands, both directions. Seats = 40."""
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 2, 1)
    add_trip(cur, D1, 1, 1, "FROM_TTMC", "08:30", boarded=100, onboard=70)   # 30 standing, AM_PEAK
    add_trip(cur, D1, 2, 1, "FROM_TTMC", "09:00", boarded=60, onboard=40)    # 0 standing,  AM_PEAK
    add_trip(cur, D1, 1, 1, "TO_TTMC", "12:00", boarded=30, onboard=20)      # MIDDAY
    add_trip(cur, D1, 2, 1, "TO_TTMC", "18:00", boarded=90, onboard=55)      # 15 standing, PM_PEAK


def test_refresh_daily_demand(cn, cur, operated_day):
    call(cn, "sp_refresh_daily_demand", (D1, D1))
    cur.execute("SELECT * FROM daily_route_demand")
    r = cur.fetchone()
    assert (r["total_boarded"], r["trips_operated"], r["buses_allocated"], r["peak_max_onboard"],
            r["standee_trips"], r["overcrowded_trips"]) == (280, 4, 2, 70, 45, 2)
    call(cn, "sp_refresh_daily_demand", (D1, D1))           # idempotent
    cur.execute("SELECT COUNT(*) n FROM daily_route_demand")
    assert cur.fetchone()["n"] == 1


def test_refresh_daily_demand_rejects_bad_range(cn):
    with pytest.raises(mysql.connector.Error):
        call(cn, "sp_refresh_daily_demand", (D2, D1))


def test_refresh_route_profiles(cn, cur, operated_day):
    call(cn, "sp_refresh_route_profiles", (D1, D1))
    cur.execute("SELECT band_id, direction, demand_share, critical_load_ratio FROM route_band_profile "
                "ORDER BY band_id, direction")
    rows = {(r["band_id"], r["direction"]): (r["demand_share"], r["critical_load_ratio"]) for r in cur.fetchall()}
    assert rows[(2, "FROM_TTMC")] == (Decimal("0.571429"), Decimal("0.68750"))    # 160/280, 110/160
    assert rows[(3, "TO_TTMC")] == (Decimal("0.107143"), Decimal("0.66667"))      # 30/280, 20/30
    assert rows[(4, "TO_TTMC")] == (Decimal("0.321429"), Decimal("0.61111"))      # 90/280, 55/90
    assert abs(sum(v[0] for v in rows.values()) - 1) < Decimal("0.00001")


# ---------------------------------------------------------------- views
def test_v_trip_load(cur, operated_day):
    cur.execute("SELECT scheduled_departure, band_code, standing_passengers, seated_load_factor "
                "FROM v_trip_load ORDER BY scheduled_departure")
    rows = [(r["band_code"], r["standing_passengers"], float(r["seated_load_factor"])) for r in cur.fetchall()]
    assert rows == [("AM_PEAK", 30, 1.75), ("AM_PEAK", 0, 1.0), ("MIDDAY", 0, 0.5), ("PM_PEAK", 15, 1.375)]


def test_v_route_daily_summary(cn, cur, operated_day):
    call(cn, "sp_refresh_daily_demand", (D1, D1))
    cur.execute("SELECT route_no, day_of_week, is_weekend, overcrowded_trip_share FROM v_route_daily_summary")
    assert cur.fetchone() == {"route_no": "R-1", "day_of_week": 2, "is_weekend": 0,
                              "overcrowded_trip_share": Decimal("0.500")}


def test_v_fleet_status(cur):
    allocate(cur, D1, 1, 1)
    cur.execute("INSERT INTO bus_availability VALUES (%s, 3, 'MAINTENANCE', 'service')", (D1,))
    cur.execute("SELECT bus_id, availability, allocated_route_no FROM v_fleet_status "
                "WHERE cal_date=%s ORDER BY bus_id", (D1,))
    assert [tuple(r.values()) for r in cur.fetchall()] == [
        (1, "AVAILABLE", "R-1"), (2, "AVAILABLE", None), (3, "MAINTENANCE", None), (5, "AVAILABLE", None)]


def test_v_allocation_conflicts_after_late_breakdown(cur):
    allocate(cur, D1, 1, 1)
    cur.execute("SELECT COUNT(*) n FROM v_allocation_conflicts")
    assert cur.fetchone()["n"] == 0
    cur.execute("INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) "
                "VALUES (1, 'BREAKDOWN', %s, %s)", (D1, D1))
    cur.execute("SELECT bus_id, conflict FROM v_allocation_conflicts")
    assert cur.fetchall() == [{"bus_id": 1, "conflict": "BUS_BREAKDOWN"}]


def test_v_trip_ticket_mismatch(cur):
    allocate(cur, D1, 1, 1)
    t = add_trip(cur, D1, 1, 1, boarded=10, onboard=8)
    cur.execute("INSERT INTO trip_ticket_summary VALUES (%s,'REGULAR',1,6,60), (%s,'SHAKTI',2,4,0)", (t, t))
    cur.execute("SELECT COUNT(*) n FROM v_trip_ticket_mismatch")
    assert cur.fetchone()["n"] == 0
    cur.execute("UPDATE trip SET total_boarded = 11 WHERE trip_id=%s", (t,))
    cur.execute("SELECT trip_id, tickets FROM v_trip_ticket_mismatch")
    assert cur.fetchone() == {"trip_id": t, "tickets": Decimal("10")}


def test_v_route_stops_ordered(cur):
    cur.execute("SELECT stop_name FROM v_route_stops_ordered WHERE route_no='R-1' AND direction='TO_TTMC' "
                "ORDER BY stop_sequence")
    assert [r["stop_name"] for r in cur.fetchall()] == ["Stop B", "Stop A", "Banashankari Bus Station"]


# ---------------------------------------------------------------- passenger search (self-join)
def test_routes_between_stops_respects_order_and_direction(cn):
    rows = call(cn, "sp_routes_between_stops", ("Stop A", "Stop B"))
    assert sorted((r["route_no"], r["direction"], r["stop_intervals"], r["fare_inr"]) for r in rows) == [
        ("R-1", "FROM_TTMC", 1, Decimal("10.00")), ("R-7", "FROM_TTMC", 1, Decimal("10.00"))]
    rows = call(cn, "sp_routes_between_stops", ("Stop B", "Banashankari Bus Station"))
    assert sorted(r["route_no"] for r in rows) == ["R-1", "R-7", "V-3"]
    # C -> B only exists in R-7's TO_TTMC direction (reverse order)
    rows = call(cn, "sp_routes_between_stops", ("Stop C", "Stop B"))
    assert [(r["route_no"], r["direction"]) for r in rows] == [("R-7", "TO_TTMC")]
    rows = call(cn, "sp_routes_between_stops", ("Stop F", "Stop D"))
    assert [(r["route_no"], r["direction"], r["stop_intervals"]) for r in rows] == [("R-7", "TO_TTMC", 2)]
    assert call(cn, "sp_routes_between_stops", ("Stop C", "Stop C")) == []
