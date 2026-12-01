"""The configured synthetic defaults (05_synthetic_defaults.sql) and their consistent use."""

from decimal import Decimal

from conftest import DEFAULTS, D1, add_trip, allocate


def test_single_common_bus_type_with_approved_capacities(mysql_schema):
    """Exactly one bus type is configured, with seating 40 < rated 60 < crush 80, labelled synthetic."""
    types = DEFAULTS["bus_type"]
    assert len(types) == 1
    bt = types[0]
    assert (bt["seating_capacity"], bt["rated_capacity"], bt["crush_capacity"]) == (40, 60, 80)
    assert bt["provenance"] == "synthetic"
    assert "synthetic" in bt["model_name"].lower()


def test_fare_slabs_are_synthetic_contiguous_and_open_ended(mysql_schema):
    slabs = sorted(DEFAULTS["fare_slab"], key=lambda s: s["min_intervals"])
    assert all(s["provenance"] == "synthetic" for s in slabs)
    assert slabs[0]["min_intervals"] == 1
    for prev, nxt in zip(slabs, slabs[1:]):
        assert nxt["min_intervals"] == prev["max_intervals"] + 1          # no gaps
        assert nxt["fare_inr"] > prev["fare_inr"]                         # longer -> dearer
    assert slabs[-1]["max_intervals"] is None                             # every journey covered
    assert [s["fare_inr"] for s in slabs] == [Decimal(x) for x in ("10", "15", "20", "25", "30", "35")]


def test_optimizer_input_uses_configured_capacities(cn):
    c = cn.cursor(dictionary=True)
    c.callproc("sp_available_buses", (D1,))
    rows = [r for res in c.stored_results() for r in res.fetchall()]
    c.close()
    common = [r for r in rows if r["bus_type_id"] == 1]
    assert common and all((r["seating_capacity"], r["rated_capacity"], r["crush_capacity"]) == (40, 60, 80)
                          for r in common)


def test_standing_view_uses_seating_not_rated_or_crush(cur):
    allocate(cur, D1, 1, 1)
    add_trip(cur, D1, 1, 1, boarded=120, onboard=70)
    cur.execute("SELECT seating_capacity, crush_capacity, standing_passengers FROM v_trip_load")
    assert cur.fetchone() == {"seating_capacity": 40, "crush_capacity": 80, "standing_passengers": 30}


def test_capacity_change_flows_to_view_and_optimizer_input(cn, cur):
    allocate(cur, D1, 1, 1)
    add_trip(cur, D1, 1, 1, boarded=120, onboard=70)
    cur.execute("UPDATE bus_type SET seating_capacity = 50, rated_capacity = 70, crush_capacity = 90 "
                "WHERE bus_type_id = 1")
    cur.execute("SELECT standing_passengers FROM v_trip_load")
    assert cur.fetchone()["standing_passengers"] == 20
    c = cn.cursor(dictionary=True)
    c.callproc("sp_available_buses", (D1,))
    seats = {r["seating_capacity"] for res in c.stored_results() for r in res.fetchall() if r["bus_type_id"] == 1}
    c.close()
    assert seats == {50}
