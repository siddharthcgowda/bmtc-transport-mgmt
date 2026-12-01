-- =====================================================================
--  04_procedures.sql : stored procedures used by the application
-- =====================================================================

DELIMITER $$

-- ---------------------------------------------------------------------
--  Buses that may be allocated on a date (input to the optimizer).
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_available_buses(IN p_date DATE)
READS SQL DATA
BEGIN
    SELECT  b.bus_id, b.registration_no, b.bus_type_id, bt.model_name,
            bt.seating_capacity, bt.rated_capacity, bt.crush_capacity
    FROM    bus b
    JOIN    bus_type bt ON bt.bus_type_id = b.bus_type_id
    WHERE   b.lifecycle = 'ACTIVE'
      AND   b.commissioned_on <= p_date
      AND   NOT EXISTS (SELECT 1 FROM bus_availability ba
                         WHERE ba.cal_date = p_date AND ba.bus_id = b.bus_id
                           AND ba.status <> 'AVAILABLE')
    ORDER BY b.bus_id;
END$$

-- ---------------------------------------------------------------------
--  Minimum service per route (N3) and whether enough compatible buses
--  are available on the date. `individually_feasible` checks each route
--  on its own; whether all minima can be met together is decided by the
--  optimizer, because routes compete for the same buses.
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_min_service(IN p_date DATE)
READS SQL DATA
BEGIN
    SELECT  m.route_id, m.route_no, m.service_type, m.cycle_min, m.max_headway_min, m.min_buses,
            COUNT(b.bus_id)                 AS compatible_available,
            COUNT(b.bus_id) >= m.min_buses  AS individually_feasible
    FROM    v_route_min_service m
    LEFT JOIN route_bus_type_compat c ON c.route_id = m.route_id
    LEFT JOIN bus b ON b.bus_type_id = c.bus_type_id
                   AND b.lifecycle = 'ACTIVE'
                   AND b.commissioned_on <= p_date
                   AND NOT EXISTS (SELECT 1 FROM bus_availability ba
                                    WHERE ba.cal_date = p_date AND ba.bus_id = b.bus_id
                                      AND ba.status <> 'AVAILABLE')
    GROUP BY m.route_id, m.route_no, m.service_type, m.cycle_min, m.max_headway_min, m.min_buses
    ORDER BY m.route_no;
END$$

-- ---------------------------------------------------------------------
--  Rebuild daily_route_demand for a date range from trip data.
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_refresh_daily_demand(IN p_from DATE, IN p_to DATE)
MODIFIES SQL DATA
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
    IF p_from IS NULL OR p_to IS NULL OR p_from > p_to THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid date range';
    END IF;

    START TRANSACTION;
    DELETE FROM daily_route_demand WHERE cal_date BETWEEN p_from AND p_to;

    INSERT INTO daily_route_demand
           (route_id, cal_date, total_boarded, trips_operated, buses_allocated,
            peak_max_onboard, standee_trips, overcrowded_trips)
    SELECT  l.route_id,
            l.cal_date,
            SUM(l.total_boarded),
            COUNT(*),
            (SELECT COUNT(*) FROM daily_allocation da
              WHERE da.cal_date = l.cal_date AND da.route_id = l.route_id),
            MAX(l.max_onboard),
            SUM(l.standing_passengers),
            SUM(l.standing_passengers > 0)
    FROM    v_trip_load l
    WHERE   l.cal_date BETWEEN p_from AND p_to
    GROUP BY l.route_id, l.cal_date;
    COMMIT;
END$$

