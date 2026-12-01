"""Authentication, authorization and CSRF protection."""

from backend.tests.conftest import PASSWORD


def test_admin_endpoints_need_login(client):
    for url in ("/api/admin/dashboard", "/api/admin/recommendations", "/api/admin/complaints", "/api/auth/me",
                "/api/admin/ml/models"):
        r = client.get(url)
        assert r.status_code == 401 and r.get_json()["error"]["code"] == "unauthorized", url


def test_login_sets_httponly_cookie_and_me(client):
    r = client.post("/api/auth/login", json={"username": "admin_test", "password": PASSWORD})
    assert r.status_code == 200 and r.get_json()["user"]["role"] == "ADMIN"
    cookies = r.headers.getlist("Set-Cookie")
    access = next(c for c in cookies if c.startswith("access_token_cookie="))
    assert "HttpOnly" in access and "SameSite=Lax" in access
    assert "password" not in r.get_data(as_text=True)
    assert client.get("/api/auth/me").get_json()["user"]["username"] == "admin_test"


def test_wrong_password_and_unknown_user_look_the_same(client):
    a = client.post("/api/auth/login", json={"username": "admin_test", "password": "wrong"})
    b = client.post("/api/auth/login", json={"username": "nobody", "password": "wrong"})
    assert a.status_code == b.status_code == 401
    assert a.get_json() == b.get_json()


def test_disabled_account_cannot_log_in(client):
    r = client.post("/api/auth/login", json={"username": "disabled_admin", "password": PASSWORD})
    assert r.status_code == 401


def test_login_rate_limit(client):
    for _ in range(3):
        assert client.post("/api/auth/login", json={"username": "ratelimit_user", "password": "x"}).status_code == 401
    r = client.post("/api/auth/login", json={"username": "ratelimit_user", "password": "x"})
    assert r.status_code == 429


def test_login_validation(client):
    assert client.post("/api/auth/login", json={"username": "", "password": "x"}).status_code == 422
    assert client.post("/api/auth/login", data="not json", content_type="text/plain").status_code == 400
    assert client.post("/api/auth/login", json={"username": "a", "password": "b", "extra": 1}).status_code == 422


def test_state_changing_requests_need_csrf_header(admin):
    r = admin.c.post("/api/admin/recommendations", json={"target_date": "2026-06-29"})   # no X-CSRF-TOKEN
    assert r.status_code == 401
    r = admin.c.post("/api/admin/recommendations", json={"target_date": "2026-06-29"},
                     headers={"X-CSRF-TOKEN": "forged"})
    assert r.status_code == 401


def test_logout_clears_session(admin):
    assert admin.post("/api/auth/logout").status_code == 200
    assert admin.get("/api/auth/me").status_code == 401


def test_tampered_token_rejected(client):
    client.set_cookie("access_token_cookie", "eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxIn0.invalid", domain="localhost")
    assert client.get("/api/auth/me").status_code == 401
