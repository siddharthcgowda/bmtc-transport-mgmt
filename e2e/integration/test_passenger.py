"""Passenger workflows through the running API on the full dataset: routes, stops, timetable,
stop-to-stop search, fares, crowding, complaint submission and tracking (and the admin side of it)."""

from __future__ import annotations


def test_health_and_route_catalogue(anon, sql):
    assert anon.get("/health").json() == {"status": "ok"}
    routes = anon.get("/public/routes").json()["routes"]
    assert len(routes) == 20 == sql("SELECT COUNT(*) AS n FROM route")[0]["n"]
    assert all(r["origin"] == "Banashankari Bus Station" for r in routes)


def test_route_detail_stops_and_timetable(anon, sql):
    r = anon.get("/public/routes/375-D").json()["route"]
    for d in ("FROM_TTMC", "TO_TTMC"):
        seq = [s["stop_sequence"] for s in r["stops"][d]]
        assert seq == list(range(1, len(seq) + 1)), d                  # ordered, no gaps
    assert r["stops"]["FROM_TTMC"][0]["is_ttmc"] and r["stops"]["TO_TTMC"][-1]["is_ttmc"]
    assert anon.get("/public/routes/NOPE").status_code == 404
    tt = anon.get("/public/routes/375-D/timetable?day_type=SUNDAY").json()
    deps = tt["departures"]["FROM_TTMC"]
    assert deps == sorted(deps) and len(deps) > 10
    n = sql("SELECT COUNT(*) AS n FROM timetable t JOIN route r USING (route_id) "
            "WHERE r.route_no = '375-D' AND t.day_type = 'SUNDAY'")[0]["n"]
    assert n == len(deps) + len(tt["departures"]["TO_TTMC"])
    assert anon.get("/public/routes/375-D/timetable?day_type=HOLIDAY").status_code == 422


def test_stop_search_journey_and_fare_agree(anon, sql):
    stops = anon.get("/public/routes/375-D").json()["route"]["stops"]["FROM_TTMC"]
    board, alight = stops[0]["stop_name"], stops[9]["stop_name"]
    assert any(s["stop_name"] == board for s in anon.get("/public/stops", params={"q": board[:6]}).json()["stops"])
    assert anon.get("/public/stops", params={"q": "x"}).status_code == 422

    options = anon.get("/public/search", params={"from": board, "to": alight}).json()["options"]
    opt = next(o for o in options if o["route_no"] == "375-D" and o["direction"] == "FROM_TTMC")
    assert opt["stop_intervals"] == 9

    quote = anon.get("/public/fare", params={"route": "375-D", "direction": "FROM_TTMC",
                                             "board": board, "alight": alight}).json()
    slab = sql("SELECT fare_slab_id, fare_inr FROM fare_slab WHERE %s >= min_intervals "
               "AND (max_intervals IS NULL OR %s <= max_intervals)", (9, 9))[0]
    assert quote["fare"]["fare_inr"] == float(slab["fare_inr"]) == opt["fare_inr"]
    assert quote["fare"]["fare_slab_id"] == slab["fare_slab_id"] and "synthetic" in quote["note"].lower()

    back = anon.get("/public/fare", params={"route": "375-D", "direction": "FROM_TTMC", "board": alight, "alight": board})
    assert back.status_code == 409
    assert back.json()["error"]["message"] == "Destination must come after the boarding stop in this direction"


def test_typical_crowding(anon):
    c = anon.get("/public/routes/V-500CA/crowding").json()
    assert {b["band_code"] for b in c["bands"]} == {"EARLY", "AM_PEAK", "MIDDAY", "PM_PEAK", "LATE"}
    assert all(0 <= b["share_with_standees"] <= 1 for b in c["bands"]) and "synthetic" in c["note"].lower()


def test_complaint_submission_tracking_and_resolution(anon, admin, mongo):
    body = {"kind": "COMPLAINT", "category": "OVERCROWDING", "route_no": "375-D", "bus_registration": "SYN-BUS-0001",
            "incident_date": "2026-11-28", "rating": 2, "description": "E2E: bus was full at Kadirenahalli Cross at 8 am",
            "contact": {"name": "E2E Passenger", "email": "e2e@example.org"}}
    r = anon.post("/public/complaints", json=body)
    assert r.status_code == 201
    code = r.json()["tracking_code"]

    doc = mongo.complaints.find_one({"tracking_code": code})
    assert doc["data_origin"] == "user_submitted" and doc["refs"]["route_no"] == "375-D" and doc["refs"]["bus_id"] == 1

    public = anon.get(f"/public/complaints/{code.lower()}").json()["complaint"]      # codes are case-insensitive
    assert public["status"] == "OPEN" and "description" not in public and "contact" not in public

    listed = admin.get("/admin/complaints", params={"data_origin": "user_submitted", "route_no": "375-D"}).json()
    assert code in [c["tracking_code"] for c in listed["complaints"]]
    full = admin.get(f"/admin/complaints/{code}").json()["complaint"]
    assert full["contact"]["email"] == "e2e@example.org"

    assert admin.patch(f"/admin/complaints/{code}", json={"status": "IN_PROGRESS", "note": "Forwarded to depot"}).status_code == 200
    assert admin.patch(f"/admin/complaints/{code}", json={"status": "RESOLVED"}).status_code == 200
    again = admin.patch(f"/admin/complaints/{code}", json={"status": "OPEN"})
    assert again.status_code == 409 and again.json()["error"]["code"] == "invalid_transition"

    hist = anon.get(f"/public/complaints/{code}").json()["complaint"]["status_history"]
    assert [h["status"] for h in hist] == ["OPEN", "IN_PROGRESS", "RESOLVED"]
    assert mongo.event_logs.count_documents({"event_type": "complaint.status_changed", "payload.tracking_code": code}) == 2


def test_complaint_validation(anon):
    bad_route = anon.post("/public/complaints", json={"category": "DELAY", "description": "late again today", "route_no": "999"})
    assert bad_route.status_code == 422 and bad_route.json()["error"]["message"] == "Unknown route number"
    short = anon.post("/public/complaints", json={"category": "DELAY", "description": "late"})
    assert short.status_code == 422 and short.json()["error"]["details"][0]["field"] == "description"
    assert anon.get("/public/complaints/CMP-00000000-XXXXXX").status_code == 404
