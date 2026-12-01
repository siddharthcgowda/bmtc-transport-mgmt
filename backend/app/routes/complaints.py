"""Complaints and feedback (MongoDB `complaints`, D5).

Passengers submit without logging in and receive a tracking code; the public status view
never returns contact details. References (route, bus) are checked against MySQL before the
document is stored, because MongoDB cannot enforce cross-store foreign keys.
"""

from __future__ import annotations

import secrets
import string
from datetime import datetime

from flask import Blueprint, jsonify, request
from pymongo import DESCENDING
from pymongo.errors import DuplicateKeyError

from .. import db
from ..auth import admin_required, current_user_id
from ..errors import ApiError, not_found
from ..schemas import ComplaintIn, ComplaintUpdate, Page, parse, parse_args

bp = Blueprint("complaints", __name__, url_prefix="/api")
ALPHABET = string.ascii_uppercase + string.digits
PUBLIC_FIELDS = {"_id": 0, "tracking_code": 1, "kind": 1, "category": 1, "status": 1, "created_at": 1,
                 "updated_at": 1, "refs.route_no": 1, "status_history.status": 1, "status_history.at": 1}
# Allowed status changes (admin workflow)
TRANSITIONS = {"OPEN": {"IN_PROGRESS", "RESOLVED", "REJECTED"}, "IN_PROGRESS": {"RESOLVED", "REJECTED"},
               "RESOLVED": set(), "REJECTED": set()}


def _json(doc: dict) -> dict:
    def conv(v):
        if isinstance(v, datetime):
            return v.isoformat()
        if isinstance(v, dict):
            return {k: conv(x) for k, x in v.items() if k != "_id"}
        if isinstance(v, list):
            return [conv(x) for x in v]
        return v
    return conv(doc)


@bp.post("/public/complaints")
def submit():
    body = parse(ComplaintIn, request.get_json(silent=True))
    refs = {}
    if body.route_no:
        r = db.one("SELECT route_id, route_no FROM route WHERE route_no = %s", (body.route_no,))
        if not r:
            raise ApiError(422, "invalid_reference", "Unknown route number")
        refs.update(route_id=int(r["route_id"]), route_no=r["route_no"])
    if body.bus_registration:
        b = db.one("SELECT bus_id FROM bus WHERE registration_no = %s", (body.bus_registration,))
        if not b:
            raise ApiError(422, "invalid_reference", "Unknown bus registration")
        refs["bus_id"] = int(b["bus_id"])
    if body.stop_id:
        if not db.one("SELECT stop_id FROM stop WHERE stop_id = %s", (body.stop_id,)):
            raise ApiError(422, "invalid_reference", "Unknown stop")
        refs["stop_id"] = int(body.stop_id)
    now = datetime.now().astimezone()
    doc = {"kind": body.kind, "category": body.category, "description": body.description, "status": "OPEN",
           "status_history": [{"status": "OPEN", "at": now}], "created_at": now, "updated_at": now,
           "data_origin": "user_submitted"}
    if refs:
        doc["refs"] = refs
    if body.incident_date:
        doc["incident_at"] = datetime.combine(body.incident_date, datetime.min.time()).astimezone()
    if body.rating is not None:
        doc["rating"] = body.rating
    if body.details:
        doc["details"] = body.details
    if body.contact:
        doc["contact"] = body.contact.model_dump(exclude_none=True)
    for _ in range(5):                                  # retry on the (very unlikely) code collision
        doc["tracking_code"] = f"CMP-{now:%Y%m%d}-{''.join(secrets.choice(ALPHABET) for _ in range(6))}"
        try:
            db.mongo().complaints.insert_one(doc)
            break
        except DuplicateKeyError:
            doc.pop("_id", None)
    else:
        raise ApiError(503, "unavailable", "Could not allocate a tracking code; please retry")
    db.log_event("complaint.submitted", "passenger", payload={"tracking_code": doc["tracking_code"]})
    return jsonify({"tracking_code": doc["tracking_code"], "status": "OPEN"}), 201


@bp.get("/public/complaints/<code>")
def track(code: str):
    doc = db.mongo().complaints.find_one({"tracking_code": code.upper()}, PUBLIC_FIELDS)
    if not doc:
        raise not_found("Complaint")
    return jsonify({"complaint": _json(doc)})


@bp.get("/admin/complaints")
@admin_required
def list_complaints():
    pg = parse_args(Page, {k: v for k, v in request.args.items() if k in ("page", "per_page")})
    flt = {}
    for key in ("status", "category", "kind", "data_origin"):
        if request.args.get(key):
            flt[key] = request.args[key].upper() if key != "data_origin" else request.args[key]
    if request.args.get("route_no"):
        flt["refs.route_no"] = request.args["route_no"]
    col = db.mongo().complaints
    total = col.count_documents(flt)
    docs = col.find(flt, {"_id": 0}).sort("created_at", DESCENDING).skip((pg.page - 1) * pg.per_page).limit(pg.per_page)
    summary = list(col.aggregate([{"$match": flt}, {"$group": {"_id": {"status": "$status", "category": "$category"},
                                                               "n": {"$sum": 1}}}]))
    return jsonify({"total": total, "page": pg.page, "per_page": pg.per_page,
                    "complaints": [_json(d) for d in docs],
                    "summary": [{**s["_id"], "count": s["n"]} for s in summary]})


@bp.get("/admin/complaints/<code>")
@admin_required
def get_complaint(code: str):
    doc = db.mongo().complaints.find_one({"tracking_code": code.upper()}, {"_id": 0})
    if not doc:
        raise not_found("Complaint")
    return jsonify({"complaint": _json(doc)})


@bp.patch("/admin/complaints/<code>")
@admin_required
def update_complaint(code: str):
    body = parse(ComplaintUpdate, request.get_json(silent=True))
    col = db.mongo().complaints
    doc = col.find_one({"tracking_code": code.upper()}, {"status": 1})
    if not doc:
        raise not_found("Complaint")
    if body.status not in TRANSITIONS[doc["status"]]:
        raise ApiError(409, "invalid_transition", f"Cannot change status from {doc['status']} to {body.status}")
    now = datetime.now().astimezone()
    entry = {"status": body.status, "at": now, "by_user_id": current_user_id()}
    if body.note:
        entry["note"] = body.note
    # conditional update: only applies if nobody changed the status in the meantime
    res = col.update_one({"tracking_code": code.upper(), "status": doc["status"]},
                         {"$set": {"status": body.status, "updated_at": now}, "$push": {"status_history": entry}})
    if res.modified_count != 1:
        raise ApiError(409, "conflict", "The complaint was updated by someone else; reload and retry")
    db.log_event("complaint.status_changed", "admin", current_user_id(),
                 {"tracking_code": code.upper(), "from": doc["status"], "to": body.status})
    return jsonify({"complaint": _json(col.find_one({"tracking_code": code.upper()}, {"_id": 0}))})
