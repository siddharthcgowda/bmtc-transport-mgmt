"""Administrator endpoints: dashboard, fleet and allocations, demand and crowding, master data.

Manual allocation changes are explicit admin actions; the database triggers still enforce
availability and compatibility, and every change is recorded in `allocation_history` with
the acting admin (session variable @app_user_id).
"""

from __future__ import annotations

from datetime import date, timedelta

from flask import Blueprint, jsonify, request

from .. import db
from ..auth import admin_required, current_user_id
from ..errors import ApiError, not_found
from ..schemas import (AllocationIn, BusUpdate, DateRange, FareSlabUpdate, MaintenanceIn, PolicyUpdate, SwapIn,
                       parse, parse_args)

bp = Blueprint("admin", __name__, url_prefix="/api/admin")


def _date_arg(name: str = "date") -> date:
    raw = request.args.get(name)
    if raw:
        try:
            return date.fromisoformat(raw)
        except ValueError:
            raise ApiError(422, "validation_error", f"{name} must be YYYY-MM-DD")
    latest = db.one("SELECT MAX(cal_date) AS d FROM daily_allocation")
    return date.fromisoformat(latest["d"]) if latest and latest["d"] else date.today()


def ensure_calendar(cur, start: date, end: date) -> None:
    """Add any missing days to the date dimension (bus availability, allocations and maintenance
    reference it). The generated data covers Jun-Nov 2026; admins plan days after that."""
    cur.executemany("INSERT IGNORE INTO calendar_date (cal_date) VALUES (%s)",
                    [(start + timedelta(days=i),) for i in range((end - start).days + 1)])


def day_operated(day: date, bus_ids: tuple[int, ...] = ()) -> bool:
    """True if trips were already operated on `day` (by any of `bus_ids`, or by any bus)."""
    if bus_ids:
        marks = ", ".join(["%s"] * len(bus_ids))
        return db.one(f"SELECT EXISTS (SELECT 1 FROM trip WHERE cal_date = %s AND bus_id IN ({marks})) AS x",
                      (day, *bus_ids))["x"] == 1
    return db.one("SELECT EXISTS (SELECT 1 FROM trip WHERE cal_date = %s) AS x", (day,))["x"] == 1


def _refuse_if_operated(day: date, *bus_ids: int) -> None:
    if day_operated(day, bus_ids):
        who = f"Bus {bus_ids[0]}" if len(bus_ids) == 1 else "One of these buses"
        raise ApiError(409, "in_use", f"{who} has already operated trips on {day.isoformat()}; "
                                      "the allocation of an operated day cannot be changed")


def _day(d: str) -> date:
    try:
        return date.fromisoformat(d)
    except ValueError:
        raise ApiError(422, "validation_error", "date must be YYYY-MM-DD")


def _range() -> tuple[date, date]:
    q = parse_args(DateRange, {k: v for k, v in request.args.items() if k in ("from", "to")})
    end = q.end or date.fromisoformat(db.one("SELECT MAX(cal_date) AS d FROM daily_route_demand")["d"])
    start = q.start or end - timedelta(days=27)
    if start > end or (end - start).days > 366:
        raise ApiError(422, "validation_error", "Invalid date range (max 366 days)")
    return start, end


def fleet_rows(d: date) -> list[dict]:
    """Fleet status on a date (v_fleet_status). For a planning day that is not yet in the date
    dimension, nothing can be recorded for it, so every active bus is available and unallocated."""
    rows = db.query("""SELECT bus_id, registration_no, model_name, seating_capacity, availability, reason,
                              allocated_route_no, allocation_source
                         FROM v_fleet_status WHERE cal_date = %s ORDER BY bus_id""", (d,))
    if rows or db.one("SELECT 1 AS x FROM calendar_date WHERE cal_date = %s", (d,)):
        return rows
    return db.query("""SELECT b.bus_id, b.registration_no, bt.model_name, bt.seating_capacity,
                              'AVAILABLE' AS availability, NULL AS reason, NULL AS allocated_route_no,
                              NULL AS allocation_source
                         FROM bus b JOIN bus_type bt USING (bus_type_id)
                        WHERE b.lifecycle = 'ACTIVE' AND b.commissioned_on <= %s ORDER BY b.bus_id""", (d,))


