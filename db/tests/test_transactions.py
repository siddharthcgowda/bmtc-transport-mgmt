"""Transactional procedures: approval workflow and bus swap (atomicity / rollback)."""

import mysql.connector
import pytest

from conftest import D1, add_trip, allocate, connect, new_recommendation


def call(cn, proc, args):
    c = cn.cursor()
    c.callproc(proc, args)
    c.close()


def allocation(cur, d=D1):
    cur.execute("SELECT bus_id, route_id, source, recommendation_id FROM daily_allocation "
                "WHERE cal_date=%s ORDER BY bus_id", (d,))
    return [tuple(r.values()) for r in cur.fetchall()]


def status(cur, rec):
    cur.execute("SELECT status, reviewed_by FROM allocation_recommendation WHERE recommendation_id=%s", (rec,))
    return tuple(cur.fetchone().values())


# ---------------------------------------------------------------- approval
def test_approval_replaces_allocation_atomically(cn, cur):
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 2, 1)
    rec = new_recommendation(cur, D1, [(1, 2), (3, 1), (5, 3)])  # bus 2 left in reserve
    call(cn, "sp_approve_recommendation", (rec, 1))
    assert allocation(cur) == [(1, 2, "RECOMMENDATION", rec), (3, 1, "RECOMMENDATION", rec),
                               (5, 3, "RECOMMENDATION", rec)]
    assert status(cur, rec) == ("APPROVED", 1)
    cur.execute("SELECT action, COUNT(*) n, MIN(changed_by) who FROM allocation_history "
                "WHERE changed_by IS NOT NULL GROUP BY action ORDER BY action")
    assert [tuple(r.values()) for r in cur.fetchall()] == [("INSERT", 3, 1), ("DELETE", 2, 1)]


def test_approval_supersedes_other_recommendations(cn, cur):
    first = new_recommendation(cur, D1, [(1, 1)])
    call(cn, "sp_approve_recommendation", (first, 1))
    pending = new_recommendation(cur, D1, [(2, 1)])
    second = new_recommendation(cur, D1, [(1, 2)])
    call(cn, "sp_approve_recommendation", (second, 2))
    assert status(cur, first)[0] == "SUPERSEDED"
    assert status(cur, pending)[0] == "SUPERSEDED"
    assert status(cur, second) == ("APPROVED", 2)
    assert allocation(cur) == [(1, 2, "RECOMMENDATION", second)]


def test_approval_rolls_back_when_a_bus_became_unavailable(cn, cur):
    allocate(cur, D1, 1, 1)
    before = allocation(cur)
    rec = new_recommendation(cur, D1, [(2, 1), (3, 2)])
    # bus 3 breaks down after the recommendation was generated
    cur.execute("INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) "
                "VALUES (3, 'BREAKDOWN', %s, %s)", (D1, D1))
    with pytest.raises(mysql.connector.Error) as e:
        call(cn, "sp_approve_recommendation", (rec, 1))
    assert "unavailable" in e.value.msg
    assert allocation(cur) == before                   # old allocation intact (delete rolled back)
    assert status(cur, rec) == ("PENDING", None)       # status unchanged


def test_approval_rolls_back_when_day_already_operated(cn, cur):
    allocate(cur, D1, 1, 1)
    add_trip(cur, D1, 1, 1)
    rec = new_recommendation(cur, D1, [(2, 1)])
    with pytest.raises(mysql.connector.Error) as e:
        call(cn, "sp_approve_recommendation", (rec, 1))
    assert e.value.errno == 1451                       # FK from trip blocks the delete
    assert allocation(cur) == [(1, 1, "MANUAL", None)]
    assert status(cur, rec)[0] == "PENDING"


@pytest.mark.parametrize("setup,msg", [
    ("approved", "Only PENDING"), ("empty", "no lines"), ("bad_admin", "active ADMIN"), ("missing", "not found")])
def test_approval_preconditions(cn, cur, setup, msg):
    rec = new_recommendation(cur, D1, [] if setup == "empty" else [(1, 1)])
    admin = 1
    if setup == "approved":
        call(cn, "sp_approve_recommendation", (rec, 1))
    if setup == "bad_admin":
        cur.execute("UPDATE app_user SET is_active = 0 WHERE user_id = 2")
        admin = 2
    if setup == "missing":
        rec = 999
    with pytest.raises(mysql.connector.Error) as e:
        call(cn, "sp_approve_recommendation", (rec, admin))
    assert msg in e.value.msg


def test_reject(cn, cur):
    rec = new_recommendation(cur, D1, [(1, 1)])
    call(cn, "sp_reject_recommendation", (rec, 2, "fleet plan changed"))
    cur.execute("SELECT status, reviewed_by, review_note FROM allocation_recommendation")
    assert cur.fetchone() == {"status": "REJECTED", "reviewed_by": 2, "review_note": "fleet plan changed"}
    assert allocation(cur) == []
    with pytest.raises(mysql.connector.Error):
        call(cn, "sp_reject_recommendation", (rec, 2, "again"))


def test_second_session_cannot_approve_superseded_recommendation(mysql_schema, cn, cur):
    """Two sessions approve competing recommendations for the same date (one after
    the other); the second fails because the first approval superseded it, and
    exactly one APPROVED recommendation remains. True interleaving is not simulated."""
    a = new_recommendation(cur, D1, [(1, 1)])
    b = new_recommendation(cur, D1, [(2, 1)])
    s1, s2 = connect(), connect()
    try:
        call(s1, "sp_approve_recommendation", (a, 1))
        with pytest.raises(mysql.connector.Error):
            call(s2, "sp_approve_recommendation", (b, 2))   # b was superseded by a's approval
    finally:
        s1.close()
        s2.close()
    cur.execute("SELECT COUNT(*) n FROM allocation_recommendation WHERE status='APPROVED'")
    assert cur.fetchone()["n"] == 1


# ---------------------------------------------------------------- swap
def test_swap_buses(cn, cur):
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 2, 2)
    call(cn, "sp_swap_buses", (D1, 1, 2, 1))
    assert allocation(cur) == [(1, 2, "MANUAL", None), (2, 1, "MANUAL", None)]


def test_swap_rolls_back_on_incompatible_bus(cn, cur):
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 5, 3)          # Vajra bus on Vajra route
    with pytest.raises(mysql.connector.Error) as e:
        call(cn, "sp_swap_buses", (D1, 1, 5, 1))
    assert "not compatible" in e.value.msg
    assert allocation(cur) == [(1, 1, "MANUAL", None), (5, 3, "MANUAL", None)]   # first UPDATE undone


def test_swap_requires_both_allocated_on_different_routes(cn, cur):
    allocate(cur, D1, 1, 1)
    allocate(cur, D1, 2, 1)
    with pytest.raises(mysql.connector.Error):
        call(cn, "sp_swap_buses", (D1, 1, 3, 1))
    with pytest.raises(mysql.connector.Error):
        call(cn, "sp_swap_buses", (D1, 1, 2, 1))
