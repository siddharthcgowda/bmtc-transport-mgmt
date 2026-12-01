-- =====================================================================
--  03_triggers.sql : business rules that declarative constraints cannot
--                    express (cross-table rules), plus audit triggers.
--  Errors are raised with SQLSTATE '45000' and a readable message.
-- =====================================================================

DELIMITER $$

-- ---------------------------------------------------------------------
--  Shared rule: may bus p_bus serve route p_route on p_date?
--  Returns NULL when allowed, otherwise the reason.
-- ---------------------------------------------------------------------
CREATE FUNCTION fn_allocation_error(p_date DATE, p_bus INT UNSIGNED, p_route SMALLINT UNSIGNED)
RETURNS VARCHAR(200)
READS SQL DATA
NOT DETERMINISTIC
BEGIN
    DECLARE v_lifecycle  VARCHAR(10);
    DECLARE v_commission DATE;
    DECLARE v_type       SMALLINT UNSIGNED;
    DECLARE v_status     VARCHAR(20);

    SELECT lifecycle, commissioned_on, bus_type_id
      INTO v_lifecycle, v_commission, v_type
      FROM bus WHERE bus_id = p_bus;

    IF v_lifecycle IS NULL THEN
        RETURN CONCAT('Bus ', p_bus, ' does not exist');
    END IF;
    IF v_lifecycle <> 'ACTIVE' THEN
        RETURN CONCAT('Bus ', p_bus, ' is retired');
    END IF;
    IF v_commission > p_date THEN
        RETURN CONCAT('Bus ', p_bus, ' is not commissioned on ', p_date);
    END IF;

    SELECT status INTO v_status
      FROM bus_availability WHERE cal_date = p_date AND bus_id = p_bus;
    IF v_status IS NOT NULL AND v_status <> 'AVAILABLE' THEN
        RETURN CONCAT('Bus ', p_bus, ' is unavailable on ', p_date, ' (', v_status, ')');
    END IF;

    IF NOT EXISTS (SELECT 1 FROM route_bus_type_compat
                    WHERE route_id = p_route AND bus_type_id = v_type) THEN
        RETURN CONCAT('Bus ', p_bus, ' (type ', v_type, ') is not compatible with route ', p_route);
    END IF;

    RETURN NULL;
END$$

-- ---------------------------------------------------------------------
--  daily_allocation : validation
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_daily_allocation_bi
BEFORE INSERT ON daily_allocation FOR EACH ROW
BEGIN
    DECLARE v_err VARCHAR(200);
    SET v_err = fn_allocation_error(NEW.cal_date, NEW.bus_id, NEW.route_id);
    IF v_err IS NOT NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_err;
    END IF;
END$$

CREATE TRIGGER trg_daily_allocation_bu
BEFORE UPDATE ON daily_allocation FOR EACH ROW
BEGIN
    DECLARE v_err VARCHAR(200);
    IF NOT (NEW.cal_date <=> OLD.cal_date AND NEW.bus_id <=> OLD.bus_id AND NEW.route_id <=> OLD.route_id) THEN
        SET v_err = fn_allocation_error(NEW.cal_date, NEW.bus_id, NEW.route_id);
        IF v_err IS NOT NULL THEN
            SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_err;
        END IF;
    END IF;
END$$

-- ---------------------------------------------------------------------
--  daily_allocation : audit trail
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_daily_allocation_ai
AFTER INSERT ON daily_allocation FOR EACH ROW
    INSERT INTO allocation_history (cal_date, bus_id, action, old_route_id, new_route_id, source, changed_by)
    VALUES (NEW.cal_date, NEW.bus_id, 'INSERT', NULL, NEW.route_id, NEW.source, @app_user_id)$$

CREATE TRIGGER trg_daily_allocation_au
AFTER UPDATE ON daily_allocation FOR EACH ROW
    INSERT INTO allocation_history (cal_date, bus_id, action, old_route_id, new_route_id, source, changed_by)
    VALUES (NEW.cal_date, NEW.bus_id, 'UPDATE', OLD.route_id, NEW.route_id, NEW.source, @app_user_id)$$

CREATE TRIGGER trg_daily_allocation_ad
AFTER DELETE ON daily_allocation FOR EACH ROW
    INSERT INTO allocation_history (cal_date, bus_id, action, old_route_id, new_route_id, source, changed_by)
    VALUES (OLD.cal_date, OLD.bus_id, 'DELETE', OLD.route_id, NULL, OLD.source, @app_user_id)$$

-- allocation_history is append-only
CREATE TRIGGER trg_allocation_history_bu
BEFORE UPDATE ON allocation_history FOR EACH ROW
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'allocation_history is append-only'$$

CREATE TRIGGER trg_allocation_history_bd
BEFORE DELETE ON allocation_history FOR EACH ROW
    SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'allocation_history is append-only'$$

