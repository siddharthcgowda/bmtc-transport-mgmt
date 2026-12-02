"""Allocation recommendations: generate, list, view, edit, approve, reject.

* POST /recommendations runs the optimizer and stores a PENDING recommendation. It never
  touches `daily_allocation`.
* Lines can be edited only while PENDING (database triggers enforce this and re-check
  availability and compatibility).
* POST /recommendations/<id>/approve is the **only** way a recommendation changes the official
  allocation: `sp_approve_recommendation` replaces that day's allocation in one transaction,
  or rolls back completely (e.g. a bus broke down meanwhile, or the day has already operated).
"""

from __future__ import annotations

from datetime import date

from flask import Blueprint, jsonify, request

from .. import db
from ..auth import admin_required, current_user_id
from ..errors import ApiError, not_found
from ..schemas import LineEdit, Page, RecommendationIn, RejectIn, parse, parse_args
from ..services import recommendations as svc
from .admin import day_operated

bp = Blueprint("recommendations", __name__, url_prefix="/api/admin/recommendations")


def _header(rec_id: int) -> dict:
    r = db.one("""SELECT ar.recommendation_id, ar.target_date, ar.model_version_id, mv.algorithm, ar.status,
                         ar.reserve_fraction, ar.expected_standee_trips, ar.min_service_shortfall, ar.buses_used,
                         ar.changes_vs_current, ar.solver_status, ar.mongo_run_id, cu.username AS created_by,
                         ar.created_at, ru.username AS reviewed_by, ar.reviewed_at, ar.review_note
                    FROM allocation_recommendation ar
                    LEFT JOIN model_version mv ON mv.model_version_id = ar.model_version_id
                    LEFT JOIN app_user cu ON cu.user_id = ar.created_by
                    LEFT JOIN app_user ru ON ru.user_id = ar.reviewed_by
                   WHERE ar.recommendation_id = %s""", (rec_id,))
    if not r:
        raise not_found("Recommendation")
    return r


@bp.post("")
@admin_required
def create():
    body = parse(RecommendationIn, request.get_json(silent=True))
    uid = current_user_id()
    out = svc.generate(body.target_date, body.reserve_fraction, uid, body.forecast)
    db.log_event("recommendation.generated", "admin", uid,
                 {"recommendation_id": out["recommendation_id"], "target_date": body.target_date.isoformat()})
    return jsonify(out), 201


@bp.get("")
@admin_required
def list_():
    pg = parse_args(Page, {k: v for k, v in request.args.items() if k in ("page", "per_page")})
    where, params = [], []
    if request.args.get("status"):
        where.append("ar.status = %s")
        params.append(request.args["status"].upper())
    if request.args.get("date"):
        where.append("ar.target_date = %s")
        params.append(date.fromisoformat(request.args["date"]))
    clause = f"WHERE {' AND '.join(where)}" if where else ""
    total = db.one(f"SELECT COUNT(*) AS n FROM allocation_recommendation ar {clause}", tuple(params))["n"]
    rows = db.query(f"""SELECT ar.recommendation_id, ar.target_date, ar.status, ar.expected_standee_trips,
                               ar.buses_used, ar.changes_vs_current, ar.min_service_shortfall, ar.created_at,
                               ar.reviewed_at
                          FROM allocation_recommendation ar {clause}
                         ORDER BY ar.recommendation_id DESC LIMIT %s OFFSET %s""",
                    (*params, pg.per_page, (pg.page - 1) * pg.per_page))
    return jsonify({"total": total, "page": pg.page, "per_page": pg.per_page, "recommendations": rows})


@bp.get("/<int:rec_id>")
@admin_required
def detail(rec_id: int):
    header = _header(rec_id)
    routes = db.query("""SELECT r.route_id, r.route_no, s.predicted_demand, s.min_service_buses, s.current_buses,
                                s.recommended_buses, s.current_standee_trips, s.recommended_standee_trips,
                                s.min_service_shortfall
                           FROM recommendation_route_summary s JOIN route r USING (route_id)
                          WHERE s.recommendation_id = %s ORDER BY r.route_id""", (rec_id,))
    lines = db.query("""SELECT l.bus_id, b.registration_no, l.route_id, r.route_no, l.is_admin_edit
                          FROM recommendation_line l JOIN bus b USING (bus_id) JOIN route r USING (route_id)
                         WHERE l.recommendation_id = %s ORDER BY r.route_id, l.bus_id""", (rec_id,))
    run = db.mongo().optimization_runs.find_one({"run_id": header["mongo_run_id"]},
                                                {"_id": 0, "routes": 1, "what_if": 1, "totals": 1, "solver": 1,
                                                 "parameters": 1})
    return jsonify({"recommendation": header, "day_operated": day_operated(date.fromisoformat(header["target_date"])),
                    "routes": routes, "lines": lines, "explanation": run})


@bp.patch("/<int:rec_id>/lines/<int:bus_id>")
@admin_required
def edit_line(rec_id: int, bus_id: int):
    """Admin edit of a PENDING recommendation (move a bus to another route, or add it)."""
    body = parse(LineEdit, request.get_json(silent=True))
    _header(rec_id)
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute("""INSERT INTO recommendation_line (recommendation_id, bus_id, route_id, is_admin_edit)
                       VALUES (%s, %s, %s, TRUE) AS n
                       ON DUPLICATE KEY UPDATE route_id = n.route_id, is_admin_edit = TRUE""",
                    (rec_id, bus_id, body.route_id))
    db.log_event("recommendation.line_edited", "admin", uid,
                 {"recommendation_id": rec_id, "bus_id": bus_id, "route_id": body.route_id})
    return jsonify({"ok": True})


@bp.delete("/<int:rec_id>/lines/<int:bus_id>")
@admin_required
def remove_line(rec_id: int, bus_id: int):
    """Take a bus out of a PENDING recommendation (it stays in reserve)."""
    _header(rec_id)
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute("DELETE FROM recommendation_line WHERE recommendation_id = %s AND bus_id = %s", (rec_id, bus_id))
        if cur.rowcount == 0:
            raise not_found("Recommendation line")
    db.log_event("recommendation.line_removed", "admin", uid, {"recommendation_id": rec_id, "bus_id": bus_id})
    return jsonify({"ok": True})


@bp.post("/<int:rec_id>/approve")
@admin_required
def approve(rec_id: int):
    h = _header(rec_id)
    target = date.fromisoformat(h["target_date"])
    if h["status"] == "PENDING" and day_operated(target):
        raise ApiError(409, "in_use", f"Trips have already operated on {target.isoformat()}; "
                                      "its allocation can no longer be replaced")
    uid = current_user_id()
    db.call("sp_approve_recommendation", (rec_id, uid), uid)          # one transaction inside the procedure
    db.log_event("recommendation.approved", "admin", uid, {"recommendation_id": rec_id})
    return jsonify({"recommendation": _header(rec_id)})


@bp.post("/<int:rec_id>/reject")
@admin_required
def reject(rec_id: int):
    body = parse(RejectIn, request.get_json(silent=True) or {})
    _header(rec_id)
    uid = current_user_id()
    db.call("sp_reject_recommendation", (rec_id, uid, body.note), uid)
    db.log_event("recommendation.rejected", "admin", uid, {"recommendation_id": rec_id})
    return jsonify({"recommendation": _header(rec_id)})
