"""Declarative constraints: CHECK, UNIQUE, PRIMARY / FOREIGN KEY, generated columns."""

import mysql.connector
import pytest
from mysql.connector import errorcode

from conftest import BCRYPT, D1, D6, add_trip, allocate

CHECK = errorcode.ER_CHECK_CONSTRAINT_VIOLATED      # 3819
DUP = errorcode.ER_DUP_ENTRY                        # 1062
FK_CHILD = errorcode.ER_NO_REFERENCED_ROW_2         # 1452
FK_PARENT = errorcode.ER_ROW_IS_REFERENCED_2        # 1451


def fails(cur, errno, sql, params=()):
    with pytest.raises(mysql.connector.Error) as e:
        cur.execute(sql, params)
    assert e.value.errno == errno, e.value.msg


# ---------------------------------------------------------------- CHECK
def test_max_onboard_cannot_exceed_total_boarded(cur):
    allocate(cur, D1, 1, 1)
    with pytest.raises(mysql.connector.Error) as e:
        add_trip(cur, D1, 1, 1, boarded=40, onboard=41)
    assert e.value.errno == CHECK


def test_overcrowding_above_seats_is_allowed(cur):
    """Passenger counts are NOT capped at seating capacity (requirement)."""
    allocate(cur, D1, 1, 1)
    add_trip(cur, D1, 1, 1, boarded=150, onboard=85)  # 40 seats
    cur.execute("SELECT standing_passengers FROM v_trip_load")
    assert cur.fetchone()["standing_passengers"] == 45


@pytest.mark.parametrize("seats,rated,crush", [
    (0, 10, 20),     # no seats
    (40, 39, 60),    # rated below seating
    (40, 40, 60),    # rated equal to seating: the three capacities must be distinct
    (40, 60, 59),    # crush below rated
    (40, 60, 60),    # crush equal to rated
])
def test_bus_type_capacity_ordering(cur, seats, rated, crush):
    """seating < rated < crush (D12: three distinct, conceptually different capacities)."""
    fails(cur, CHECK, "INSERT INTO bus_type (model_name, fuel, is_ac, seating_capacity, "
                      "rated_capacity, crush_capacity, provenance) VALUES ('X','DIESEL',0,%s,%s,%s,'synthetic')",
          (seats, rated, crush))


def test_capacity_is_configured_in_one_place(cur):
    """Changing the single bus-type row changes standing for every bus (3NF, D12)."""
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 2, 2)
    add_trip(cur, D1, 1, 1, boarded=80, onboard=50)
    add_trip(cur, D1, 2, 2, boarded=80, onboard=55)
    cur.execute("SELECT SUM(standing_passengers) s FROM v_trip_load")
    assert cur.fetchone()["s"] == 10 + 15                          # 40 seats
    cur.execute("UPDATE bus_type SET seating_capacity = 45, rated_capacity = 65, crush_capacity = 95 "
                "WHERE bus_type_id = 1")
    cur.execute("SELECT SUM(standing_passengers) s FROM v_trip_load")
    assert cur.fetchone()["s"] == 5 + 10                           # 45 seats


def test_verified_rows_need_source(cur):
    fails(cur, CHECK, "INSERT INTO stop (stop_name, latitude, longitude, provenance) VALUES ('X', 12.9, 77.5, 'verified')")


def test_route_terminals_differ(cur):
    fails(cur, CHECK, "INSERT INTO route (route_no, service_type, origin_stop_id, destination_stop_id, distance_km, "
                      "round_trip_min, provenance) VALUES ('Z', 'ORDINARY', 1, 1, 5, 30, 'synthetic')")


def test_driver_requires_licence(cur):
    fails(cur, CHECK, "INSERT INTO staff (employee_code, full_name, role, depot_id, hired_on) "
                      "VALUES ('SYN-D-9', 'X', 'DRIVER', 1, '2020-01-01')")


def test_password_must_be_bcrypt_hash(cur):
    fails(cur, CHECK, "INSERT INTO app_user (username, password_hash, full_name) VALUES ('u', 'plaintext', 'U')")


def test_policy_bounds(cur):
    fails(cur, CHECK, "UPDATE service_policy SET default_reserve_fraction = 0.6 WHERE service_type='ORDINARY'")
    fails(cur, CHECK, "UPDATE service_policy SET max_headway_min = 0 WHERE service_type='ORDINARY'")


def test_allocation_source_consistency(cur):
    fails(cur, CHECK, "INSERT INTO daily_allocation (cal_date, bus_id, route_id, source) "
                      "VALUES (%s, 1, 1, 'RECOMMENDATION')", (D1,))


def test_reviewed_status_requires_reviewer(cur):
    fails(cur, CHECK, "INSERT INTO allocation_recommendation (target_date, status) VALUES (%s, 'APPROVED')", (D1,))


