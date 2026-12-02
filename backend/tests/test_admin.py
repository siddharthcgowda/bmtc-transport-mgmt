"""Admin operations: dashboard, fleet, allocations, maintenance, demand, policy, ML views."""


def test_dashboard(admin):
    d = admin.get("/api/admin/dashboard?date=2026-06-10").get_json()
    assert d["date"] == "2026-06-10"
    assert sum(f["buses"] for f in d["fleet"]) == 14 and d["demand"]["trips"] > 0
    assert d["most_crowded_routes"][0]["route_no"] == "R-1"
    assert admin.get("/api/admin/dashboard?date=10-06-2026").status_code == 422


def test_fleet_and_allocations(admin):
    fleet = admin.get("/api/admin/fleet?date=2026-06-10").get_json()["buses"]
    assert len(fleet) == 14 and sum(1 for b in fleet if b["allocated_route_no"]) == 10
    a = admin.get("/api/admin/allocations?date=2026-06-10").get_json()
    assert {r["route_no"]: r["buses"] for r in a["by_route"]} == {"R-1": 4, "R-2": 3, "V-3": 3}


def test_manual_allocation_audit_and_swap(admin, sql):
    assert admin.put("/api/admin/allocations/2026-06-30/11", json={"route_id": 2}).status_code == 200
    assert admin.put("/api/admin/allocations/2026-06-30/12", json={"route_id": 1}).status_code == 200
    assert admin.post("/api/admin/allocations/2026-06-30/swap", json={"bus_a": 11, "bus_b": 12}).status_code == 200
    rows = {r["bus_id"]: r["route_id"] for r in sql("SELECT bus_id, route_id FROM daily_allocation WHERE cal_date='2026-06-30'")}
    assert rows == {11: 1, 12: 2}
    hist = admin.get("/api/admin/allocation-history?date=2026-06-30").get_json()["history"]
    assert hist and all(h["changed_by"] == "admin_test" for h in hist)
    assert admin.delete("/api/admin/allocations/2026-06-30/11").status_code == 200
    assert admin.delete("/api/admin/allocations/2026-06-30/12").status_code == 200
    assert admin.delete("/api/admin/allocations/2026-06-30/12").status_code == 404


def test_operated_day_cannot_be_reallocated(admin):
    r = admin.delete("/api/admin/allocations/2026-06-10/1")          # bus 1 has trips that day
    assert r.status_code == 409 and r.get_json()["error"]["code"] == "in_use"
    assert "already operated trips on 2026-06-10" in r.get_json()["error"]["message"]
    moved = admin.put("/api/admin/allocations/2026-06-10/1", json={"route_id": 2})
    assert moved.status_code == 409 and "already operated" in moved.get_json()["error"]["message"]
    swapped = admin.post("/api/admin/allocations/2026-06-10/swap", json={"bus_a": 1, "bus_b": 5})
    assert swapped.status_code == 409 and "already operated" in swapped.get_json()["error"]["message"]
    assert admin.get("/api/admin/allocations?date=2026-06-10").get_json()["day_operated"] is True
    assert admin.get("/api/admin/allocations?date=2026-06-29").get_json()["day_operated"] is False
    assert admin.put("/api/admin/allocations/2026-13-01/1", json={"route_id": 2}).status_code == 422


def test_planning_beyond_the_calendar(admin, sql):
    """Maintenance and manual allocations for days after the generated data extend calendar_date."""
    r = admin.post("/api/admin/maintenance", json={"bus_id": 14, "maint_type": "SCHEDULED",
                                                    "start_date": "2026-07-02", "end_date": "2026-07-04"})
    assert r.status_code == 201, r.get_json()
    days = sql("SELECT cal_date FROM calendar_date WHERE cal_date BETWEEN '2026-07-02' AND '2026-07-04'")
    assert len(days) == 3
    blocked = admin.put("/api/admin/allocations/2026-07-03/14", json={"route_id": 1})
    assert blocked.status_code == 409 and "unavailable" in blocked.get_json()["error"]["message"]
    fresh = admin.get("/api/admin/fleet?date=2026-07-20").get_json()["buses"]       # not in the calendar yet
    assert len(fresh) == 14 and all(b["availability"] == "AVAILABLE" and not b["allocated_route_no"] for b in fresh)
    dash = admin.get("/api/admin/dashboard?date=2026-07-20").get_json()
    assert dash["fleet"] == [{"availability": "AVAILABLE", "buses": 14, "allocated": 0}]
    ok = admin.put("/api/admin/allocations/2026-07-06/13", json={"route_id": 1})
    assert ok.status_code == 200, ok.get_json()
    assert admin.delete("/api/admin/allocations/2026-07-06/13").status_code == 200
    too_long = admin.post("/api/admin/maintenance", json={"bus_id": 14, "maint_type": "SCHEDULED",
                                                           "start_date": "2026-07-01", "end_date": "2027-08-01"})
    assert too_long.status_code == 422


