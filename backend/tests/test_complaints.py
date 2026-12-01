"""Complaint submission (public), tracking and the admin workflow (MongoDB)."""

VALID = {"category": "OVERCROWDING", "description": "The 8 am bus was so full that people could not board.",
         "route_no": "R-1", "contact": {"name": "Asha", "email": "asha@example.org"}}


def submit(client, **over):
    return client.post("/api/public/complaints", json={**VALID, **over})


def test_submit_and_track_without_contact_details(client, databases):
    r = submit(client)
    assert r.status_code == 201
    code = r.get_json()["tracking_code"]
    assert code.startswith("CMP-") and len(code) == 19
    t = client.get(f"/api/public/complaints/{code.lower()}").get_json()["complaint"]
    assert t["status"] == "OPEN" and t["refs"] == {"route_no": "R-1"}
    assert "contact" not in t and "description" not in t
    stored = databases["mongo"].complaints.find_one({"tracking_code": code})
    assert stored["refs"]["route_id"] == 1 and stored["data_origin"] == "user_submitted"


def test_submission_validation(client):
    assert submit(client, category="UFO").status_code == 422
    assert submit(client, description="short").status_code == 422
    assert submit(client, contact={"email": "not-an-email"}).status_code == 422
    assert submit(client, unexpected=True).status_code == 422
    assert submit(client, rating=9).status_code == 422


def test_references_are_checked_against_mysql(client):
    r = submit(client, route_no="999")
    assert r.status_code == 422 and r.get_json()["error"]["code"] == "invalid_reference"
    assert submit(client, bus_registration="SYN-BUS-9999").status_code == 422
    assert submit(client, bus_registration="SYN-BUS-0001").status_code == 201


def test_unknown_tracking_code(client):
    assert client.get("/api/public/complaints/CMP-20260101-XXXXXX").status_code == 404


def test_admin_workflow_and_transitions(client, admin):
    code = submit(client).get_json()["tracking_code"]
    listing = admin.get("/api/admin/complaints?status=OPEN&route_no=R-1").get_json()
    assert listing["total"] >= 1 and any(c["tracking_code"] == code for c in listing["complaints"])
    r = admin.patch(f"/api/admin/complaints/{code}", json={"status": "IN_PROGRESS", "note": "Checking schedule"})
    assert r.status_code == 200
    r = admin.patch(f"/api/admin/complaints/{code}", json={"status": "RESOLVED", "note": "Extra bus added"})
    hist = r.get_json()["complaint"]["status_history"]
    assert [h["status"] for h in hist] == ["OPEN", "IN_PROGRESS", "RESOLVED"] and hist[-1]["by_user_id"] == 1
    again = admin.patch(f"/api/admin/complaints/{code}", json={"status": "OPEN"})
    assert again.status_code in (409, 422)
    assert admin.get(f"/api/admin/complaints/{code}").get_json()["complaint"]["contact"]["name"] == "Asha"
    assert client.get(f"/api/public/complaints/{code}").get_json()["complaint"]["status"] == "RESOLVED"


def test_admin_complaint_endpoints_need_login(client):
    assert client.get("/api/admin/complaints").status_code == 401
    assert client.patch("/api/admin/complaints/CMP-20260101-AAAAAA", json={"status": "RESOLVED"}).status_code == 401
