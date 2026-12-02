-- =====================================================================
--  SQL demonstration script (Milestone 7)
--  Public Transport Management System — BMTC @ Banashankari TTMC
--
--  Shows the DBMS concepts the system relies on, on the real schema and the generated data:
--  joins, aggregation, window functions, views, functions, stored procedures, triggers,
--  constraints and transactions.
--
--  Run it with the runner, which prints every result and ROLLS BACK at the end, so the
--  database is left unchanged:
--      python db/demo/run_demo.py                 # against bmtc_ttmc (read + rolled-back writes)
--  Statements marked "@expect-error" demonstrate rules enforced by the database and must fail.
--  Operational data is SYNTHETIC; route, stop and timetable data is reference data (ODbL).
-- =====================================================================

-- @title 1. Joins: the ordered stops of route 375-D away from the TTMC (route, route_stop, stop)
SELECT rs.stop_sequence, s.stop_name, rs.distance_from_origin_km AS km, rs.scheduled_offset_min AS min
  FROM route r
  JOIN route_stop rs ON rs.route_id = r.route_id AND rs.direction = 'FROM_TTMC'
  JOIN stop s        ON s.stop_id = rs.stop_id
 WHERE r.route_no = '375-D'
 ORDER BY rs.stop_sequence
 LIMIT 8;

-- @title 2. View: ordered stops through v_route_stops_ordered (same result, logic kept in the database)
SELECT stop_sequence, stop_name, is_ttmc
  FROM v_route_stops_ordered
 WHERE route_no = '375-D' AND direction = 'TO_TTMC'
 ORDER BY stop_sequence DESC
 LIMIT 3;

-- @title 3. Self-join in a procedure: routes from one stop to another, with the stop-count fare
CALL sp_routes_between_stops('Jayanagara 5th Block', 'Banashankari Bus Station');

-- @title 4. Stored functions: stop intervals -> fare slab -> fare (illustrative synthetic fares)
SELECT r.route_no,
       fn_stop_intervals(r.route_id, 'FROM_TTMC', a.stop_id, b.stop_id)        AS stop_intervals,
       fn_fare_slab_for(fn_stop_intervals(r.route_id, 'FROM_TTMC', a.stop_id, b.stop_id)) AS fare_slab_id,
       fn_journey_fare(r.route_id, 'FROM_TTMC', a.stop_id, b.stop_id)           AS fare_inr
  FROM route r
  JOIN route_stop a ON a.route_id = r.route_id AND a.direction = 'FROM_TTMC' AND a.stop_sequence = 1
  JOIN route_stop b ON b.route_id = r.route_id AND b.direction = 'FROM_TTMC' AND b.stop_sequence = 10
 WHERE r.route_no = '375-D';

-- @title 5. Procedure: fare quote by stop names (sp_quote_fare)
CALL sp_quote_fare('375-D', 'FROM_TTMC', 'Banashankari Bus Station', 'Prarthana School');

-- @title 6. Rule in a function: the destination must come after the boarding stop
-- @expect-error
CALL sp_quote_fare('375-D', 'FROM_TTMC', 'Prarthana School', 'Banashankari Bus Station');

-- @title 7. Aggregation + view: November demand and crowding per route (top 5 by standee-trips)
SELECT route_no, SUM(total_boarded) AS passengers, SUM(trips_operated) AS trips,
       SUM(standee_trips) AS standee_trips, ROUND(AVG(overcrowded_trip_share), 3) AS avg_overcrowded_share
  FROM v_route_daily_summary
 WHERE cal_date BETWEEN '2026-11-01' AND '2026-11-30'
 GROUP BY route_no
 ORDER BY standee_trips DESC
 LIMIT 5;

-- @title 8. Window functions: each route's busiest November day and its 7-day moving average
SELECT route_no, cal_date, total_boarded, moving_avg_7d
  FROM (SELECT r.route_no, d.cal_date, d.total_boarded,
               ROUND(AVG(d.total_boarded) OVER (PARTITION BY d.route_id ORDER BY d.cal_date
                                                ROWS BETWEEN 6 PRECEDING AND CURRENT ROW)) AS moving_avg_7d,
               RANK() OVER (PARTITION BY d.route_id ORDER BY d.total_boarded DESC)          AS rnk
          FROM daily_route_demand d JOIN route r USING (route_id)
         WHERE d.cal_date BETWEEN '2026-11-01' AND '2026-11-30') x
 WHERE rnk = 1
 ORDER BY total_boarded DESC
 LIMIT 5;

