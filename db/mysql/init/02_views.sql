-- =====================================================================
--  02_views.sql : read models used by the application
-- =====================================================================

-- Per-trip load. Standing passengers are DERIVED here from the bus's
-- seating capacity (bus -> bus_type), never stored (avoids a transitive
-- dependency trip -> bus -> seating_capacity).
CREATE OR REPLACE VIEW v_trip_load AS
SELECT  t.trip_id,
        t.cal_date,
        t.route_id,
        r.route_no,
        t.direction,
        t.bus_id,
        t.scheduled_departure,
        tb.band_id,
        tb.band_code,
        t.total_boarded,
        t.max_onboard,
        bt.seating_capacity,
        bt.crush_capacity,
        -- both operands cast: SIGNED - UNSIGNED is evaluated as UNSIGNED in MySQL
        GREATEST(0, CAST(t.max_onboard AS SIGNED) - CAST(bt.seating_capacity AS SIGNED))
                                                                         AS standing_passengers,
        ROUND(t.max_onboard / bt.seating_capacity, 3)                    AS seated_load_factor
FROM    trip t
JOIN    route r     ON r.route_id     = t.route_id
JOIN    bus b       ON b.bus_id       = t.bus_id
JOIN    bus_type bt ON bt.bus_type_id = b.bus_type_id
LEFT JOIN time_band tb ON t.scheduled_departure >= tb.start_time
                      AND t.scheduled_departure <  tb.end_time;

-- Daily demand and crowding per route, joined to calendar attributes.
CREATE OR REPLACE VIEW v_route_daily_summary AS
SELECT  d.route_id,
        r.route_no,
        r.service_type,
        d.cal_date,
        c.day_of_week,
        c.is_weekend,
        d.total_boarded,
        d.trips_operated,
        d.buses_allocated,
        d.peak_max_onboard,
        d.standee_trips,
        d.overcrowded_trips,
        ROUND(d.overcrowded_trips / NULLIF(d.trips_operated, 0), 3) AS overcrowded_trip_share
FROM    daily_route_demand d
JOIN    route r         ON r.route_id = d.route_id
JOIN    calendar_date c ON c.cal_date = d.cal_date;

-- Fleet status for every active bus on every calendar date.
-- Filter with WHERE cal_date = ? in the application.
CREATE OR REPLACE VIEW v_fleet_status AS
SELECT  c.cal_date,
        b.bus_id,
        b.registration_no,
        bt.model_name,
        bt.seating_capacity,
        COALESCE(ba.status, 'AVAILABLE') AS availability,
        ba.reason,
        da.route_id                      AS allocated_route_id,
        r.route_no                       AS allocated_route_no,
        da.source                        AS allocation_source
FROM    calendar_date c
CROSS JOIN bus b
JOIN    bus_type bt               ON bt.bus_type_id = b.bus_type_id
LEFT JOIN bus_availability ba     ON ba.cal_date = c.cal_date AND ba.bus_id = b.bus_id
LEFT JOIN daily_allocation da     ON da.cal_date = c.cal_date AND da.bus_id = b.bus_id
LEFT JOIN route r                 ON r.route_id  = da.route_id
WHERE   b.lifecycle = 'ACTIVE'
  AND   b.commissioned_on <= c.cal_date;

-- Ordered stops of each route and direction (passenger route view).
CREATE OR REPLACE VIEW v_route_stops_ordered AS
SELECT  r.route_id,
        r.route_no,
        r.service_type,
        rs.direction,
        rs.stop_sequence,
        s.stop_id,
        s.stop_name,
        s.latitude,
        s.longitude,
        s.is_ttmc,
        rs.distance_from_origin_km,
        rs.scheduled_offset_min
FROM    route_stop rs
JOIN    route r ON r.route_id = rs.route_id
JOIN    stop s  ON s.stop_id  = rs.stop_id;

-- Minimum buses per route from the maximum-headway policy (N3):
--   m[r] = max(1, ceil( (round_trip_min + layover_min) / max_headway_min ))
CREATE OR REPLACE VIEW v_route_min_service AS
SELECT  r.route_id,
        r.route_no,
        r.service_type,
        r.round_trip_min + r.layover_min                                       AS cycle_min,
        sp.max_headway_min,
        GREATEST(1, CEIL((r.round_trip_min + r.layover_min) / sp.max_headway_min)) AS min_buses
FROM    route r
JOIN    service_policy sp ON sp.service_type = r.service_type;

-- Allocations that have become invalid after the fact (e.g. a breakdown
-- recorded after the bus was allocated). Triggers prevent creating such
-- rows; this view surfaces ones made stale by later events.
CREATE OR REPLACE VIEW v_allocation_conflicts AS
SELECT  da.cal_date,
        da.bus_id,
        b.registration_no,
        r.route_no,
        CASE
            WHEN b.lifecycle <> 'ACTIVE'                       THEN 'BUS_RETIRED'
            WHEN ba.status IS NOT NULL AND ba.status <> 'AVAILABLE' THEN CONCAT('BUS_', ba.status)
            ELSE 'INCOMPATIBLE_BUS_TYPE'
        END AS conflict
FROM    daily_allocation da
JOIN    bus b   ON b.bus_id   = da.bus_id
JOIN    route r ON r.route_id = da.route_id
LEFT JOIN bus_availability ba ON ba.cal_date = da.cal_date AND ba.bus_id = da.bus_id
LEFT JOIN route_bus_type_compat c ON c.route_id = da.route_id AND c.bus_type_id = b.bus_type_id
WHERE   b.lifecycle <> 'ACTIVE'
   OR  (ba.status IS NOT NULL AND ba.status <> 'AVAILABLE')
   OR   c.route_id IS NULL;

-- Trips whose aggregated tickets do not reconcile with total_boarded.
CREATE OR REPLACE VIEW v_trip_ticket_mismatch AS
SELECT  t.trip_id,
        t.total_boarded,
        COALESCE(SUM(x.ticket_count), 0) AS tickets
FROM    trip t
LEFT JOIN trip_ticket_summary x ON x.trip_id = t.trip_id
GROUP BY t.trip_id, t.total_boarded
HAVING  COALESCE(SUM(x.ticket_count), 0) <> t.total_boarded;
