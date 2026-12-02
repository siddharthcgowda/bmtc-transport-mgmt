"""Recommendation workflow: generation never changes allocations; only approval does."""

import pytest


def allocation_snapshot(sql):
    return sql("SELECT cal_date, bus_id, route_id, source FROM daily_allocation ORDER BY cal_date, bus_id")


@pytest.fixture()
def generated(admin):
    r = admin.post("/api/admin/recommendations", json={"target_date": "2026-06-29"})
    assert r.status_code == 201, r.get_json()
    return r.get_json()


def test_generation_never_touches_daily_allocation(admin, sql):
    before = allocation_snapshot(sql)
    r = admin.post("/api/admin/recommendations", json={"target_date": "2026-06-29", "reserve_fraction": 0.1})
    assert r.status_code == 201
    out = r.get_json()
    assert out["solver_status"] == "Optimal/Optimal" and out["totals"]["min_service_shortfall"] == 0
    assert allocation_snapshot(sql) == before                       # nothing applied
    rec = sql("SELECT status, created_by, reserve_fraction FROM allocation_recommendation WHERE recommendation_id = %s",
              (out["recommendation_id"],))[0]
    assert rec["status"] == "PENDING" and rec["created_by"] == 1 and float(rec["reserve_fraction"]) == 0.1


def test_detail_includes_lines_routes_and_explanation(admin, generated):
    d = admin.get(f"/api/admin/recommendations/{generated['recommendation_id']}").get_json()
    assert d["recommendation"]["status"] == "PENDING" and d["recommendation"]["created_by"] == "admin_test"
    assert len(d["routes"]) == 3 and len(d["lines"]) == d["recommendation"]["buses_used"]
    r1 = next(r for r in d["routes"] if r["route_no"] == "R-1")
    assert r1["recommended_buses"] >= r1["current_buses"]           # the busiest route is not starved
    assert d["explanation"]["solver"]["stage1_status"] == "Optimal" and d["explanation"]["what_if"]
    assert d["day_operated"] is False


def test_missing_predictions_are_reported(admin):
    r = admin.post("/api/admin/recommendations", json={"target_date": "2026-06-15"})
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "missing_inputs"
    assert admin.post("/api/admin/recommendations", json={"target_date": "2026-06-29",
                                                           "reserve_fraction": 0.9}).status_code == 422


def test_edit_reject_and_frozen_after_review(admin, generated):
    rid = generated["recommendation_id"]
    assert admin.patch(f"/api/admin/recommendations/{rid}/lines/14", json={"route_id": 2}).status_code == 200
    r = admin.post(f"/api/admin/recommendations/{rid}/reject", json={"note": "Depot constraint"})
    assert r.status_code == 200 and r.get_json()["recommendation"]["status"] == "REJECTED"
    frozen = admin.patch(f"/api/admin/recommendations/{rid}/lines/14", json={"route_id": 1})
    assert frozen.status_code == 409 and "PENDING" in frozen.get_json()["error"]["message"]
    assert admin.post(f"/api/admin/recommendations/{rid}/approve").status_code == 409


def test_approval_applies_lines_in_one_transaction(admin, sql, generated):
    rid = generated["recommendation_id"]
    lines = {r["bus_id"]: r["route_id"] for r in sql(
        "SELECT bus_id, route_id FROM recommendation_line WHERE recommendation_id = %s", (rid,))}
    r = admin.post(f"/api/admin/recommendations/{rid}/approve")
    assert r.status_code == 200 and r.get_json()["recommendation"]["status"] == "APPROVED"
    applied = {r["bus_id"]: r["route_id"] for r in sql(
        "SELECT bus_id, route_id FROM daily_allocation WHERE cal_date = '2026-06-29' AND recommendation_id = %s", (rid,))}
    assert applied == lines
    assert admin.post(f"/api/admin/recommendations/{rid}/approve").status_code == 409     # only once


def test_failed_approval_rolls_back(admin, sql):
    r = admin.post("/api/admin/recommendations", json={"target_date": "2026-06-30"})
    rid = r.get_json()["recommendation_id"]
    bus = sql("SELECT bus_id FROM recommendation_line WHERE recommendation_id = %s ORDER BY bus_id LIMIT 1", (rid,))[0]["bus_id"]
    before = allocation_snapshot(sql)
    admin.post("/api/admin/maintenance", json={"bus_id": bus, "maint_type": "BREAKDOWN",
                                               "start_date": "2026-06-30", "end_date": "2026-06-30"})
    a = admin.post(f"/api/admin/recommendations/{rid}/approve")
    assert a.status_code == 409 and "unavailable" in a.get_json()["error"]["message"]
    assert allocation_snapshot(sql) == before
    assert sql("SELECT status FROM allocation_recommendation WHERE recommendation_id = %s", (rid,))[0]["status"] == "PENDING"


def test_listing_and_filters(admin, generated):
    page = admin.get("/api/admin/recommendations?status=pending&per_page=5").get_json()
    assert page["per_page"] == 5 and all(r["status"] == "PENDING" for r in page["recommendations"])
    assert admin.get("/api/admin/recommendations/99999").status_code == 404
    assert admin.get("/api/admin/recommendations?per_page=1000").status_code == 422


def test_operated_day_cannot_be_approved(admin, sql, generated):
    """A recommendation for a day that has already operated is refused with a clear message."""
    rid = generated["recommendation_id"]
    sql("UPDATE allocation_recommendation SET target_date = '2026-06-10' WHERE recommendation_id = %s", (rid,))
    try:
        before = allocation_snapshot(sql)
        assert admin.get(f"/api/admin/recommendations/{rid}").get_json()["day_operated"] is True
        r = admin.post(f"/api/admin/recommendations/{rid}/approve")
        assert r.status_code == 409 and "already operated on 2026-06-10" in r.get_json()["error"]["message"]
        assert allocation_snapshot(sql) == before
    finally:
        sql("UPDATE allocation_recommendation SET target_date = '2026-06-29' WHERE recommendation_id = %s", (rid,))