# ---------------------------------------------------------------- dashboard
@bp.get("/dashboard")
@admin_required
def dashboard():
    d = _date_arg()
    summary: dict[str, dict] = {}
    for b in fleet_rows(d):
        s = summary.setdefault(b["availability"], {"availability": b["availability"], "buses": 0, "allocated": 0})
        s["buses"] += 1
        s["allocated"] += b["allocated_route_no"] is not None
    fleet = list(summary.values())
    demand = db.one("""SELECT SUM(total_boarded) AS passengers, SUM(trips_operated) AS trips,
                              SUM(standee_trips) AS standee_trips, SUM(overcrowded_trips) AS overcrowded_trips
                         FROM daily_route_demand WHERE cal_date = %s""", (d,))
    top = db.query("""SELECT route_no, total_boarded, standee_trips, overcrowded_trip_share
                        FROM v_route_daily_summary WHERE cal_date = %s ORDER BY standee_trips DESC LIMIT 5""", (d,))
    pending = db.one("SELECT COUNT(*) AS n FROM allocation_recommendation WHERE status = 'PENDING'")
    conflicts = db.one("SELECT COUNT(*) AS n FROM v_allocation_conflicts WHERE cal_date = %s", (d,))
    complaints = {s["_id"]: s["n"] for s in db.mongo().complaints.aggregate(
        [{"$group": {"_id": "$status", "n": {"$sum": 1}}}])}
    return jsonify({"date": d.isoformat(), "fleet": fleet, "demand": demand, "most_crowded_routes": top,
                    "pending_recommendations": pending["n"], "allocation_conflicts": conflicts["n"],
                    "complaints_by_status": complaints})


# ---------------------------------------------------------------- fleet & allocations
@bp.get("/fleet")
@admin_required
def fleet():
    d = _date_arg()
    return jsonify({"date": d.isoformat(), "buses": fleet_rows(d)})


@bp.get("/allocations")
@admin_required
def allocations():
    d = _date_arg()
    rows = db.query("""SELECT da.bus_id, b.registration_no, da.route_id, r.route_no, da.source, da.recommendation_id,
                              da.assigned_by, da.assigned_at
                         FROM daily_allocation da JOIN bus b USING (bus_id) JOIN route r USING (route_id)
                        WHERE da.cal_date = %s ORDER BY r.route_id, da.bus_id""", (d,))
    by_route = db.query("""SELECT r.route_no, COUNT(da.bus_id) AS buses, m.min_buses
                             FROM route r LEFT JOIN daily_allocation da ON da.route_id = r.route_id AND da.cal_date = %s
                             JOIN v_route_min_service m ON m.route_id = r.route_id
                            GROUP BY r.route_id, r.route_no, m.min_buses ORDER BY r.route_id""", (d,))
    return jsonify({"date": d.isoformat(), "day_operated": day_operated(d), "allocations": rows, "by_route": by_route})


@bp.put("/allocations/<d>/<int:bus_id>")
@admin_required
def set_allocation(d: str, bus_id: int):
    """Manually allocate (or move) one bus for one day. Triggers validate the bus and route."""
    day = _day(d)
    body = parse(AllocationIn, request.get_json(silent=True))
    _refuse_if_operated(day, bus_id)
    uid = current_user_id()
    with db.transaction(uid) as cur:
        ensure_calendar(cur, day, day)
        cur.execute("""INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, assigned_by)
                       VALUES (%s, %s, %s, 'MANUAL', %s) AS n
                       ON DUPLICATE KEY UPDATE route_id = n.route_id, source = 'MANUAL', recommendation_id = NULL,
                                               assigned_by = n.assigned_by, assigned_at = NOW()""",
                    (day, bus_id, body.route_id, uid))
    db.log_event("allocation.manual_set", "admin", uid, {"date": d, "bus_id": bus_id, "route_id": body.route_id})
    return jsonify({"ok": True})


@bp.delete("/allocations/<d>/<int:bus_id>")
@admin_required
def remove_allocation(d: str, bus_id: int):
    day = _day(d)
    _refuse_if_operated(day, bus_id)
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute("DELETE FROM daily_allocation WHERE cal_date = %s AND bus_id = %s", (day, bus_id))
        if cur.rowcount == 0:
            raise not_found("Allocation")
    db.log_event("allocation.manual_removed", "admin", uid, {"date": d, "bus_id": bus_id})
    return jsonify({"ok": True})


