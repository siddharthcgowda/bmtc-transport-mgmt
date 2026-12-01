"""Configuration from environment variables (`.env` at the repository root; never committed)."""

from __future__ import annotations

import os
from datetime import timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
PLACEHOLDERS = {"", "replace_with_random_hex", "change_me", "changeme"}


def _env_file() -> dict[str, str]:
    out: dict[str, str] = {}
    p = REPO / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return out


def load(overrides: dict | None = None) -> dict:
    env = {**_env_file(), **os.environ}
    get = env.get
    cfg = {
        "ENV": get("FLASK_ENV", "production"),
        "SECRET_KEY": get("FLASK_SECRET_KEY", ""),
        "JWT_SECRET_KEY": get("JWT_SECRET_KEY", ""),
        # JWT in an HttpOnly cookie, with double-submit CSRF protection for state-changing requests
        "JWT_TOKEN_LOCATION": ["cookies"],
        "JWT_COOKIE_SECURE": get("JWT_COOKIE_SECURE", "false").lower() == "true",
        "JWT_COOKIE_SAMESITE": "Lax",
        "JWT_COOKIE_CSRF_PROTECT": True,
        "JWT_ACCESS_TOKEN_EXPIRES": timedelta(hours=8),
        "JWT_ACCESS_COOKIE_PATH": "/api/",
        "CORS_ORIGINS": [o.strip() for o in get("CORS_ORIGINS", "http://127.0.0.1:5173").split(",") if o.strip()],
        "MAX_CONTENT_LENGTH": 64 * 1024,          # JSON bodies only; no uploads
        "MYSQL": {"host": get("MYSQL_HOST", "127.0.0.1"), "port": int(get("MYSQL_PORT", "3306")),
                  "user": get("MYSQL_USER", "bmtc_app"), "password": get("MYSQL_PASSWORD", ""),
                  "database": get("MYSQL_DATABASE", "bmtc_ttmc")},
        "MONGO": {"host": get("MONGO_HOST", "127.0.0.1"), "port": int(get("MONGO_PORT", "27017")),
                  "username": get("MONGO_INITDB_ROOT_USERNAME", ""), "password": get("MONGO_INITDB_ROOT_PASSWORD", ""),
                  "database": get("MONGO_DATABASE", "bmtc_ttmc")},
        "MYSQL_POOL_SIZE": int(get("MYSQL_POOL_SIZE", "8")),
        "LOGIN_MAX_ATTEMPTS": 5,                  # per username + client address
        "LOGIN_WINDOW_SECONDS": 300,
    }
    if overrides:
        cfg.update(overrides)
    if cfg["ENV"] not in ("development", "testing"):
        for key in ("SECRET_KEY", "JWT_SECRET_KEY"):
            if cfg[key] in PLACEHOLDERS or len(cfg[key]) < 32:
                raise RuntimeError(f"{key} must be set to a random value of at least 32 characters")
    return cfg