-- ---------------------------------------------------------------------
--  Rebuild route_band_profile (h and alpha, per route x band x direction)
--  from trips in [p_from, p_to].
--    h     = boardings in (band, direction) / all boardings on the route
--    alpha = sum(max_onboard) / sum(total_boarded) within (band, direction)
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_refresh_route_profiles(IN p_from DATE, IN p_to DATE)
MODIFIES SQL DATA
BEGIN
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;
    IF p_from IS NULL OR p_to IS NULL OR p_from > p_to THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Invalid date range';
    END IF;

    START TRANSACTION;
    DELETE FROM route_band_profile;

    INSERT INTO route_band_profile
           (route_id, band_id, direction, demand_share, critical_load_ratio,
            sample_days, window_start, window_end)
    SELECT  l.route_id,
            l.band_id,
            l.direction,
            SUM(l.total_boarded) / tot.boarded,
            SUM(l.max_onboard) / NULLIF(SUM(l.total_boarded), 0),
            COUNT(DISTINCT l.cal_date),
            p_from,
            p_to
    FROM    v_trip_load l
    JOIN   (SELECT route_id, SUM(total_boarded) AS boarded
              FROM trip WHERE cal_date BETWEEN p_from AND p_to
             GROUP BY route_id) tot ON tot.route_id = l.route_id
    WHERE   l.cal_date BETWEEN p_from AND p_to
      AND   l.band_id IS NOT NULL
      AND   tot.boarded > 0
    GROUP BY l.route_id, l.band_id, l.direction, tot.boarded
    HAVING  SUM(l.total_boarded) > 0;
    COMMIT;
END$$

-- ---------------------------------------------------------------------
--  Approve a PENDING recommendation: replace the official allocation for
--  its target date with the recommendation lines, in ONE transaction.
--  Any failure (unavailable / incompatible bus, trips already operated on
--  that date, concurrent approval) rolls everything back.
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_approve_recommendation(IN p_rec INT UNSIGNED, IN p_admin INT UNSIGNED)
MODIFIES SQL DATA
BEGIN
    DECLARE v_date   DATE;
    DECLARE v_status VARCHAR(12);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET @app_user_id = NULL; RESIGNAL; END;

    START TRANSACTION;

    SELECT target_date, status INTO v_date, v_status
      FROM allocation_recommendation
     WHERE recommendation_id = p_rec
       FOR UPDATE;

    IF v_date IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Recommendation not found';
    END IF;
    IF v_status <> 'PENDING' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be approved';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM app_user WHERE user_id = p_admin AND is_active AND role = 'ADMIN') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Approver must be an active ADMIN';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM recommendation_line WHERE recommendation_id = p_rec) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Recommendation has no lines';
    END IF;

    SET @app_user_id = p_admin;

    -- Any other recommendation for the date (pending or previously approved) is superseded.
    UPDATE allocation_recommendation
       SET status = 'SUPERSEDED'
     WHERE target_date = v_date
       AND recommendation_id <> p_rec
       AND status IN ('PENDING', 'APPROVED');

    -- Replace the official allocation. Fails (FK from trip) if the day has already operated.
    DELETE FROM daily_allocation WHERE cal_date = v_date;

    -- Each row is re-validated by trg_daily_allocation_bi.
    INSERT INTO daily_allocation (cal_date, bus_id, route_id, source, recommendation_id, assigned_by)
    SELECT v_date, bus_id, route_id, 'RECOMMENDATION', p_rec, p_admin
      FROM recommendation_line
     WHERE recommendation_id = p_rec;

    UPDATE allocation_recommendation
       SET status = 'APPROVED', reviewed_by = p_admin, reviewed_at = NOW()
     WHERE recommendation_id = p_rec;

    COMMIT;
    SET @app_user_id = NULL;
END$$

CREATE PROCEDURE sp_reject_recommendation(IN p_rec INT UNSIGNED, IN p_admin INT UNSIGNED,
                                          IN p_note VARCHAR(255))
MODIFIES SQL DATA
BEGIN
    DECLARE v_status VARCHAR(12);
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; RESIGNAL; END;

    START TRANSACTION;
    SELECT status INTO v_status FROM allocation_recommendation
     WHERE recommendation_id = p_rec FOR UPDATE;
    IF v_status IS NULL OR v_status <> 'PENDING' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be rejected';
    END IF;
    UPDATE allocation_recommendation
       SET status = 'REJECTED', reviewed_by = p_admin, reviewed_at = NOW(), review_note = p_note
     WHERE recommendation_id = p_rec;
    COMMIT;