@bp.post("/allocations/<d>/swap")
@admin_required
def swap(d: str):
    day = _day(d)
    body = parse(SwapIn, request.get_json(silent=True))
    _refuse_if_operated(day, body.bus_a, body.bus_b)
    uid = current_user_id()
    db.call("sp_swap_buses", (day, body.bus_a, body.bus_b, uid), uid)
    db.log_event("allocation.swapped", "admin", uid, {"date": d, "bus_a": body.bus_a, "bus_b": body.bus_b})
    return jsonify({"ok": True})


@bp.get("/allocation-history")
@admin_required
def allocation_history():
    d = _date_arg()
    rows = db.query("""SELECT h.history_id, h.bus_id, h.action, ro.route_no AS old_route, rn.route_no AS new_route,
                              h.source, u.username AS changed_by, h.changed_at
                         FROM allocation_history h
                         LEFT JOIN route ro ON ro.route_id = h.old_route_id
                         LEFT JOIN route rn ON rn.route_id = h.new_route_id
                         LEFT JOIN app_user u ON u.user_id = h.changed_by
                        WHERE h.cal_date = %s ORDER BY h.history_id DESC LIMIT 500""", (d,))
    return jsonify({"date": d.isoformat(), "history": rows})


# ---------------------------------------------------------------- demand & crowding
@bp.get("/demand")
@admin_required
def demand():
    start, end = _range()
    route_no = request.args.get("route_no")
    sql = """SELECT route_no, cal_date, day_of_week, is_weekend, total_boarded, trips_operated, buses_allocated,
                    standee_trips, overcrowded_trip_share
               FROM v_route_daily_summary WHERE cal_date BETWEEN %s AND %s"""
    params: list = [start, end]
    if route_no:
        sql += " AND route_no = %s"
        params.append(route_no)
    rows = db.query(sql + " ORDER BY cal_date, route_no", tuple(params))
    return jsonify({"from": start.isoformat(), "to": end.isoformat(), "rows": rows})


@bp.get("/overcrowding")
@admin_required
def overcrowding():
    start, end = _range()
    rows = db.query("""SELECT r.route_no, SUM(d.total_boarded) AS passengers, SUM(d.trips_operated) AS trips,
                              SUM(d.standee_trips) AS standee_trips, SUM(d.overcrowded_trips) AS overcrowded_trips,
                              ROUND(SUM(d.overcrowded_trips) / SUM(d.trips_operated), 3) AS overcrowded_share,
                              ROUND(AVG(d.buses_allocated), 1) AS avg_buses
                         FROM daily_route_demand d JOIN route r USING (route_id)
                        WHERE d.cal_date BETWEEN %s AND %s
                        GROUP BY r.route_id, r.route_no ORDER BY standee_trips DESC""", (start, end))
    bands = db.query("""SELECT p.band_id, b.band_code, p.direction, ROUND(AVG(p.critical_load_ratio), 3) AS avg_alpha,
                               ROUND(SUM(p.demand_share) / COUNT(DISTINCT p.route_id), 4) AS avg_demand_share
                          FROM route_band_profile p JOIN time_band b USING (band_id)
                         GROUP BY p.band_id, b.band_code, p.direction ORDER BY p.band_id, p.direction""")
    return jsonify({"from": start.isoformat(), "to": end.isoformat(), "routes": rows, "band_profile": bands})


# ---------------------------------------------------------------- master data
@bp.get("/buses")
@admin_required
def buses():
    rows = db.query("""SELECT b.bus_id, b.registration_no, bt.model_name, bt.seating_capacity, bt.rated_capacity,
                              bt.crush_capacity, b.commissioned_on, b.lifecycle
                         FROM bus b JOIN bus_type bt USING (bus_type_id) ORDER BY b.bus_id""")
    return jsonify({"buses": rows})