# ---------------------------------------------------------------- UNIQUE / PK
def test_route_number_unique(cur):
    fails(cur, DUP, "INSERT INTO route (route_no, service_type, origin_stop_id, destination_stop_id, distance_km, "
                    "round_trip_min, provenance) VALUES ('R-1', 'ORDINARY', 1, 2, 5, 30, 'synthetic')")


def test_only_one_ttmc_stop(cur):
    fails(cur, DUP, "INSERT INTO stop (stop_name, latitude, longitude, is_ttmc, provenance) "
                    "VALUES ('Second TTMC', 12.9, 77.5, 1, 'synthetic')")


def test_one_route_per_bus_per_day(cur):
    allocate(cur, D1, 1, 1)
    fails(cur, DUP, "INSERT INTO daily_allocation (cal_date, bus_id, route_id, source) VALUES (%s, 1, 2, 'MANUAL')",
          (D1,))


def test_one_approved_recommendation_per_date(cur):
    cur.execute("INSERT INTO allocation_recommendation (target_date, status, reviewed_by, reviewed_at) "
                "VALUES (%s, 'APPROVED', 1, NOW())", (D1,))
    fails(cur, DUP, "INSERT INTO allocation_recommendation (target_date, status, reviewed_by, reviewed_at) "
                    "VALUES (%s, 'APPROVED', 1, NOW())", (D1,))
    # but several rejected / pending ones are fine
    for s in ("REJECTED", "REJECTED"):
        cur.execute("INSERT INTO allocation_recommendation (target_date, status, reviewed_by, reviewed_at) "
                    "VALUES (%s, %s, 1, NOW())", (D1, s))


def test_bus_once_per_recommendation(cur):
    cur.execute("INSERT INTO allocation_recommendation (target_date) VALUES (%s)", (D1,))
    rec = cur.lastrowid
    cur.execute("INSERT INTO recommendation_line VALUES (%s, 1, 1, 0)", (rec,))
    fails(cur, DUP, "INSERT INTO recommendation_line VALUES (%s, 1, 2, 0)", (rec,))


# ---------------------------------------------------------------- FOREIGN KEYS
def test_allocation_requires_known_route_and_date(cur):
    with pytest.raises(mysql.connector.Error):
        allocate(cur, D1, 1, 99)
    with pytest.raises(mysql.connector.Error):
        allocate(cur, "2027-01-01", 1, 1)


def test_trip_must_match_allocation(cur):
    """Composite FK trip(cal_date,bus_id,route_id) -> daily_allocation."""
    allocate(cur, D1, 1, 1)
    with pytest.raises(mysql.connector.Error) as e:
        add_trip(cur, D1, 1, 2)          # bus 1 is on route 1, not route 2
    assert e.value.errno == FK_CHILD
    with pytest.raises(mysql.connector.Error) as e:
        add_trip(cur, D1, 2, 1)          # bus 2 not allocated at all
    assert e.value.errno == FK_CHILD


def test_operated_allocation_cannot_be_removed(cur):
    allocate(cur, D1, 1, 1)
    add_trip(cur, D1, 1, 1)
    fails(cur, FK_PARENT, "DELETE FROM daily_allocation WHERE cal_date=%s AND bus_id=1", (D1,))


def test_route_delete_cascades_to_pattern_only_when_unused(cur):
    cur.execute("INSERT INTO route (route_id, route_no, service_type, origin_stop_id, destination_stop_id, "
                "distance_km, round_trip_min, provenance) VALUES (9, 'TMP', 'ORDINARY', 1, 2, 5, 30, 'synthetic')")
    cur.execute("INSERT INTO route_stop VALUES (9, 'FROM_TTMC', 1, 1, 0, 0)")
    cur.execute("DELETE FROM route WHERE route_id = 9")
    cur.execute("SELECT COUNT(*) n FROM route_stop WHERE route_id = 9")
    assert cur.fetchone()["n"] == 0
    allocate(cur, D1, 1, 1)
    fails(cur, FK_PARENT, "DELETE FROM route WHERE route_id = 1")


def test_ticket_summary_requires_trip(cur):
    fails(cur, FK_CHILD, "INSERT INTO trip_ticket_summary VALUES (999, 'REGULAR', 1, 5, 50)")


# ---------------------------------------------------------------- generated columns
def test_calendar_generated_columns(cur):
    cur.execute("SELECT day_of_week, is_weekend FROM calendar_date WHERE cal_date=%s", (D1,))
    assert cur.fetchone() == {"day_of_week": 2, "is_weekend": 0}          # Monday
    cur.execute("SELECT day_of_week, is_weekend FROM calendar_date WHERE cal_date=%s", (D6,))
    assert cur.fetchone() == {"day_of_week": 7, "is_weekend": 1}          # Saturday


def test_seed_hash_constant_is_valid():
    assert BCRYPT.startswith("$2")
