"""Administrator authentication (decision D10).

* Passwords are bcrypt hashes (`app_user.password_hash`); plaintext is never stored or logged.
* A successful login sets a JWT in an HttpOnly, SameSite=Lax cookie, plus a readable CSRF cookie.
  State-changing requests must echo that CSRF value in the `X-CSRF-TOKEN` header.
* Failed logins are rate-limited per username and client address.
* Passengers do not log in; their endpoints are public.
"""

from __future__ import annotations

import threading
import time
from functools import wraps

import bcrypt
from flask import Blueprint, current_app, jsonify, request
from flask_jwt_extended import (JWTManager, create_access_token, get_jwt, get_jwt_identity, set_access_cookies,
                                unset_jwt_cookies, verify_jwt_in_request)

from . import db
from .errors import ApiError
from .schemas import LoginIn, parse

bp = Blueprint("auth", __name__, url_prefix="/api/auth")
jwt = JWTManager()
_attempts: dict[str, list[float]] = {}
_lock = threading.Lock()

# A fixed hash used when the username does not exist, so response time does not reveal valid usernames
_DUMMY_HASH = bcrypt.hashpw(b"not-a-real-password", bcrypt.gensalt(rounds=12))


def hash_password(password: str) -> str:
    return bcrypt.hashpw(password.encode(), bcrypt.gensalt(rounds=12)).decode()


def init(app) -> None:
    jwt.init_app(app)

    @jwt.unauthorized_loader
    def _missing(reason):
        return jsonify({"error": {"code": "unauthorized", "message": "Authentication required"}}), 401

    @jwt.invalid_token_loader
    def _invalid(reason):
        return jsonify({"error": {"code": "unauthorized", "message": "Invalid session"}}), 401

    @jwt.expired_token_loader
    def _expired(header, payload):
        return jsonify({"error": {"code": "session_expired", "message": "Session expired, please log in again"}}), 401


def _rate_limited(key: str) -> bool:
    now = time.time()
    window = current_app.config["LOGIN_WINDOW_SECONDS"]
    with _lock:
        recent = [t for t in _attempts.get(key, []) if now - t < window]
        _attempts[key] = recent
        return len(recent) >= current_app.config["LOGIN_MAX_ATTEMPTS"]


def _record_failure(key: str) -> None:
    with _lock:
        _attempts.setdefault(key, []).append(time.time())


def admin_required(fn):
    """Valid session cookie, CSRF header on mutating requests, and an active ADMIN account."""
    @wraps(fn)
    def wrapper(*args, **kwargs):
        verify_jwt_in_request()
        if get_jwt().get("role") != "ADMIN":
            raise ApiError(403, "forbidden", "Administrator access required")
        user = db.one("SELECT user_id, is_active FROM app_user WHERE user_id = %s", (int(get_jwt_identity()),))
        if not user or not user["is_active"]:
            raise ApiError(403, "forbidden", "Account is disabled")
        return fn(*args, **kwargs)
    return wrapper


def current_user_id() -> int:
    return int(get_jwt_identity())


@bp.post("/login")
def login():
    body = parse(LoginIn, request.get_json(silent=True))
    key = f"{body.username.lower()}|{request.remote_addr}"
    if _rate_limited(key):
        raise ApiError(429, "too_many_attempts", "Too many failed attempts; try again later")
    user = db.one("SELECT user_id, username, password_hash, full_name, role, is_active FROM app_user WHERE username = %s",
                  (body.username,))
    stored = user["password_hash"].encode() if user else _DUMMY_HASH
    ok = bcrypt.checkpw(body.password.encode(), stored) and bool(user) and bool(user["is_active"])
    if not ok:
        _record_failure(key)
        db.log_event("auth.login_failed", "system", payload={"username": body.username[:40]})
        raise ApiError(401, "invalid_credentials", "Invalid username or password")
    with db.transaction() as cur:
        cur.execute("UPDATE app_user SET last_login_at = NOW() WHERE user_id = %s", (user["user_id"],))
    token = create_access_token(identity=str(user["user_id"]), additional_claims={"role": user["role"]})
    resp = jsonify({"user": {"user_id": user["user_id"], "username": user["username"],
                             "full_name": user["full_name"], "role": user["role"]}})
    set_access_cookies(resp, token)
    db.log_event("auth.login", "admin", user["user_id"])
    return resp


@bp.post("/logout")
def logout():
    resp = jsonify({"ok": True})
    unset_jwt_cookies(resp)
    return resp


@bp.get("/me")
@admin_required
def me():
    u = db.one("SELECT user_id, username, full_name, role, last_login_at FROM app_user WHERE user_id = %s",
               (current_user_id(),))
    return jsonify({"user": u})