@bp.patch("/buses/<int:bus_id>")
@admin_required
def update_bus(bus_id: int):
    body = parse(BusUpdate, request.get_json(silent=True))
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute("UPDATE bus SET lifecycle = %s WHERE bus_id = %s", (body.lifecycle, bus_id))
        if cur.rowcount == 0 and not db.one("SELECT bus_id FROM bus WHERE bus_id = %s", (bus_id,)):
            raise not_found("Bus")
    db.log_event("bus.updated", "admin", uid, {"bus_id": bus_id, "lifecycle": body.lifecycle})
    return jsonify({"ok": True})


@bp.get("/maintenance")
@admin_required
def maintenance():
    start, end = _range()
    rows = db.query("""SELECT m.maintenance_id, m.bus_id, b.registration_no, m.maint_type, m.start_date, m.end_date,
                              m.cost_inr, m.notes
                         FROM maintenance_record m JOIN bus b USING (bus_id)
                        WHERE m.end_date >= %s AND m.start_date <= %s ORDER BY m.start_date DESC, m.bus_id""",
                    (start, end))
    return jsonify({"maintenance": rows})


@bp.post("/maintenance")
@admin_required
def add_maintenance():
    """Record maintenance or a breakdown; a trigger marks the bus unavailable for those days.
    Allocations made stale by it appear in v_allocation_conflicts (returned here)."""
    body = parse(MaintenanceIn, request.get_json(silent=True))
    uid = current_user_id()
    with db.transaction(uid) as cur:
        ensure_calendar(cur, body.start_date, body.end_date)
        cur.execute("""INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date, cost_inr, notes)
                       VALUES (%s, %s, %s, %s, %s, %s)""",
                    (body.bus_id, body.maint_type, body.start_date, body.end_date, body.cost_inr, body.notes))
        mid = cur.lastrowid
    conflicts = db.query("SELECT cal_date, bus_id, route_no, conflict FROM v_allocation_conflicts "
                         "WHERE bus_id = %s AND cal_date BETWEEN %s AND %s",
                         (body.bus_id, body.start_date, body.end_date))
    db.log_event("maintenance.recorded", "admin", uid, {"maintenance_id": mid, "bus_id": body.bus_id})
    return jsonify({"maintenance_id": mid, "allocation_conflicts": conflicts}), 201


@bp.get("/policy")
@admin_required
def policy():
    return jsonify({
        "service_policy": db.query("SELECT * FROM service_policy ORDER BY service_type"),
        "min_service": db.query("SELECT route_no, service_type, cycle_min, max_headway_min, min_buses "
                                "FROM v_route_min_service ORDER BY route_id"),
        "bus_types": db.query("SELECT * FROM bus_type"),
        "fare_slabs": db.query("SELECT * FROM fare_slab ORDER BY min_intervals"),
        "time_bands": db.query("SELECT * FROM time_band ORDER BY band_id"),
    })


@bp.patch("/policy/<service_type>")
@admin_required
def update_policy(service_type: str):
    body = parse(PolicyUpdate, request.get_json(silent=True))
    fields = {k: v for k, v in body.model_dump().items() if v is not None}
    if not fields:
        raise ApiError(422, "validation_error", "Nothing to update")
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute(f"UPDATE service_policy SET {', '.join(f'{k} = %s' for k in fields)} WHERE service_type = %s",
                    (*fields.values(), service_type))          # column names come from the schema, not the client
        if cur.rowcount == 0 and not db.one("SELECT 1 AS x FROM service_policy WHERE service_type = %s", (service_type,)):
            raise not_found("Service type")
    db.log_event("policy.updated", "admin", uid, {"service_type": service_type, **fields})
    return jsonify({"ok": True})


@bp.patch("/fare-slabs/<int:slab_id>")
@admin_required
def update_fare_slab(slab_id: int):
    body = parse(FareSlabUpdate, request.get_json(silent=True))
    uid = current_user_id()
    with db.transaction(uid) as cur:
        cur.execute("UPDATE fare_slab SET fare_inr = %s WHERE fare_slab_id = %s", (body.fare_inr, slab_id))
        if cur.rowcount == 0 and not db.one("SELECT 1 AS x FROM fare_slab WHERE fare_slab_id = %s", (slab_id,)):
            raise not_found("Fare slab")
    db.log_event("fare_slab.updated", "admin", uid, {"fare_slab_id": slab_id, "fare_inr": body.fare_inr})
    return jsonify({"ok": True})
