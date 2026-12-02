"""Administrator workflows across API, MySQL, MongoDB, the ML pipeline and the optimizer.

Central property: the official allocation (`daily_allocation`) changes **only** when an admin
approves a recommendation (or edits the allocation manually). Forecasting, generating, editing
and rejecting recommendations never touch it.
"""

from __future__ import annotations

import pytest

PLAN_DAY = "2026-12-01"          # first day after the generated data: forecastable and approvable
PAST_DAY = "2026-11-20"          # already operated: recommendations can be compared, never applied


# ---------------------------------------------------------------- authentication
def test_admin_endpoints_require_a_session(anon):
    r = anon.get("/admin/dashboard")
    assert r.status_code == 401 and r.json()["error"]["message"] == "Authentication required"
    bad = anon.login(password="definitely-wrong")
    assert bad.status_code == 401 and bad.json()["error"]["message"] == "Invalid username or password"


def test_login_session_csrf_and_logout(anon):
    assert anon.login().status_code == 200
    assert anon.get("/auth/me").json()["user"]["username"] == "e2e_admin"
    assert anon.s.cookies.get("access_token_cookie") and anon.s.cookies.get("csrf_access_token")
    no_csrf = anon.post("/admin/recommendations/1/reject", json={}, csrf=False)
    assert no_csrf.status_code == 401                                  # double-submit CSRF enforced
    assert anon.post("/auth/logout").status_code == 200
    assert anon.get("/auth/me").status_code == 401


def test_dashboard_matches_the_database(admin, sql):
    d = admin.get("/admin/dashboard", params={"date": "2026-11-30"}).json()
    totals = sql("SELECT SUM(total_boarded) AS p, SUM(standee_trips) AS s FROM daily_route_demand WHERE cal_date = '2026-11-30'")[0]
    assert d["demand"]["passengers"] == float(totals["p"]) and d["demand"]["standee_trips"] == float(totals["s"])
    assert sum(f["buses"] for f in d["fleet"]) == sql("SELECT COUNT(*) AS n FROM bus WHERE lifecycle = 'ACTIVE'")[0]["n"]
    assert len(d["most_crowded_routes"]) == 5
    latest = sql("SELECT MAX(cal_date) AS d FROM daily_allocation")[0]["d"]
    assert admin.get("/admin/dashboard").json()["date"] == str(latest)       # default: latest allocated day


# ---------------------------------------------------------------- demand prediction
def test_ml_models_and_forecast_vs_actuals(admin, sql):
    models = admin.get("/admin/ml/models").json()
    deployed = models["deployed_model_version_id"]
    assert deployed in [m["model_version_id"] for m in models["models"]]
    run = admin.get("/admin/ml/runs/latest").json()["run"]
    assert run["model_version_id"] == deployed and run["features"]
    past = admin.get("/admin/ml/forecasts", params={"date": "2026-11-15"}).json()["forecasts"]
    assert len(past) == 20 and all(f["actual"] is not None for f in past)          # test month: actuals observed


def test_forecast_is_one_day_ahead_and_never_touches_allocations(admin, sql, allocation_state):
    before = allocation_state()
    r = admin.post("/admin/ml/forecasts", json={"target_date": PLAN_DAY})
    assert r.status_code == 201 and len(r.json()["forecasts"]) == 20
    deployed = admin.get("/admin/ml/models").json()["deployed_model_version_id"]
    n = sql("SELECT COUNT(*) AS n FROM demand_prediction WHERE cal_date = %s AND model_version_id = %s", (PLAN_DAY, deployed))
    assert n[0]["n"] == 20
    too_far = admin.post("/admin/ml/forecasts", json={"target_date": "2026-12-02"})
    assert too_far.status_code == 409 and "one day ahead" in too_far.json()["error"]["message"]
    assert allocation_state() == before


# ---------------------------------------------------------------- recommendations
def generate(admin, day=PLAN_DAY, **extra):
    r = admin.post("/admin/recommendations", json={"target_date": day, **extra})
    assert r.status_code == 201, r.text
    return r.json()["recommendation_id"]


def lines_of(sql, rid):
    return {r["bus_id"]: r["route_id"] for r in sql(
        "SELECT bus_id, route_id FROM recommendation_line WHERE recommendation_id = %s", (rid,))}