-- @title 9. Weekday vs weekend demand (generated columns of calendar_date)
SELECT c.is_weekend, COUNT(DISTINCT c.cal_date) AS days, ROUND(SUM(d.total_boarded) / COUNT(DISTINCT c.cal_date)) AS passengers_per_day
  FROM daily_route_demand d JOIN calendar_date c USING (cal_date)
 WHERE d.cal_date BETWEEN '2026-11-01' AND '2026-11-30'
 GROUP BY c.is_weekend;

-- @title 10. Minimum service from the headway policy: m = max(1, ceil(cycle / max headway))
SELECT route_no, service_type, cycle_min, max_headway_min, min_buses
  FROM v_route_min_service
 ORDER BY min_buses DESC
 LIMIT 5;

-- @title 11. Fleet status view and availability on the last operated day
SELECT availability, COUNT(*) AS buses, SUM(allocated_route_id IS NOT NULL) AS allocated
  FROM v_fleet_status
 WHERE cal_date = '2026-11-30'
 GROUP BY availability;

-- @title 12. Subquery: buses available on 30 Nov that have no allocation (reserve)
SELECT COUNT(*) AS reserve_buses
  FROM bus b
 WHERE b.lifecycle = 'ACTIVE'
   AND NOT EXISTS (SELECT 1 FROM bus_availability ba WHERE ba.bus_id = b.bus_id AND ba.cal_date = '2026-11-30')
   AND NOT EXISTS (SELECT 1 FROM daily_allocation da WHERE da.bus_id = b.bus_id AND da.cal_date = '2026-11-30');

-- @title 13. ML forecasts vs actuals for one test day (demand_prediction joined to observed demand)
SELECT r.route_no, ROUND(p.predicted_demand) AS predicted, a.total_boarded AS actual,
       ROUND(a.total_boarded - p.predicted_demand) AS error
  FROM demand_prediction p
  JOIN route r USING (route_id)
  JOIN daily_route_demand a ON a.route_id = p.route_id AND a.cal_date = p.cal_date
 WHERE p.cal_date = '2026-11-15'
   AND p.model_version_id = (SELECT MAX(model_version_id) FROM model_version WHERE algorithm = 'RandomForestRegressor')
 ORDER BY ABS(a.total_boarded - p.predicted_demand) DESC
 LIMIT 5;

-- @title 14. Optimizer recommendations (advisory: they change nothing until an admin approves one)
SELECT ar.recommendation_id, ar.target_date, ar.status, ar.expected_standee_trips, ar.buses_used, ar.changes_vs_current
  FROM allocation_recommendation ar
 ORDER BY ar.recommendation_id
 LIMIT 5;

-- @title 15. Transaction + trigger: a breakdown makes the bus unavailable (trg_maintenance_ai) ...
START TRANSACTION;
INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date, notes)
VALUES (1, 'BREAKDOWN', '2026-11-30', '2026-11-30', 'SQL demo (rolled back)');
SELECT bus_id, cal_date, status, reason FROM bus_availability WHERE bus_id = 1 AND cal_date = '2026-11-30';

-- @title 16. ... and the conflict view now reports the bus's allocation on that day as stale
SELECT cal_date, bus_id, route_no, conflict FROM v_allocation_conflicts WHERE bus_id = 1 AND cal_date = '2026-11-30';

-- @title 17. Trigger: an unavailable bus cannot be allocated (trg_daily_allocation_bi -> fn_allocation_error)
-- @expect-error
INSERT INTO daily_allocation (cal_date, bus_id, route_id, source) VALUES ('2026-11-30', 1, 2, 'MANUAL');

-- @title 18. Foreign key: the allocation of a day that has already operated cannot be deleted
-- @expect-error
DELETE FROM daily_allocation WHERE cal_date = '2026-11-30' AND bus_id = 2;

-- @title 19. Trigger: the allocation audit trail is append-only
-- @expect-error
DELETE FROM allocation_history ORDER BY history_id LIMIT 1;

-- @title 20. CHECK constraint: maintenance cannot end before it starts
-- @expect-error
INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) VALUES (3, 'SCHEDULED', '2026-11-20', '2026-11-19');

-- @title 21. Undo everything: the demo changes nothing
ROLLBACK;
SELECT COUNT(*) AS demo_maintenance_rows_left FROM maintenance_record WHERE notes = 'SQL demo (rolled back)';
