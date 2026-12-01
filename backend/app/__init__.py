"""Flask application factory (Milestone 5).

    flask --app backend.app run --port 5000          # development server, from the repository root
"""

from __future__ import annotations

import sys
from datetime import date, datetime
from decimal import Decimal

from flask import Flask, jsonify
from flask.json.provider import DefaultJSONProvider
from flask_cors import CORS

from . import auth, config, db, errors

# The ML and optimizer packages live beside the backend (Milestones 3 and 4)
for _pkg in ("ml", "optim", "datagen"):
    _p = str(config.REPO / _pkg)
    if _p not in sys.path:
        sys.path.append(_p)


class JSONProvider(DefaultJSONProvider):
    """ISO-8601 dates and plain numbers in every response."""
    sort_keys = False

    @staticmethod
    def default(o):
        if isinstance(o, (datetime, date)):
            return o.isoformat()
        if isinstance(o, Decimal):
            return float(o)
        return DefaultJSONProvider.default(o)


def create_app(overrides: dict | None = None) -> Flask:
    app = Flask(__name__)
    app.json_provider_class = JSONProvider
    app.json = JSONProvider(app)
    app.config.update(config.load(overrides))
    CORS(app, resources={r"/api/*": {"origins": app.config["CORS_ORIGINS"]}}, supports_credentials=True)
    errors.register(app)
    db.init(app)
    auth.init(app)

    from .routes import admin, complaints, ml, public, recommendations
    for bp in (auth.bp, public.bp, complaints.bp, admin.bp, ml.bp, recommendations.bp):
        app.register_blueprint(bp)

    @app.get("/api/health")
    def health():
        db.one("SELECT 1 AS ok")
        db.mongo().command("ping")
        return jsonify({"status": "ok"})

    @app.after_request
    def security_headers(resp):
        resp.headers.setdefault("X-Content-Type-Options", "nosniff")
        resp.headers.setdefault("X-Frame-Options", "DENY")
        resp.headers.setdefault("Referrer-Policy", "no-referrer")
        resp.headers.setdefault("Cache-Control", "no-store")
        return resp

    return app
