-- =====================================================================
--  BMTC Banashankari TTMC — Public Transport Management System
--  01_schema.sql : tables, keys and declarative constraints (MySQL 8.4)
--
--  Design reference : docs/ARCHITECTURE.md §3, docs/NORMALIZATION.md
--  Conventions      : snake_case; surrogate INT keys for entities;
--                     natural keys kept UNIQUE; ENUMs for closed domains;
--                     no derived values stored except the two documented
--                     summary tables (daily_route_demand, route_band_profile).
-- =====================================================================

SET NAMES utf8mb4;
SET time_zone = '+05:30';

-- ---------------------------------------------------------------------
--  Policy & calendar
-- ---------------------------------------------------------------------

CREATE TABLE service_policy (
    service_type             VARCHAR(20)   NOT NULL,
    display_name             VARCHAR(50)   NOT NULL,
    is_ac                    BOOLEAN       NOT NULL,
    max_headway_min          SMALLINT      NOT NULL COMMENT 'H_max: policy maximum headway (N3)',
    service_start            TIME          NOT NULL,
    service_end              TIME          NOT NULL,
    default_reserve_fraction DECIMAL(4,3)  NOT NULL DEFAULT 0.000 COMMENT 'rho (N2), default 0',
    provenance               ENUM('verified','approximate','synthetic') NOT NULL DEFAULT 'synthetic',
    notes                    VARCHAR(255)  NULL,
    CONSTRAINT pk_service_policy PRIMARY KEY (service_type),
    CONSTRAINT uq_service_policy_name UNIQUE (display_name),
    CONSTRAINT ck_sp_headway CHECK (max_headway_min BETWEEN 1 AND 240),
    CONSTRAINT ck_sp_hours   CHECK (service_end > service_start),
    CONSTRAINT ck_sp_reserve CHECK (default_reserve_fraction BETWEEN 0 AND 0.5)
) ENGINE=InnoDB COMMENT='Operating policy per service type (Ordinary, Vajra, ...)';

CREATE TABLE time_band (
    band_id    TINYINT UNSIGNED NOT NULL,
    band_code  VARCHAR(20)      NOT NULL,
    start_time TIME             NOT NULL,
    end_time   TIME             NOT NULL,
    CONSTRAINT pk_time_band PRIMARY KEY (band_id),
    CONSTRAINT uq_time_band_code UNIQUE (band_code),
    CONSTRAINT ck_tb_order CHECK (end_time > start_time)
) ENGINE=InnoDB COMMENT='Time bands used only for demand distribution and crowding evaluation (D1)';

CREATE TABLE calendar_date (
    cal_date     DATE         NOT NULL,
    day_of_week  TINYINT      GENERATED ALWAYS AS (DAYOFWEEK(cal_date)) STORED COMMENT '1=Sun .. 7=Sat',
    is_weekend   BOOLEAN      GENERATED ALWAYS AS (DAYOFWEEK(cal_date) IN (1, 7)) STORED,
    CONSTRAINT pk_calendar_date PRIMARY KEY (cal_date)
) ENGINE=InnoDB COMMENT='Date dimension; weekday/weekend derived by generated columns. Public holidays are out of scope (D11)';

-- ---------------------------------------------------------------------
--  Reference / master data
-- ---------------------------------------------------------------------

CREATE TABLE stop (
    stop_id      INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    gtfs_stop_id VARCHAR(40)   NULL,
    stop_code    VARCHAR(20)   NULL,
    stop_name    VARCHAR(100)  NOT NULL,
    latitude     DECIMAL(9,6)  NOT NULL,
    longitude    DECIMAL(9,6)  NOT NULL,
    is_ttmc      BOOLEAN       NOT NULL DEFAULT FALSE,
    ttmc_marker  TINYINT       GENERATED ALWAYS AS (IF(is_ttmc, 1, NULL)) STORED
                               COMMENT 'UNIQUE on this column allows at most one TTMC stop',
    provenance   ENUM('verified','approximate','synthetic') NOT NULL,
    source_url   VARCHAR(255)  NULL,
    accessed_on  DATE          NULL,
    CONSTRAINT pk_stop PRIMARY KEY (stop_id),
    CONSTRAINT uq_stop_gtfs UNIQUE (gtfs_stop_id),
    CONSTRAINT uq_stop_single_ttmc UNIQUE (ttmc_marker),
    CONSTRAINT ck_stop_lat CHECK (latitude  BETWEEN -90 AND 90),
    CONSTRAINT ck_stop_lon CHECK (longitude BETWEEN -180 AND 180),
    CONSTRAINT ck_stop_source CHECK (provenance <> 'verified' OR source_url IS NOT NULL),
    INDEX ix_stop_name (stop_name)
) ENGINE=InnoDB;

