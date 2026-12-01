"""Stop-count fare model (decision D14).

Route R-7 in the test baseline (stop ids in brackets):
    FROM_TTMC : 1 TTMC(1) -> 2 A(2) -> 3 B(3) -> 4 C(4) -> 5 D(5) -> 6 E(6) -> 7 F(7)
    TO_TTMC   : 1 F(7)    -> 2 E(6) -> 3 D(5) -> 4 C(4) -> 5 B(3) -> 6 A(2) -> 7 TTMC(1)
Default synthetic slabs (05_synthetic_defaults.sql):
    1-3 -> 10, 4-7 -> 15, 8-12 -> 20, 13-18 -> 25, 19-25 -> 30, 26+ -> 35
"""

from decimal import Decimal

import mysql.connector
import pytest

R7 = 4
SIGNAL = 1644


def scalar(cur, sql, params=()):
    cur.execute(sql, params)
    return next(iter(cur.fetchone().values()))


def intervals(cur, direction, board, alight):
    return scalar(cur, "SELECT fn_stop_intervals(%s, %s, %s, %s) v", (R7, direction, board, alight))


def fare(cur, direction, board, alight):
    return scalar(cur, "SELECT fn_journey_fare(%s, %s, %s, %s) v", (R7, direction, board, alight))


# ---------------------------------------------------------------- the user's worked example
def test_example_from_requirements(cur):
    """Stop 2->5 and Stop 4->7 are both 3 intervals (same fare); Stop 1->7 is 6 (higher slab)."""
    assert intervals(cur, "FROM_TTMC", 2, 5) == 3
    assert intervals(cur, "FROM_TTMC", 4, 7) == 3
    assert intervals(cur, "FROM_TTMC", 1, 7) == 6
    assert fare(cur, "FROM_TTMC", 2, 5) == fare(cur, "FROM_TTMC", 4, 7) == Decimal("10.00")
    assert fare(cur, "FROM_TTMC", 1, 7) == Decimal("15.00")


def test_boarding_stop_matters_not_destination_position(cur):
    """Same destination, different boarding stops -> different interval counts."""
    assert intervals(cur, "FROM_TTMC", 1, 7) == 6
    assert intervals(cur, "FROM_TTMC", 3, 7) == 4
    assert intervals(cur, "FROM_TTMC", 6, 7) == 1
    assert fare(cur, "FROM_TTMC", 6, 7) == Decimal("10.00")


@pytest.mark.parametrize("board,alight", [(1, 4), (2, 5), (3, 6), (4, 7)])
def test_equal_intervals_equal_fare_anywhere_on_route(cur, board, alight):
    assert intervals(cur, "FROM_TTMC", board, alight) == 3
    assert fare(cur, "FROM_TTMC", board, alight) == Decimal("10.00")


# ---------------------------------------------------------------- reverse direction
def test_reverse_direction_uses_its_own_sequence(cur):
    # TO_TTMC: F(7) is sequence 1, C(4) is sequence 4 -> 3 intervals
    assert intervals(cur, "TO_TTMC", 7, 4) == 3
    assert fare(cur, "TO_TTMC", 7, 4) == Decimal("10.00")
    # D(5) seq 3 -> TTMC(1) seq 7 -> 4 intervals -> second slab
    assert intervals(cur, "TO_TTMC", 5, 1) == 4
    assert fare(cur, "TO_TTMC", 5, 1) == Decimal("15.00")
    # symmetric journeys cost the same in both directions
    assert fare(cur, "FROM_TTMC", 2, 5) == fare(cur, "TO_TTMC", 5, 2)


# ---------------------------------------------------------------- invalid journeys
@pytest.mark.parametrize("direction,board,alight,msg", [
    ("FROM_TTMC", 5, 2, "after the boarding stop"),     # destination precedes boarding stop
    ("TO_TTMC", 2, 5, "after the boarding stop"),       # valid outbound pair, wrong direction
    ("FROM_TTMC", 4, 4, "after the boarding stop"),     # same stop
    ("FROM_TTMC", 99, 5, "Boarding stop is not on"),    # unknown boarding stop
    ("FROM_TTMC", 2, 99, "Destination stop is not on"),
])
def test_invalid_journeys_rejected(cur, direction, board, alight, msg):
    with pytest.raises(mysql.connector.Error) as e:
        fare(cur, direction, board, alight)
    assert e.value.errno == SIGNAL and msg in e.value.msg


def test_stops_must_be_on_the_same_route(cur):
    """Stop D (5) is on R-7 but not on R-2."""
    with pytest.raises(mysql.connector.Error) as e:
        scalar(cur, "SELECT fn_journey_fare(2, 'FROM_TTMC', 1, 5) v")
    assert "Destination stop is not on" in e.value.msg