END$$

-- ---------------------------------------------------------------------
--  Swap the routes of two allocated buses on a date, atomically.
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_swap_buses(IN p_date DATE, IN p_bus_a INT UNSIGNED, IN p_bus_b INT UNSIGNED,
                               IN p_admin INT UNSIGNED)
MODIFIES SQL DATA
BEGIN
    DECLARE v_route_a SMALLINT UNSIGNED;
    DECLARE v_route_b SMALLINT UNSIGNED;
    DECLARE EXIT HANDLER FOR SQLEXCEPTION BEGIN ROLLBACK; SET @app_user_id = NULL; RESIGNAL; END;

    START TRANSACTION;
    SELECT route_id INTO v_route_a FROM daily_allocation
     WHERE cal_date = p_date AND bus_id = p_bus_a FOR UPDATE;
    SELECT route_id INTO v_route_b FROM daily_allocation
     WHERE cal_date = p_date AND bus_id = p_bus_b FOR UPDATE;

    IF v_route_a IS NULL OR v_route_b IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Both buses must be allocated on that date';
    END IF;
    IF v_route_a = v_route_b THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Buses are already on the same route';
    END IF;

    SET @app_user_id = p_admin;
    UPDATE daily_allocation
       SET route_id = v_route_b, source = 'MANUAL', recommendation_id = NULL,
           assigned_by = p_admin, assigned_at = NOW()
     WHERE cal_date = p_date AND bus_id = p_bus_a;
    UPDATE daily_allocation
       SET route_id = v_route_a, source = 'MANUAL', recommendation_id = NULL,
           assigned_by = p_admin, assigned_at = NOW()
     WHERE cal_date = p_date AND bus_id = p_bus_b;
    COMMIT;
    SET @app_user_id = NULL;
END$$

-- ---------------------------------------------------------------------
--  Stop-count fare model (D14)
--
--  Number of stop intervals travelled from p_board to p_alight on one
--  route and direction, using that direction's own ordered sequence:
--      intervals = seq(alight) - seq(board)
--  Never uses the absolute position of the destination alone, so boarding
--  at stop 2 or stop 4 and travelling 3 stops gives the same result.
-- ---------------------------------------------------------------------
CREATE FUNCTION fn_stop_intervals(p_route SMALLINT UNSIGNED, p_direction VARCHAR(10),
                                  p_board INT UNSIGNED, p_alight INT UNSIGNED)
RETURNS SMALLINT UNSIGNED
READS SQL DATA
NOT DETERMINISTIC
BEGIN
    DECLARE v_board  SMALLINT UNSIGNED;
    DECLARE v_alight SMALLINT UNSIGNED;

    SELECT stop_sequence INTO v_board FROM route_stop
     WHERE route_id = p_route AND direction = p_direction AND stop_id = p_board;
    SELECT stop_sequence INTO v_alight FROM route_stop
     WHERE route_id = p_route AND direction = p_direction AND stop_id = p_alight;

    IF v_board IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Boarding stop is not on this route and direction';
    END IF;
    IF v_alight IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Destination stop is not on this route and direction';
    END IF;
    IF v_alight <= v_board THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Destination must come after the boarding stop in this direction';
    END IF;
    RETURN v_alight - v_board;
END$$

-- Fare slab id for a number of stop intervals (shared by the two functions below).
CREATE FUNCTION fn_fare_slab_for(p_intervals SMALLINT UNSIGNED)
RETURNS TINYINT UNSIGNED
READS SQL DATA
NOT DETERMINISTIC
BEGIN
    DECLARE v_slab TINYINT UNSIGNED;
    SELECT fare_slab_id INTO v_slab FROM fare_slab
     WHERE p_intervals >= min_intervals
       AND (max_intervals IS NULL OR p_intervals <= max_intervals);
    IF v_slab IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'No fare slab covers this number of stop intervals';
    END IF;
    RETURN v_slab;