def test_maintenance_blocks_allocation(admin):
    r = admin.post("/api/admin/maintenance", json={"bus_id": 13, "maint_type": "BREAKDOWN",
                                                    "start_date": "2026-06-29", "end_date": "2026-06-29"})
    assert r.status_code == 201
    blocked = admin.put("/api/admin/allocations/2026-06-29/13", json={"route_id": 1})
    assert blocked.status_code == 409 and "unavailable" in blocked.get_json()["error"]["message"]
    bad = admin.post("/api/admin/maintenance", json={"bus_id": 13, "maint_type": "SCHEDULED",
                                                      "start_date": "2026-06-20", "end_date": "2026-06-19"})
    assert bad.status_code == 422


def test_demand_and_overcrowding(admin):
    d = admin.get("/api/admin/demand?from=2026-06-01&to=2026-06-07&route_no=R-1").get_json()["rows"]
    assert len(d) == 7 and all(r["route_no"] == "R-1" for r in d)
    o = admin.get("/api/admin/overcrowding?from=2026-06-01&to=2026-06-28").get_json()
    assert o["routes"][0]["route_no"] == "R-1"
    assert admin.get("/api/admin/demand?from=2026-06-10&to=2026-06-01").status_code == 422


def test_policy_and_fare_updates(admin, client):
    assert admin.patch("/api/admin/policy/ORDINARY", json={"max_headway_min": 45}).status_code == 200
    p = admin.get("/api/admin/policy").get_json()
    assert next(s for s in p["service_policy"] if s["service_type"] == "ORDINARY")["max_headway_min"] == 45
    assert admin.patch("/api/admin/policy/ORDINARY", json={"max_headway_min": 0}).status_code == 422
    assert admin.patch("/api/admin/policy/NOPE", json={"max_headway_min": 30}).status_code == 404
    assert admin.patch("/api/admin/policy/ORDINARY", json={"max_headway_min": 60}).status_code == 200
    assert admin.patch("/api/admin/fare-slabs/1", json={"fare_inr": 12}).status_code == 200
    q = client.get("/api/public/fare?route=R-1&direction=FROM_TTMC&board=Banashankari Bus Station&alight=Stop B")
    assert q.get_json()["fare"]["fare_inr"] == 12.0
    assert admin.patch("/api/admin/fare-slabs/1", json={"fare_inr": 10}).status_code == 200


def test_bus_lifecycle(admin):
    assert admin.patch("/api/admin/buses/14", json={"lifecycle": "RETIRED"}).status_code == 200
    blocked = admin.put("/api/admin/allocations/2026-06-30/14", json={"route_id": 1})
    assert blocked.status_code == 409 and "retired" in blocked.get_json()["error"]["message"]
    assert admin.patch("/api/admin/buses/14", json={"lifecycle": "ACTIVE"}).status_code == 200
    assert admin.patch("/api/admin/buses/999", json={"lifecycle": "ACTIVE"}).status_code == 404


def test_ml_views(admin):
    m = admin.get("/api/admin/ml/models").get_json()
    assert m["deployed_model_version_id"] == 1 and m["models"][0]["algorithm"] == "RandomForestRegressor"
    run = admin.get("/api/admin/ml/runs/latest").get_json()["run"]
    assert run["model_version_id"] == 1 and run["features"] == ["lag_7"]
    f = admin.get("/api/admin/ml/forecasts?date=2026-06-29").get_json()
    assert len(f["forecasts"]) == 3 and f["forecasts"][0]["lower_bound"] < f["forecasts"][0]["predicted_demand"]


def test_events_are_logged(admin, databases):
    admin.patch("/api/admin/policy/VAJRA", json={"max_headway_min": 90})
    assert databases["mongo"].event_logs.find_one({"event_type": "policy.updated"})