def test_generation_with_forecast_stores_pending_and_explanation_only(admin, sql, mongo, allocation_state):
    before = allocation_state()
    rid = generate(admin, forecast=True)
    assert allocation_state() == before                                 # nothing applied
    rec = sql("SELECT status, mongo_run_id, buses_used FROM allocation_recommendation WHERE recommendation_id = %s", (rid,))[0]
    assert rec["status"] == "PENDING" and rec["buses_used"] == len(lines_of(sql, rid))
    assert mongo.optimization_runs.count_documents({"run_id": rec["mongo_run_id"]}) == 1
    d = admin.get(f"/admin/recommendations/{rid}").json()
    assert d["day_operated"] is False and len(d["routes"]) == 20
    assert d["explanation"]["totals"]["min_service_shortfall"] == 0
    assert sum(r["recommended_buses"] for r in d["routes"]) == len(d["lines"])
    assert all(r["recommended_buses"] >= r["min_service_buses"] for r in d["routes"])


def test_edit_and_reject_leave_the_allocation_alone(admin, sql, allocation_state):
    rid = generate(admin)
    before = allocation_state()
    lines = lines_of(sql, rid)
    bus, route = next(iter(lines.items()))
    other_route = 2 if route != 2 else 3
    assert admin.patch(f"/admin/recommendations/{rid}/lines/{bus}", json={"route_id": other_route}).status_code == 200
    row = sql("SELECT route_id, is_admin_edit FROM recommendation_line WHERE recommendation_id = %s AND bus_id = %s", (rid, bus))[0]
    assert row["route_id"] == other_route and row["is_admin_edit"] == 1
    bad = admin.patch(f"/admin/recommendations/{rid}/lines/{bus}", json={"route_id": 999})
    assert bad.status_code == 409 and "not compatible" in bad.json()["error"]["message"]
    assert admin.delete(f"/admin/recommendations/{rid}/lines/{bus}").status_code == 200
    assert bus not in lines_of(sql, rid)
    r = admin.post(f"/admin/recommendations/{rid}/reject", json={"note": "e2e: depot constraint"})
    assert r.status_code == 200 and r.json()["recommendation"]["status"] == "REJECTED"
    assert r.json()["recommendation"]["review_note"] == "e2e: depot constraint"
    frozen = admin.patch(f"/admin/recommendations/{rid}/lines/{bus}", json={"route_id": route})
    assert frozen.status_code == 409 and "PENDING" in frozen.json()["error"]["message"]
    assert allocation_state() == before


def test_breakdown_after_generation_blocks_approval_until_fixed(admin, sql, allocation_state):
    rid = generate(admin)
    bus = min(lines_of(sql, rid))
    m = admin.post("/admin/maintenance", json={"bus_id": bus, "maint_type": "BREAKDOWN",
                                               "start_date": PLAN_DAY, "end_date": PLAN_DAY, "notes": "e2e breakdown"})
    assert m.status_code == 201
    before = allocation_state()
    r = admin.post(f"/admin/recommendations/{rid}/approve")
    assert r.status_code == 409 and r.json()["error"]["message"] == f"Bus {bus} is unavailable on {PLAN_DAY} (BREAKDOWN)"
    assert allocation_state() == before                                 # full rollback
    assert sql("SELECT status FROM allocation_recommendation WHERE recommendation_id = %s", (rid,))[0]["status"] == "PENDING"
    # the admin takes the broken bus out and approves
    assert admin.delete(f"/admin/recommendations/{rid}/lines/{bus}").status_code == 200
    ok = admin.post(f"/admin/recommendations/{rid}/approve")
    assert ok.status_code == 200, ok.text
    assert bus not in {r["bus_id"] for r in sql("SELECT bus_id FROM daily_allocation WHERE cal_date = %s", (PLAN_DAY,))}


def test_approval_replaces_exactly_that_day(admin, sql):
    other_days = lambda: sql("SELECT COUNT(*) AS n, SUM(CRC32(CONCAT_WS(',', cal_date, bus_id, route_id))) AS h "  # noqa: E731
                             "FROM daily_allocation WHERE cal_date <> %s", (PLAN_DAY,))[0]
    rid = generate(admin)
    competing = generate(admin)                                          # a second proposal for the same day
    bus = max(lines_of(sql, rid))
    assert admin.patch(f"/admin/recommendations/{rid}/lines/{bus}", json={"route_id": 1}).status_code == 200
    expected = lines_of(sql, rid)
    rest_before = other_days()
    last_history = sql("SELECT COALESCE(MAX(history_id), 0) AS m FROM allocation_history")[0]["m"]

    r = admin.post(f"/admin/recommendations/{rid}/approve")
    assert r.status_code == 200 and r.json()["recommendation"]["status"] == "APPROVED"
    applied = sql("SELECT bus_id, route_id, source, recommendation_id, assigned_by FROM daily_allocation WHERE cal_date = %s",
                  (PLAN_DAY,))
    assert {a["bus_id"]: a["route_id"] for a in applied} == expected
    uid = sql("SELECT user_id FROM app_user WHERE username = 'e2e_admin'")[0]["user_id"]
    assert all(a["source"] == "RECOMMENDATION" and a["recommendation_id"] == rid and a["assigned_by"] == uid for a in applied)
    assert other_days() == rest_before                                   # no other day touched
    new_hist = sql("SELECT cal_date, changed_by, source FROM allocation_history WHERE history_id > %s", (last_history,))
    assert len(new_hist) >= len(expected)                                # previous rows deleted + new rows inserted
    assert all(str(h["cal_date"]) == PLAN_DAY and h["changed_by"] == uid for h in new_hist)
    assert sql("SELECT status FROM allocation_recommendation WHERE recommendation_id = %s", (competing,))[0]["status"] == "SUPERSEDED"
    assert admin.post(f"/admin/recommendations/{rid}/approve").status_code == 409        # only once
    assert admin.get("/admin/allocations", params={"date": PLAN_DAY}).json()["day_operated"] is False