CREATE TABLE depot (
    depot_id  SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    name      VARCHAR(80)       NOT NULL,
    stop_id   INT UNSIGNED      NULL,
    CONSTRAINT pk_depot PRIMARY KEY (depot_id),
    CONSTRAINT uq_depot_name UNIQUE (name),
    CONSTRAINT fk_depot_stop FOREIGN KEY (stop_id) REFERENCES stop (stop_id)
) ENGINE=InnoDB COMMENT='Fleet base; a single notional depot in the current scope (D3)';

CREATE TABLE bus_type (
    bus_type_id      SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    model_name       VARCHAR(80)       NOT NULL,
    length_m         DECIMAL(4,1)      NULL,
    fuel             ENUM('DIESEL','ELECTRIC','CNG') NOT NULL,
    is_ac            BOOLEAN           NOT NULL,
    seating_capacity SMALLINT UNSIGNED NOT NULL COMMENT 'maximum seated passengers; standing is measured against this',
    rated_capacity   SMALLINT UNSIGNED NOT NULL COMMENT 'designed total capacity (seated + rated standing)',
    crush_capacity   SMALLINT UNSIGNED NOT NULL COMMENT 'maximum operational load; boarding limit in the simulator',
    provenance       ENUM('verified','approximate','synthetic') NOT NULL,
    source_url       VARCHAR(255)      NULL,
    CONSTRAINT pk_bus_type PRIMARY KEY (bus_type_id),
    CONSTRAINT uq_bus_type_model UNIQUE (model_name),
    CONSTRAINT ck_bt_seats CHECK (seating_capacity > 0),
    CONSTRAINT ck_bt_rated CHECK (rated_capacity > seating_capacity),
    CONSTRAINT ck_bt_crush CHECK (crush_capacity > rated_capacity),
    CONSTRAINT ck_bt_source CHECK (provenance <> 'verified' OR source_url IS NOT NULL)
) ENGINE=InnoDB COMMENT='Project fleet uses ONE common synthetic type (D12); capacities are configurable';

CREATE TABLE bus (
    bus_id          INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    registration_no VARCHAR(20)       NOT NULL COMMENT 'synthetic fleet identifier, e.g. SYN-BUS-0001',
    bus_type_id     SMALLINT UNSIGNED NOT NULL,
    depot_id        SMALLINT UNSIGNED NOT NULL,
    commissioned_on DATE              NOT NULL,
    lifecycle       ENUM('ACTIVE','RETIRED') NOT NULL DEFAULT 'ACTIVE'
                    COMMENT 'long-term status; day-level availability lives in bus_availability',
    CONSTRAINT pk_bus PRIMARY KEY (bus_id),
    CONSTRAINT uq_bus_registration UNIQUE (registration_no),
    CONSTRAINT fk_bus_type  FOREIGN KEY (bus_type_id) REFERENCES bus_type (bus_type_id),
    CONSTRAINT fk_bus_depot FOREIGN KEY (depot_id)    REFERENCES depot (depot_id)
) ENGINE=InnoDB;

