"""Passenger endpoints (no authentication)."""


def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.get_json() == {"status": "ok"}
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_routes_list(client):
    routes = client.get("/api/public/routes").get_json()["routes"]
    assert [r["route_no"] for r in routes] == ["R-1", "R-2", "V-3"]
    assert routes[0]["origin"] == "Banashankari Bus Station" and routes[0]["stops"] == 3


def test_route_detail_has_both_directions(client):
    r = client.get("/api/public/routes/R-2").get_json()["route"]
    assert [s["stop_name"] for s in r["stops"]["FROM_TTMC"]] == ["Banashankari Bus Station", "Stop A", "Stop C", "Stop D"]
    assert [s["stop_name"] for s in r["stops"]["TO_TTMC"]][0] == "Stop D"
    assert r["timetable_summary"]


def test_unknown_route_is_404(client):
    r = client.get("/api/public/routes/NOPE")
    assert r.status_code == 404 and r.get_json()["error"]["code"] == "not_found"


def test_timetable_and_validation(client):
    t = client.get("/api/public/routes/R-1/timetable?day_type=weekday").get_json()
    assert t["departures"]["FROM_TTMC"] == ["06:00:00", "08:00:00", "18:00:00"]
    assert client.get("/api/public/routes/R-1/timetable?day_type=HOLIDAY").status_code == 422


def test_stop_search(client):
    assert client.get("/api/public/stops?q=S").status_code == 422
    names = [s["stop_name"] for s in client.get("/api/public/stops?q=Stop").get_json()["stops"]]
    assert "Stop A" in names


def test_stop_to_stop_search_with_fares(client):
    opts = client.get("/api/public/search?from=Stop A&to=Stop D").get_json()["options"]
    assert [(o["route_no"], o["direction"], o["stop_intervals"], o["fare_inr"]) for o in opts] == [("R-2", "FROM_TTMC", 2, 10.0)]


def test_fare_quote(client):
    q = client.get("/api/public/fare?route=R-2&direction=FROM_TTMC&board=Banashankari Bus Station&alight=Stop D").get_json()
    assert q["fare"]["stop_intervals"] == 3 and q["fare"]["fare_inr"] == 10.0
    bad_order = client.get("/api/public/fare?route=R-2&direction=FROM_TTMC&board=Stop D&alight=Stop A")
    assert bad_order.status_code == 409 and "after the boarding stop" in bad_order.get_json()["error"]["message"]
    assert client.get("/api/public/fare?route=R-2&direction=NORTH&board=A&alight=B").status_code == 422


def test_crowding(client):
    bands = client.get("/api/public/routes/R-1/crowding").get_json()["bands"]
    assert {b["band_code"] for b in bands} >= {"AM_PEAK", "MIDDAY"}
    am = next(b for b in bands if b["band_code"] == "AM_PEAK" and b["direction"] == "FROM_TTMC")
    assert am["level"] in ("often crowded", "sometimes crowded")
