-- =====================================================================
--  05_synthetic_defaults.sql : the ONE place where the project's synthetic
--  fleet-capacity and fare assumptions are configured.
--
--  *** These are illustrative SYNTHETIC assumptions for an academic project.
--  *** They are NOT official BMTC bus specifications or BMTC fare rules.
--
--  To experiment, edit the values below and rebuild the database
--  (docker compose down -v && docker compose up -d), or UPDATE the rows at
--  runtime. Every view, procedure and optimizer input reads them from here:
--    * standing passengers  = max(0, max_onboard - seating_capacity)  (v_trip_load)
--    * optimizer inputs     = seating / rated / crush capacity         (sp_available_buses)
--    * journey fare         = slab for the number of stop intervals    (fn_journey_fare)
-- =====================================================================

-- ---------------------------------------------------------------------
--  Fleet capacity profile (decision D12): ONE common bus type.
--    seating_capacity : maximum seated passengers           (40)
--    rated_capacity   : designed total passenger capacity   (60)
--    crush_capacity   : maximum operational passenger limit (80)
--  The schema enforces seating < rated < crush.
-- ---------------------------------------------------------------------
INSERT INTO bus_type (bus_type_id, model_name, length_m, fuel, is_ac,
                      seating_capacity, rated_capacity, crush_capacity, provenance)
VALUES (1, 'Common city bus (synthetic profile)', 12.0, 'DIESEL', FALSE,
        40, 60, 80, 'synthetic');

-- ---------------------------------------------------------------------
--  Stop-count fare slabs (decision D14), network-wide, in INR.
--  Fare depends only on the number of stop intervals travelled between the
--  boarding and destination stops on the same route and direction.
--  The last slab is open-ended (max_intervals = NULL).
-- ---------------------------------------------------------------------
INSERT INTO fare_slab (fare_slab_id, min_intervals, max_intervals, fare_inr, provenance) VALUES
    (1,  1,    3, 10.00, 'synthetic'),
    (2,  4,    7, 15.00, 'synthetic'),
    (3,  8,   12, 20.00, 'synthetic'),
    (4, 13,   18, 25.00, 'synthetic'),
    (5, 19,   25, 30.00, 'synthetic'),
    (6, 26, NULL, 35.00, 'synthetic');