def test_stop_appears_once_per_pattern(cur):
    with pytest.raises(mysql.connector.Error) as e:
        cur.execute("INSERT INTO route_stop (route_id, direction, stop_sequence, stop_id, distance_from_origin_km) "
                    "VALUES (%s, 'FROM_TTMC', 8, 3, 20)", (R7,))
    assert e.value.errno == 1062


# ---------------------------------------------------------------- slab table
@pytest.mark.parametrize("n,slab,amount", [(1, 1, "10.00"), (3, 1, "10.00"), (4, 2, "15.00"), (7, 2, "15.00"),
                                           (8, 3, "20.00"), (25, 5, "30.00"), (26, 6, "35.00"), (200, 6, "35.00")])
def test_slab_boundaries(cur, n, slab, amount):
    assert scalar(cur, "SELECT fn_fare_slab_for(%s) v", (n,)) == slab
    assert scalar(cur, "SELECT fare_inr v FROM fare_slab WHERE fare_slab_id = %s", (slab,)) == Decimal(amount)


@pytest.mark.parametrize("sql", [
    "INSERT INTO fare_slab VALUES (9, 5, 9, 99, 'synthetic')",       # overlaps 4-7 and 8-12
    "INSERT INTO fare_slab VALUES (9, 40, NULL, 99, 'synthetic')",   # overlaps open-ended 26+
    "UPDATE fare_slab SET max_intervals = 9 WHERE fare_slab_id = 2",  # grows into slab 3
])
def test_overlapping_slabs_rejected(cur, sql):
    with pytest.raises(mysql.connector.Error) as e:
        cur.execute(sql)
    assert "overlaps" in e.value.msg


@pytest.mark.parametrize("sql", [
    "INSERT INTO fare_slab VALUES (9, 0, 0, 5, 'synthetic')",        # intervals start at 1
    "INSERT INTO fare_slab VALUES (9, 50, 40, 5, 'synthetic')",      # max < min
])
def test_slab_check_constraints(cur, sql):
    cur.execute("DELETE FROM fare_slab WHERE fare_slab_id = 6")     # free the upper range
    with pytest.raises(mysql.connector.Error) as e:
        cur.execute(sql)
    assert e.value.errno == 3819


def test_uncovered_interval_count_rejected(cur):
    cur.execute("DELETE FROM fare_slab WHERE fare_slab_id = 6")
    with pytest.raises(mysql.connector.Error) as e:
        scalar(cur, "SELECT fn_fare_slab_for(30) v")
    assert "No fare slab" in e.value.msg


def test_fares_configurable_in_one_place(cur):
    cur.execute("UPDATE fare_slab SET fare_inr = 12 WHERE fare_slab_id = 1")
    assert fare(cur, "FROM_TTMC", 2, 5) == Decimal("12.00")
    assert fare(cur, "TO_TTMC", 7, 4) == Decimal("12.00")


# ---------------------------------------------------------------- passenger quote procedure
def quote(cn, *args):
    c = cn.cursor(dictionary=True)
    c.callproc("sp_quote_fare", args)
    rows = [r for res in c.stored_results() for r in res.fetchall()]
    c.close()
    return rows


def test_quote_by_route_and_stop_names(cn):
    [q] = quote(cn, "R-7", "FROM_TTMC", "Stop A", "Stop D")
    assert (q["stop_intervals"], q["fare_slab_id"], q["fare_inr"]) == (3, 1, Decimal("10.00"))
    [q] = quote(cn, "R-7", "TO_TTMC", "Stop F", "Banashankari Bus Station")
    assert (q["stop_intervals"], q["fare_inr"]) == (6, Decimal("15.00"))


@pytest.mark.parametrize("args,msg", [
    (("R-7", "FROM_TTMC", "Stop D", "Stop A"), "after the boarding stop"),
    (("NOPE", "FROM_TTMC", "Stop A", "Stop D"), "Unknown route"),
    (("R-2", "FROM_TTMC", "Stop A", "Stop D"), "Boarding stop is not on"),
])
def test_quote_rejects_invalid_requests(cn, args, msg):
    with pytest.raises(mysql.connector.Error) as e:
        quote(cn, *args)
    assert msg in e.value.msg


# ---------------------------------------------------------------- ticket aggregates
def test_ticket_summary_references_fare_slab(cur):
    from conftest import D1, add_trip, allocate
    allocate(cur, D1, 1, 1)
    t = add_trip(cur, D1, 1, 1, boarded=5, onboard=5)
    cur.execute("INSERT INTO trip_ticket_summary VALUES (%s, 'REGULAR', 2, 5, 75)", (t,))
    with pytest.raises(mysql.connector.Error) as e:
        cur.execute("INSERT INTO trip_ticket_summary VALUES (%s, 'SHAKTI', 99, 1, 0)", (t,))
    assert e.value.errno == 1452