CREATE TABLE route (
    route_id            SMALLINT UNSIGNED NOT NULL AUTO_INCREMENT,
    route_no            VARCHAR(20)       NOT NULL,
    gtfs_route_id       VARCHAR(40)       NULL,
    service_type        VARCHAR(20)       NOT NULL,
    origin_stop_id      INT UNSIGNED      NOT NULL COMMENT 'TTMC end; FROM_TTMC runs origin -> destination',
    destination_stop_id INT UNSIGNED      NOT NULL COMMENT 'far terminal',
    distance_km         DECIMAL(5,2)      NOT NULL COMMENT 'one-way, mean of both directions',
    round_trip_min      DECIMAL(5,1)      NOT NULL COMMENT 'scheduled running time, both directions',
    layover_min         DECIMAL(4,1)      NOT NULL DEFAULT 0,
    layover_provenance  ENUM('verified','approximate','synthetic') NOT NULL DEFAULT 'synthetic',
    provenance          ENUM('verified','approximate','synthetic') NOT NULL,
    source_url          VARCHAR(255)      NULL,
    accessed_on         DATE              NULL,
    CONSTRAINT pk_route PRIMARY KEY (route_id),
    CONSTRAINT uq_route_no UNIQUE (route_no),
    CONSTRAINT fk_route_service FOREIGN KEY (service_type)        REFERENCES service_policy (service_type),
    CONSTRAINT fk_route_origin  FOREIGN KEY (origin_stop_id)      REFERENCES stop (stop_id),
    CONSTRAINT fk_route_dest    FOREIGN KEY (destination_stop_id) REFERENCES stop (stop_id),
    CONSTRAINT ck_route_ends     CHECK (origin_stop_id <> destination_stop_id),
    CONSTRAINT ck_route_distance CHECK (distance_km > 0),
    CONSTRAINT ck_route_rtt      CHECK (round_trip_min > 0),
    CONSTRAINT ck_route_layover  CHECK (layover_min >= 0),
    CONSTRAINT ck_route_source   CHECK (provenance <> 'verified' OR source_url IS NOT NULL)
) ENGINE=InnoDB;

CREATE TABLE route_stop (
    route_id                SMALLINT UNSIGNED NOT NULL,
    direction               ENUM('FROM_TTMC','TO_TTMC') NOT NULL,
    stop_sequence           SMALLINT UNSIGNED NOT NULL,
    stop_id                 INT UNSIGNED      NOT NULL,
    distance_from_origin_km DECIMAL(6,3)      NOT NULL,
    scheduled_offset_min    DECIMAL(5,1)      NULL COMMENT 'median scheduled minutes from first stop',
    CONSTRAINT pk_route_stop PRIMARY KEY (route_id, direction, stop_sequence),
    CONSTRAINT fk_rs_route FOREIGN KEY (route_id) REFERENCES route (route_id) ON DELETE CASCADE,
    CONSTRAINT fk_rs_stop  FOREIGN KEY (stop_id)  REFERENCES stop (stop_id),
    CONSTRAINT ck_rs_seq  CHECK (stop_sequence >= 1),
    CONSTRAINT uq_rs_stop_once UNIQUE (route_id, direction, stop_id)
               COMMENT 'a stop appears once per pattern, so a stop identifies its position',
    CONSTRAINT ck_rs_dist CHECK (distance_from_origin_km >= 0),
    INDEX ix_route_stop_stop (stop_id)
) ENGINE=InnoDB COMMENT='Ordered stop pattern per route and direction; drives the stop-count fare model';

CREATE TABLE route_bus_type_compat (
    route_id    SMALLINT UNSIGNED NOT NULL,
    bus_type_id SMALLINT UNSIGNED NOT NULL,
    CONSTRAINT pk_rbtc PRIMARY KEY (route_id, bus_type_id),
    CONSTRAINT fk_rbtc_route FOREIGN KEY (route_id)    REFERENCES route (route_id) ON DELETE CASCADE,
    CONSTRAINT fk_rbtc_type  FOREIGN KEY (bus_type_id) REFERENCES bus_type (bus_type_id),
    INDEX ix_rbtc_type (bus_type_id)
) ENGINE=InnoDB COMMENT='Which bus types may operate which routes';

CREATE TABLE fare_slab (
    fare_slab_id  TINYINT UNSIGNED  NOT NULL,
    min_intervals SMALLINT UNSIGNED NOT NULL COMMENT 'stop intervals travelled, inclusive',
    max_intervals SMALLINT UNSIGNED NULL     COMMENT 'inclusive; NULL = no upper limit',
    fare_inr      DECIMAL(7,2)      NOT NULL,
    provenance    ENUM('verified','approximate','synthetic') NOT NULL DEFAULT 'synthetic',
    CONSTRAINT pk_fare_slab PRIMARY KEY (fare_slab_id),
    CONSTRAINT uq_fare_slab_min UNIQUE (min_intervals),
    CONSTRAINT ck_fs_min   CHECK (min_intervals >= 1),
    CONSTRAINT ck_fs_range CHECK (max_intervals IS NULL OR max_intervals >= min_intervals),
    CONSTRAINT ck_fs_fare  CHECK (fare_inr >= 0)
) ENGINE=InnoDB COMMENT='Network-wide synthetic stop-count fare slabs (D14); not BMTC fare rules';