-- ---------------------------------------------------------------------
--  recommendation_line : only editable while PENDING; same bus rules
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_check_recommendation_line(p_rec INT UNSIGNED, p_bus INT UNSIGNED, p_route SMALLINT UNSIGNED)
READS SQL DATA
BEGIN
    DECLARE v_date   DATE;
    DECLARE v_status VARCHAR(12);
    DECLARE v_err    VARCHAR(200);

    SELECT target_date, status INTO v_date, v_status
      FROM allocation_recommendation WHERE recommendation_id = p_rec;
    IF v_status <> 'PENDING' THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be edited';
    END IF;
    SET v_err = fn_allocation_error(v_date, p_bus, p_route);
    IF v_err IS NOT NULL THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = v_err;
    END IF;
END$$

CREATE TRIGGER trg_recommendation_line_bi
BEFORE INSERT ON recommendation_line FOR EACH ROW
    CALL sp_check_recommendation_line(NEW.recommendation_id, NEW.bus_id, NEW.route_id)$$

CREATE TRIGGER trg_recommendation_line_bu
BEFORE UPDATE ON recommendation_line FOR EACH ROW
    CALL sp_check_recommendation_line(NEW.recommendation_id, NEW.bus_id, NEW.route_id)$$

CREATE TRIGGER trg_recommendation_line_bd
BEFORE DELETE ON recommendation_line FOR EACH ROW
BEGIN
    IF (SELECT status FROM allocation_recommendation
         WHERE recommendation_id = OLD.recommendation_id) NOT IN ('PENDING') THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Only PENDING recommendations can be edited';
    END IF;
END$$

-- ---------------------------------------------------------------------
--  maintenance_record : mark the bus unavailable for the whole period
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_maintenance_ai
AFTER INSERT ON maintenance_record FOR EACH ROW
BEGIN
    DECLARE d DATE DEFAULT NEW.start_date;
    DECLARE v_status VARCHAR(20) DEFAULT IF(NEW.maint_type = 'BREAKDOWN', 'BREAKDOWN', 'MAINTENANCE');
    WHILE d <= NEW.end_date DO
        IF EXISTS (SELECT 1 FROM calendar_date WHERE cal_date = d) THEN
            INSERT INTO bus_availability (cal_date, bus_id, status, reason)
            VALUES (d, NEW.bus_id, v_status, CONCAT('maintenance #', NEW.maintenance_id)) AS n
            ON DUPLICATE KEY UPDATE status = n.status, reason = n.reason;
        END IF;
        SET d = d + INTERVAL 1 DAY;
    END WHILE;
END$$

-- ---------------------------------------------------------------------
--  time_band : bands must not overlap
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_time_band_bi
BEFORE INSERT ON time_band FOR EACH ROW
BEGIN
    IF EXISTS (SELECT 1 FROM time_band
                WHERE NEW.start_time < end_time AND NEW.end_time > start_time) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Time band overlaps an existing band';
    END IF;
END$$

CREATE TRIGGER trg_time_band_bu
BEFORE UPDATE ON time_band FOR EACH ROW
BEGIN
    IF EXISTS (SELECT 1 FROM time_band
                WHERE band_id <> OLD.band_id
                  AND NEW.start_time < end_time AND NEW.end_time > start_time) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Time band overlaps an existing band';
    END IF;
END$$

-- ---------------------------------------------------------------------
--  fare_slab : stop-interval ranges must not overlap (NULL max = infinity)
-- ---------------------------------------------------------------------
CREATE TRIGGER trg_fare_slab_bi
BEFORE INSERT ON fare_slab FOR EACH ROW
BEGIN
    IF EXISTS (SELECT 1 FROM fare_slab
                WHERE NEW.min_intervals <= COALESCE(max_intervals, 65535)
                  AND COALESCE(NEW.max_intervals, 65535) >= min_intervals) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Fare slab overlaps an existing slab';
    END IF;
END$$

CREATE TRIGGER trg_fare_slab_bu
BEFORE UPDATE ON fare_slab FOR EACH ROW
BEGIN
    IF EXISTS (SELECT 1 FROM fare_slab
                WHERE fare_slab_id <> OLD.fare_slab_id
                  AND NEW.min_intervals <= COALESCE(max_intervals, 65535)
                  AND COALESCE(NEW.max_intervals, 65535) >= min_intervals) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'Fare slab overlaps an existing slab';
    END IF;
END$$

-- ---------------------------------------------------------------------
--  trip : crew roles
-- ---------------------------------------------------------------------
CREATE PROCEDURE sp_check_trip_crew(p_driver INT UNSIGNED, p_conductor INT UNSIGNED)
READS SQL DATA
BEGIN
    IF NOT EXISTS (SELECT 1 FROM staff WHERE staff_id = p_driver AND role = 'DRIVER' AND is_active) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'driver_id must reference an active DRIVER';
    END IF;
    IF p_conductor IS NOT NULL AND NOT EXISTS (
           SELECT 1 FROM staff WHERE staff_id = p_conductor AND role = 'CONDUCTOR' AND is_active) THEN
        SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = 'conductor_id must reference an active CONDUCTOR';
    END IF;
END$$

CREATE TRIGGER trg_trip_bi
BEFORE INSERT ON trip FOR EACH ROW
    CALL sp_check_trip_crew(NEW.driver_id, NEW.conductor_id)$$

CREATE TRIGGER trg_trip_bu
BEFORE UPDATE ON trip FOR EACH ROW
    CALL sp_check_trip_crew(NEW.driver_id, NEW.conductor_id)$$

DELIMITER ;
