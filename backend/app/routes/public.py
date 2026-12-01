"""Passenger endpoints (no login, D10): routes, stops, timetables, stop-to-stop search, fares, crowding."""

from __future__ import annotations

from flask import Blueprint, jsonify, request

from .. import db
from ..errors import ApiError, not_found
from ..schemas import FareQuery, SearchQuery, parse_args

bp = Blueprint("public", __name__, url_prefix="/api/public")


def _route_or_404(route_no: str) -> dict:
    r = db.one("""SELECT r.route_id, r.route_no, r.service_type, sp.display_name AS service_name, sp.is_ac,
                         o.stop_name AS origin, d.stop_name AS destination, r.distance_km, r.round_trip_min,
                         r.provenance, r.source_url
                    FROM route r JOIN service_policy sp ON sp.service_type = r.service_type
                    JOIN stop o ON o.stop_id = r.origin_stop_id JOIN stop d ON d.stop_id = r.destination_stop_id
                   WHERE r.route_no = %s""", (route_no,))
    if not r:
        raise not_found("Route")
    return r


@bp.get("/routes")
def routes():
    rows = db.query("""SELECT r.route_id, r.route_no, r.service_type, sp.display_name AS service_name,
                              o.stop_name AS origin, d.stop_name AS destination, r.distance_km, r.round_trip_min,
                              (SELECT COUNT(*) FROM route_stop rs WHERE rs.route_id = r.route_id
                                  AND rs.direction = 'FROM_TTMC') AS stops
                         FROM route r JOIN service_policy sp ON sp.service_type = r.service_type
                         JOIN stop o ON o.stop_id = r.origin_stop_id JOIN stop d ON d.stop_id = r.destination_stop_id
                        ORDER BY r.route_id""")
    return jsonify({"routes": rows})


@bp.get("/routes/<route_no>")
def route_detail(route_no: str):
    r = _route_or_404(route_no)
    stops = db.query("""SELECT direction, stop_sequence, stop_id, stop_name, latitude, longitude, is_ttmc,
                               distance_from_origin_km, scheduled_offset_min
                          FROM v_route_stops_ordered WHERE route_id = %s ORDER BY direction, stop_sequence""",
                     (r["route_id"],))
    r["stops"] = {d: [s for s in stops if s["direction"] == d] for d in ("FROM_TTMC", "TO_TTMC")}
    r["timetable_summary"] = db.query("""SELECT direction, day_type, COUNT(*) AS departures,
                                                MIN(departure_time) AS first, MAX(departure_time) AS last
                                           FROM timetable WHERE route_id = %s
                                          GROUP BY direction, day_type ORDER BY direction, day_type""",
                                      (r["route_id"],))
    return jsonify({"route": r})


@bp.get("/routes/<route_no>/timetable")
def timetable(route_no: str):
    r = _route_or_404(route_no)
    day_type = request.args.get("day_type", "WEEKDAY").upper()
    if day_type not in ("WEEKDAY", "SATURDAY", "SUNDAY"):
        raise ApiError(422, "validation_error", "day_type must be WEEKDAY, SATURDAY or SUNDAY")
    rows = db.query("""SELECT direction, departure_time FROM timetable
                        WHERE route_id = %s AND day_type = %s ORDER BY direction, departure_time""",
                    (r["route_id"], day_type))
    return jsonify({"route_no": route_no, "day_type": day_type,
                    "departures": {d: [x["departure_time"] for x in rows if x["direction"] == d]
                                   for d in ("FROM_TTMC", "TO_TTMC")},
                    "note": "Scheduled departures from BMTC's published timetable (reference data)."})


@bp.get("/routes/<route_no>/crowding")
def crowding(route_no: str):
    """Typical crowding by time band and direction over the last 28 operated days."""
    r = _route_or_404(route_no)
    rows = db.query("""SELECT band_code, direction, COUNT(*) AS trips,
                              ROUND(AVG(standing_passengers > 0), 3) AS share_with_standees,
                              ROUND(AVG(max_onboard), 1) AS avg_peak_load, MAX(seating_capacity) AS seats
                         FROM v_trip_load
                        WHERE route_id = %s
                          AND cal_date > (SELECT MAX(cal_date) FROM trip WHERE route_id = %s) - INTERVAL 28 DAY
                        GROUP BY band_code, direction ORDER BY MIN(scheduled_departure), direction""",
                    (r["route_id"], r["route_id"]))
    for x in rows:
        s = x["share_with_standees"] or 0
        x["level"] = "often crowded" if s >= 0.3 else "sometimes crowded" if s >= 0.1 else "usually seats available"
    return jsonify({"route_no": route_no, "bands": rows, "note": "Based on synthetic operational data."})


@bp.get("/stops")
def stops():
    q = (request.args.get("q") or "").strip()
    if len(q) < 2:
        raise ApiError(422, "validation_error", "Query parameter q must have at least 2 characters")
    rows = db.query("""SELECT s.stop_name, COUNT(DISTINCT rs.route_id) AS routes
                         FROM stop s JOIN route_stop rs ON rs.stop_id = s.stop_id
                        WHERE s.stop_name LIKE %s GROUP BY s.stop_name ORDER BY routes DESC, s.stop_name LIMIT 20""",
                    (f"%{q}%",))
    return jsonify({"stops": rows})


@bp.get("/search")
def search():
    q = parse_args(SearchQuery, request.args)
    rows = db.call("sp_routes_between_stops", (q.origin, q.destination))
    return jsonify({"from": q.origin, "to": q.destination, "options": rows})


@bp.get("/fare")
def fare():
    q = parse_args(FareQuery, request.args)
    rows = db.call("sp_quote_fare", (q.route, q.direction, q.board, q.alight))
    if not rows:
        raise not_found("Fare")
    return jsonify({"fare": rows[0], "note": "Illustrative synthetic stop-count fare (not BMTC fare rules)."})