CREATE TABLE staff (
    staff_id            INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    employee_code       VARCHAR(20)       NOT NULL COMMENT 'synthetic',
    full_name           VARCHAR(80)       NOT NULL COMMENT 'synthetic',
    role                ENUM('DRIVER','CONDUCTOR') NOT NULL,
    depot_id            SMALLINT UNSIGNED NOT NULL,
    licence_no          VARCHAR(30)       NULL,
    licence_valid_until DATE              NULL,
    hired_on            DATE              NOT NULL,
    is_active           BOOLEAN           NOT NULL DEFAULT TRUE,
    CONSTRAINT pk_staff PRIMARY KEY (staff_id),
    CONSTRAINT uq_staff_code UNIQUE (employee_code),
    CONSTRAINT uq_staff_licence UNIQUE (licence_no),
    CONSTRAINT fk_staff_depot FOREIGN KEY (depot_id) REFERENCES depot (depot_id),
    CONSTRAINT ck_staff_driver_licence CHECK (role <> 'DRIVER'
                                           OR (licence_no IS NOT NULL AND licence_valid_until IS NOT NULL))
) ENGINE=InnoDB;

CREATE TABLE timetable (
    timetable_id   INT UNSIGNED      NOT NULL AUTO_INCREMENT,
    route_id       SMALLINT UNSIGNED NOT NULL,
    direction      ENUM('FROM_TTMC','TO_TTMC') NOT NULL,
    day_type       ENUM('WEEKDAY','SATURDAY','SUNDAY') NOT NULL,
    departure_time TIME              NOT NULL,
    provenance     ENUM('verified','approximate','synthetic') NOT NULL,
    CONSTRAINT pk_timetable PRIMARY KEY (timetable_id),
    CONSTRAINT fk_tt_route FOREIGN KEY (route_id) REFERENCES route (route_id) ON DELETE CASCADE,
    INDEX ix_tt_lookup (route_id, direction, day_type, departure_time)
) ENGINE=InnoDB COMMENT='Scheduled departures; the source timetable contains genuine same-minute duplicates';

-- ---------------------------------------------------------------------
--  Users
-- ---------------------------------------------------------------------