END$$

CREATE FUNCTION fn_journey_fare(p_route SMALLINT UNSIGNED, p_direction VARCHAR(10),
                                p_board INT UNSIGNED, p_alight INT UNSIGNED)
RETURNS DECIMAL(7,2)
READS SQL DATA
NOT DETERMINISTIC
BEGIN
    RETURN (SELECT fare_inr FROM fare_slab
             WHERE fare_slab_id = fn_fare_slab_for(fn_stop_intervals(p_route, p_direction, p_board, p_alight)));
END$$

-- Passenger fare quote by route number and stop names (names are unique within a pattern).
CREATE PROCEDURE sp_quote_fare(IN p_route_no VARCHAR(20), IN p_direction VARCHAR(10),
                               IN p_board_name VARCHAR(100), IN p_alight_name VARCHAR(100))
READS SQL DATA
BEGIN
    DECLARE v_route  SMALLINT UNSIGNED;
    DECLARE v_board  INT UNSIGNED;
    DECLARE v_alight INT UNSIGNED;
    DECLARE v_n      SMALLINT UNSIGNED;

    SELECT route_id INTO v_route FROM route WHERE route_no = p_route_no;
    IF v_route IS NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Unknown route';
    END IF;
    SELECT MIN(rs.stop_id) INTO v_board FROM route_stop rs JOIN stop s ON s.stop_id = rs.stop_id
     WHERE rs.route_id = v_route AND rs.direction = p_direction AND s.stop_name = p_board_name;
    SELECT MIN(rs.stop_id) INTO v_alight FROM route_stop rs JOIN stop s ON s.stop_id = rs.stop_id
     WHERE rs.route_id = v_route AND rs.direction = p_direction AND s.stop_name = p_alight_name;

    SET v_n = fn_stop_intervals(v_route, p_direction, v_board, v_alight);
    SELECT  p_route_no AS route_no, p_direction AS direction,
            p_board_name AS board_at, p_alight_name AS alight_at,
            v_n AS stop_intervals, f.fare_slab_id, f.fare_inr
    FROM    fare_slab f
    WHERE   f.fare_slab_id = fn_fare_slab_for(v_n);
END$$

-- ---------------------------------------------------------------------
--  Passenger search: routes that go from stop A to stop B (in that order),
--  with the stop-count fare. Self-join of route_stop.
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_routes_between_stops(IN p_from_name VARCHAR(100), IN p_to_name VARCHAR(100))
READS SQL DATA
BEGIN
    SELECT  r.route_no,
            r.service_type,
            a.direction,
            sa.stop_name                                          AS board_at,
            sb.stop_name                                          AS alight_at,
            b.stop_sequence - a.stop_sequence                     AS stop_intervals,
            ROUND(b.distance_from_origin_km - a.distance_from_origin_km, 2) AS distance_km,
            ROUND(b.scheduled_offset_min - a.scheduled_offset_min, 0)       AS scheduled_minutes,
            fn_journey_fare(a.route_id, a.direction, a.stop_id, b.stop_id)  AS fare_inr
    FROM    route_stop a
    JOIN    route_stop b ON b.route_id = a.route_id
                        AND b.direction = a.direction
                        AND b.stop_sequence > a.stop_sequence
    JOIN    stop sa ON sa.stop_id = a.stop_id
    JOIN    stop sb ON sb.stop_id = b.stop_id
    JOIN    route r ON r.route_id = a.route_id
    WHERE   sa.stop_name = p_from_name
      AND   sb.stop_name = p_to_name
    ORDER BY scheduled_minutes, r.route_no;
END$$

DELIMITER ;