def test_operated_day_can_be_compared_but_not_applied(admin, sql, allocation_state):
    rid = generate(admin, day=PAST_DAY, reserve_fraction=0.1)
    d = admin.get(f"/admin/recommendations/{rid}").json()
    assert d["day_operated"] is True
    before = allocation_state()
    r = admin.post(f"/admin/recommendations/{rid}/approve")
    assert r.status_code == 409
    assert r.json()["error"]["message"] == f"Trips have already operated on {PAST_DAY}; its allocation can no longer be replaced"
    some_bus = sql("SELECT bus_id FROM daily_allocation WHERE cal_date = %s LIMIT 1", (PAST_DAY,))[0]["bus_id"]
    assert "already operated" in admin.delete(f"/admin/allocations/{PAST_DAY}/{some_bus}").json()["error"]["message"]
    assert allocation_state() == before
    assert admin.post(f"/admin/recommendations/{rid}/reject", json={}).status_code == 200


# ---------------------------------------------------------------- manual allocation and maintenance
def test_manual_changes_are_audited_and_checked(admin, sql):
    day = "2026-12-03"                                                   # beyond the generated calendar
    buses = [b["bus_id"] for b in admin.get("/admin/fleet", params={"date": "2026-11-30"}).json()["buses"]
             if b["availability"] == "AVAILABLE"][:2]
    for b in buses:
        r = admin.put(f"/admin/allocations/{day}/{b}", json={"route_id": 1 if b == buses[0] else 2})
        assert r.status_code == 200, r.text
    assert admin.post(f"/admin/allocations/{day}/swap", json={"bus_a": buses[0], "bus_b": buses[1]}).status_code == 200
    rows = {r["bus_id"]: r["route_id"] for r in sql("SELECT bus_id, route_id FROM daily_allocation WHERE cal_date = %s", (day,))}
    assert rows == {buses[0]: 2, buses[1]: 1}
    hist = admin.get("/admin/allocation-history", params={"date": day}).json()["history"]
    assert len(hist) >= 4 and all(h["changed_by"] == "e2e_admin" for h in hist)
    m = admin.post("/admin/maintenance", json={"bus_id": buses[0], "maint_type": "SCHEDULED", "start_date": day, "end_date": day})
    assert m.status_code == 201 and m.json()["allocation_conflicts"][0]["bus_id"] == buses[0]
    blocked = admin.put(f"/admin/allocations/{day}/{buses[0]}", json={"route_id": 3})
    assert blocked.status_code == 409 and "unavailable" in blocked.json()["error"]["message"]
    for b in buses:
        assert admin.delete(f"/admin/allocations/{day}/{b}").status_code == 200


@pytest.mark.parametrize("service", ["ORDINARY"])
def test_policy_change_moves_minimum_service(admin, service):
    pol = admin.get("/admin/policy").json()
    old = next(p for p in pol["service_policy"] if p["service_type"] == service)["max_headway_min"]
    before = {m["route_no"]: m["min_buses"] for m in pol["min_service"] if m["service_type"] == service}
    try:
        assert admin.patch(f"/admin/policy/{service}", json={"max_headway_min": old // 2}).status_code == 200
        after = {m["route_no"]: m["min_buses"] for m in admin.get("/admin/policy").json()["min_service"] if m["service_type"] == service}
        assert all(after[r] >= before[r] for r in before) and any(after[r] > before[r] for r in before)
    finally:
        admin.patch(f"/admin/policy/{service}", json={"max_headway_min": old})