CREATE TABLE app_user (
    user_id       INT UNSIGNED NOT NULL AUTO_INCREMENT,
    username      VARCHAR(40)  NOT NULL,
    password_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt hash only; never plaintext',
    full_name     VARCHAR(80)  NOT NULL,
    role          ENUM('ADMIN') NOT NULL DEFAULT 'ADMIN',
    is_active     BOOLEAN      NOT NULL DEFAULT TRUE,
    created_at    DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    last_login_at DATETIME     NULL,
    CONSTRAINT pk_app_user PRIMARY KEY (user_id),
    CONSTRAINT uq_app_user_username UNIQUE (username),
    CONSTRAINT ck_app_user_hash CHECK (password_hash LIKE '$2%')
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
--  Operations
-- ---------------------------------------------------------------------

CREATE TABLE bus_availability (
    cal_date DATE         NOT NULL,
    bus_id   INT UNSIGNED NOT NULL,
    status   ENUM('AVAILABLE','MAINTENANCE','BREAKDOWN','OFF_ROAD') NOT NULL,
    reason   VARCHAR(120) NULL,
    CONSTRAINT pk_bus_availability PRIMARY KEY (cal_date, bus_id),
    CONSTRAINT fk_ba_date FOREIGN KEY (cal_date) REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_ba_bus  FOREIGN KEY (bus_id)   REFERENCES bus (bus_id),
    INDEX ix_ba_bus (bus_id, cal_date)
) ENGINE=InnoDB COMMENT='A bus is available on a date unless a non-AVAILABLE row exists';

CREATE TABLE maintenance_record (
    maintenance_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    bus_id         INT UNSIGNED NOT NULL,
    maint_type     ENUM('SCHEDULED','BREAKDOWN') NOT NULL,
    start_date     DATE         NOT NULL,
    end_date       DATE         NOT NULL,
    cost_inr       DECIMAL(10,2) NULL,
    notes          VARCHAR(255) NULL,
    CONSTRAINT pk_maintenance PRIMARY KEY (maintenance_id),
    CONSTRAINT fk_maint_bus   FOREIGN KEY (bus_id)     REFERENCES bus (bus_id),
    CONSTRAINT fk_maint_start FOREIGN KEY (start_date) REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_maint_end   FOREIGN KEY (end_date)   REFERENCES calendar_date (cal_date),
    CONSTRAINT ck_maint_dates CHECK (end_date >= start_date),
    CONSTRAINT ck_maint_cost  CHECK (cost_inr IS NULL OR cost_inr >= 0),
    INDEX ix_maint_bus (bus_id, start_date)
) ENGINE=InnoDB;

-- ---------------------------------------------------------------------
--  ML & optimization (declared before daily_allocation, which references them)
-- ---------------------------------------------------------------------

CREATE TABLE model_version (
    model_version_id INT UNSIGNED NOT NULL AUTO_INCREMENT,
    algorithm        VARCHAR(60)  NOT NULL,
    train_start      DATE         NOT NULL,
    train_end        DATE         NOT NULL,
    mae              DECIMAL(12,3) NULL,
    rmse             DECIMAL(12,3) NULL,
    wape             DECIMAL(7,5)  NULL,
    r2               DECIMAL(7,5)  NULL,
    artifact_path    VARCHAR(255) NOT NULL,
    mongo_run_id     CHAR(36)     NULL COMMENT 'ml_runs.run_id in MongoDB',
    created_at       DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_model_version PRIMARY KEY (model_version_id),
    CONSTRAINT ck_mv_window CHECK (train_end >= train_start)
) ENGINE=InnoDB;

CREATE TABLE demand_prediction (
    route_id         SMALLINT UNSIGNED NOT NULL,
    cal_date         DATE              NOT NULL COMMENT 'target date',
    model_version_id INT UNSIGNED      NOT NULL,
    predicted_demand DECIMAL(10,1)     NOT NULL,
    lower_bound      DECIMAL(10,1)     NULL,
    upper_bound      DECIMAL(10,1)     NULL,
    created_at       DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_demand_prediction PRIMARY KEY (route_id, cal_date, model_version_id),
    CONSTRAINT fk_dp_route FOREIGN KEY (route_id)         REFERENCES route (route_id),
    CONSTRAINT fk_dp_date  FOREIGN KEY (cal_date)         REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_dp_model FOREIGN KEY (model_version_id) REFERENCES model_version (model_version_id),
    CONSTRAINT ck_dp_value CHECK (predicted_demand >= 0),
    CONSTRAINT ck_dp_interval CHECK (lower_bound IS NULL OR upper_bound IS NULL
                                     OR (lower_bound <= predicted_demand AND predicted_demand <= upper_bound)),
    INDEX ix_dp_date (cal_date)
) ENGINE=InnoDB;

CREATE TABLE allocation_recommendation (
    recommendation_id     INT UNSIGNED  NOT NULL AUTO_INCREMENT,
    target_date           DATE          NOT NULL,
    model_version_id      INT UNSIGNED  NULL,
    status                ENUM('PENDING','APPROVED','REJECTED','SUPERSEDED') NOT NULL DEFAULT 'PENDING',
    reserve_fraction      DECIMAL(4,3)  NOT NULL DEFAULT 0.000,
    expected_standee_trips DECIMAL(12,1) NULL COMMENT 'Stage 1 optimum',
    min_service_shortfall SMALLINT UNSIGNED NULL,
    buses_used            SMALLINT UNSIGNED NULL,
    changes_vs_current    SMALLINT UNSIGNED NULL,
    solver_status         VARCHAR(30)   NULL,
    mongo_run_id          CHAR(36)      NULL COMMENT 'optimization_runs.run_id in MongoDB',
    created_by            INT UNSIGNED  NULL,
    created_at            DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_by           INT UNSIGNED  NULL,
    reviewed_at           DATETIME      NULL,
    review_note           VARCHAR(255)  NULL,
    approved_marker       DATE GENERATED ALWAYS AS (IF(status = 'APPROVED', target_date, NULL)) STORED
                          COMMENT 'UNIQUE: at most one approved recommendation per date',
    CONSTRAINT pk_allocation_recommendation PRIMARY KEY (recommendation_id),
    CONSTRAINT uq_ar_one_approved_per_date UNIQUE (approved_marker),
    CONSTRAINT fk_ar_date     FOREIGN KEY (target_date)      REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_ar_model    FOREIGN KEY (model_version_id) REFERENCES model_version (model_version_id),
    CONSTRAINT fk_ar_creator  FOREIGN KEY (created_by)       REFERENCES app_user (user_id),
    CONSTRAINT fk_ar_reviewer FOREIGN KEY (reviewed_by)      REFERENCES app_user (user_id),
    CONSTRAINT ck_ar_reserve  CHECK (reserve_fraction BETWEEN 0 AND 0.5),
    CONSTRAINT ck_ar_review   CHECK (status IN ('PENDING','SUPERSEDED')
                                     OR (reviewed_by IS NOT NULL AND reviewed_at IS NOT NULL)),
    INDEX ix_ar_date_status (target_date, status)
) ENGINE=InnoDB;

CREATE TABLE recommendation_line (
    recommendation_id INT UNSIGNED      NOT NULL,
    bus_id            INT UNSIGNED      NOT NULL,
    route_id          SMALLINT UNSIGNED NOT NULL,
    is_admin_edit     BOOLEAN           NOT NULL DEFAULT FALSE,
    CONSTRAINT pk_recommendation_line PRIMARY KEY (recommendation_id, bus_id),
    CONSTRAINT fk_rl_rec   FOREIGN KEY (recommendation_id) REFERENCES allocation_recommendation (recommendation_id)
                           ON DELETE CASCADE,
    CONSTRAINT fk_rl_bus   FOREIGN KEY (bus_id)   REFERENCES bus (bus_id),
    CONSTRAINT fk_rl_route FOREIGN KEY (route_id) REFERENCES route (route_id),
    INDEX ix_rl_route (recommendation_id, route_id)
) ENGINE=InnoDB COMMENT='One route per bus per recommendation (PK)';

CREATE TABLE recommendation_route_summary (
    recommendation_id         INT UNSIGNED      NOT NULL,
    route_id                  SMALLINT UNSIGNED NOT NULL,
    predicted_demand          DECIMAL(10,1)     NOT NULL,
    min_service_buses         SMALLINT UNSIGNED NOT NULL,
    current_buses             SMALLINT UNSIGNED NOT NULL,
    recommended_buses         SMALLINT UNSIGNED NOT NULL,
    current_standee_trips     DECIMAL(12,1)     NULL,
    recommended_standee_trips DECIMAL(12,1)     NOT NULL,
    min_service_shortfall     SMALLINT UNSIGNED NOT NULL DEFAULT 0,
    CONSTRAINT pk_rrs PRIMARY KEY (recommendation_id, route_id),
    CONSTRAINT fk_rrs_rec   FOREIGN KEY (recommendation_id) REFERENCES allocation_recommendation (recommendation_id)
                            ON DELETE CASCADE,
    CONSTRAINT fk_rrs_route FOREIGN KEY (route_id) REFERENCES route (route_id)
) ENGINE=InnoDB COMMENT='Per-route comparison of current vs recommended allocation (optimizer output)';

-- ---------------------------------------------------------------------
--  Official allocation, history, trips
-- ---------------------------------------------------------------------

CREATE TABLE daily_allocation (
    cal_date          DATE              NOT NULL,
    bus_id            INT UNSIGNED      NOT NULL,
    route_id          SMALLINT UNSIGNED NOT NULL,
    source            ENUM('MANUAL','RECOMMENDATION') NOT NULL,
    recommendation_id INT UNSIGNED      NULL,
    assigned_by       INT UNSIGNED      NULL,
    assigned_at       DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_daily_allocation PRIMARY KEY (cal_date, bus_id)
               COMMENT 'one route per bus per day',
    CONSTRAINT uq_da_trip_target UNIQUE (cal_date, bus_id, route_id)
               COMMENT 'superkey referenced by trip so a trip must match the allocation',
    CONSTRAINT fk_da_date  FOREIGN KEY (cal_date)          REFERENCES calendar_date (cal_date),
    CONSTRAINT fk_da_bus   FOREIGN KEY (bus_id)            REFERENCES bus (bus_id),
    CONSTRAINT fk_da_route FOREIGN KEY (route_id)          REFERENCES route (route_id),
    CONSTRAINT fk_da_rec   FOREIGN KEY (recommendation_id) REFERENCES allocation_recommendation (recommendation_id),
    CONSTRAINT fk_da_user  FOREIGN KEY (assigned_by)       REFERENCES app_user (user_id),
    CONSTRAINT ck_da_source CHECK ((source = 'RECOMMENDATION' AND recommendation_id IS NOT NULL)
                                OR (source = 'MANUAL' AND recommendation_id IS NULL)),
    INDEX ix_da_route (cal_date, route_id)
) ENGINE=InnoDB COMMENT='Official allocation; written only by admins (manual) or sp_approve_recommendation';

CREATE TABLE allocation_history (
    history_id   BIGINT UNSIGNED   NOT NULL AUTO_INCREMENT,
    cal_date     DATE              NOT NULL,
    bus_id       INT UNSIGNED      NOT NULL,
    action       ENUM('INSERT','UPDATE','DELETE') NOT NULL,
    old_route_id SMALLINT UNSIGNED NULL,
    new_route_id SMALLINT UNSIGNED NULL,
    source       ENUM('MANUAL','RECOMMENDATION') NULL,
    changed_by   INT UNSIGNED      NULL COMMENT 'from session variable @app_user_id',
    changed_at   DATETIME(3)       NOT NULL DEFAULT CURRENT_TIMESTAMP(3),
    CONSTRAINT pk_allocation_history PRIMARY KEY (history_id),
    INDEX ix_ah_date_bus (cal_date, bus_id)
) ENGINE=InnoDB COMMENT='Append-only audit trail; maintained by triggers (no FKs so history survives deletes)';

CREATE TABLE trip (
    trip_id             BIGINT UNSIGNED   NOT NULL AUTO_INCREMENT,
    cal_date            DATE              NOT NULL,
    bus_id              INT UNSIGNED      NOT NULL,
    route_id            SMALLINT UNSIGNED NOT NULL,
    direction           ENUM('FROM_TTMC','TO_TTMC') NOT NULL,
    driver_id           INT UNSIGNED      NOT NULL,
    conductor_id        INT UNSIGNED      NULL COMMENT 'NULL where the driver issues tickets',
    scheduled_departure TIME              NOT NULL,
    actual_departure    DATETIME          NULL,
    actual_arrival      DATETIME          NULL,
    total_boarded       SMALLINT UNSIGNED NOT NULL COMMENT 'passengers who boarded this trip',
    max_onboard         SMALLINT UNSIGNED NOT NULL COMMENT 'peak simultaneous load on this trip',
    CONSTRAINT pk_trip PRIMARY KEY (trip_id),
    CONSTRAINT fk_trip_allocation FOREIGN KEY (cal_date, bus_id, route_id)
               REFERENCES daily_allocation (cal_date, bus_id, route_id),
    CONSTRAINT fk_trip_driver    FOREIGN KEY (driver_id)    REFERENCES staff (staff_id),
    CONSTRAINT fk_trip_conductor FOREIGN KEY (conductor_id) REFERENCES staff (staff_id),
    CONSTRAINT ck_trip_load      CHECK (max_onboard <= total_boarded),
    CONSTRAINT ck_trip_times     CHECK (actual_arrival IS NULL OR actual_departure IS NULL
                                        OR actual_arrival > actual_departure),
    CONSTRAINT ck_trip_crew      CHECK (conductor_id IS NULL OR conductor_id <> driver_id),
    INDEX ix_trip_date_route (cal_date, route_id),
    INDEX ix_trip_bus_date   (bus_id, cal_date),
    INDEX ix_trip_route_date (route_id, cal_date, direction)
) ENGINE=InnoDB COMMENT='Standing passengers are derived in v_trip_load, never stored';

CREATE TABLE trip_ticket_summary (
    trip_id       BIGINT UNSIGNED   NOT NULL,
    fare_category ENUM('REGULAR','SHAKTI','PASS') NOT NULL,
    fare_slab_id  TINYINT UNSIGNED  NOT NULL,
    ticket_count  SMALLINT UNSIGNED NOT NULL,
    revenue_inr   DECIMAL(10,2)     NOT NULL COMMENT 'amount actually charged (fares are reconfigurable)',
    CONSTRAINT pk_trip_ticket_summary PRIMARY KEY (trip_id, fare_category, fare_slab_id),
    CONSTRAINT fk_tts_trip FOREIGN KEY (trip_id)      REFERENCES trip (trip_id) ON DELETE CASCADE,
    CONSTRAINT fk_tts_slab FOREIGN KEY (fare_slab_id) REFERENCES fare_slab (fare_slab_id),
    CONSTRAINT ck_tts_count   CHECK (ticket_count > 0),
    CONSTRAINT ck_tts_revenue CHECK (revenue_inr >= 0),
    INDEX ix_tts_slab (fare_slab_id)
) ENGINE=InnoDB COMMENT='Aggregated ticket records only (D4): per trip x fare category x fare slab';

-- ---------------------------------------------------------------------
--  Derived summaries (documented denormalisation, refreshed by procedures)
-- ---------------------------------------------------------------------

CREATE TABLE daily_route_demand (
    route_id          SMALLINT UNSIGNED NOT NULL,
    cal_date          DATE              NOT NULL,
    total_boarded     INT UNSIGNED      NOT NULL COMMENT 'ML target',
    trips_operated    SMALLINT UNSIGNED NOT NULL,
    buses_allocated   SMALLINT UNSIGNED NOT NULL,
    peak_max_onboard  SMALLINT UNSIGNED NOT NULL,
    standee_trips     INT UNSIGNED      NOT NULL COMMENT 'sum over trips of max(0, max_onboard - seats)',
    overcrowded_trips SMALLINT UNSIGNED NOT NULL COMMENT 'trips with at least one standee',
    refreshed_at      DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_daily_route_demand PRIMARY KEY (route_id, cal_date),
    CONSTRAINT fk_drd_route FOREIGN KEY (route_id) REFERENCES route (route_id),
    CONSTRAINT fk_drd_date  FOREIGN KEY (cal_date) REFERENCES calendar_date (cal_date),
    INDEX ix_drd_date (cal_date)
) ENGINE=InnoDB COMMENT='Summary of trip; refreshed by sp_refresh_daily_demand';

CREATE TABLE route_band_profile (
    route_id            SMALLINT UNSIGNED NOT NULL,
    band_id             TINYINT UNSIGNED  NOT NULL,
    direction           ENUM('FROM_TTMC','TO_TTMC') NOT NULL,
    demand_share        DECIMAL(7,6)      NOT NULL COMMENT 'h[r,b,dir]',
    critical_load_ratio DECIMAL(7,5)      NOT NULL COMMENT 'alpha[r,b,dir]',
    sample_days         SMALLINT UNSIGNED NOT NULL,
    window_start        DATE              NOT NULL,
    window_end          DATE              NOT NULL,
    refreshed_at        DATETIME          NOT NULL DEFAULT CURRENT_TIMESTAMP,
    CONSTRAINT pk_route_band_profile PRIMARY KEY (route_id, band_id, direction),
    CONSTRAINT fk_rbp_route FOREIGN KEY (route_id) REFERENCES route (route_id),
    CONSTRAINT fk_rbp_band  FOREIGN KEY (band_id)  REFERENCES time_band (band_id),
    CONSTRAINT ck_rbp_share CHECK (demand_share BETWEEN 0 AND 1),
    CONSTRAINT ck_rbp_alpha CHECK (critical_load_ratio BETWEEN 0 AND 1)
) ENGINE=InnoDB COMMENT='Historical band profile; refreshed by sp_refresh_route_profiles';
