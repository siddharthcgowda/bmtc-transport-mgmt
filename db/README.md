# db/

| Path | Contents |
|---|---|
| `mysql/init/01_schema.sql` | Tables, keys, CHECK / UNIQUE / FK constraints, generated columns |
| `mysql/init/02_views.sql` | Read models (`v_trip_load`, `v_fleet_status`, `v_route_min_service`, …) |
| `mysql/init/03_triggers.sql` | Cross-table rules (allocation validity, frozen recommendations, time bands, crew roles, maintenance) and the audit trail |
| `mysql/init/04_procedures.sql` | `sp_approve_recommendation`, `sp_swap_buses`, `sp_refresh_*`, `sp_min_service`, `sp_available_buses`, `sp_routes_between_stops`, `sp_quote_fare`; fare functions `fn_stop_intervals`, `fn_journey_fare` |
| `mysql/init/05_synthetic_defaults.sql` | **The one place to configure synthetic assumptions:** the common bus type (seating 40 / rated 60 / crush 80) and the stop-count fare slabs. Not BMTC specifications or fare rules. |
| `mongo/init/01_collections.js` | Collections with strict `$jsonSchema` validators and indexes |
| `demo/sql_demo.sql` · `demo/run_demo.py` | SQL demonstration script (joins, views, functions, procedures, window functions, triggers, constraints, a transaction) and its runner, which prints every result and rolls back: `python db/demo/run_demo.py` |
| `tests/` | pytest suite: structure / normalization, constraints, triggers, procedures, views, transactions, fare model, synthetic defaults, MongoDB validation |

Files in `mysql/init/` and `mongo/init/` are mounted at `/docker-entrypoint-initdb.d` and run in
alphabetical order **on the first start of an empty volume only**. To rebuild from scratch:

```bash
docker compose down -v && docker compose up -d
```

Design documentation: [`docs/ER_DIAGRAM.md`](../docs/ER_DIAGRAM.md),
[`docs/NORMALIZATION.md`](../docs/NORMALIZATION.md), [`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) §3.

## Tests

```bash
docker compose up -d
pip install -r db/tests/requirements.txt
python -m pytest db/tests        # from the repository root
```

The suite creates a separate `bmtc_test` database in MySQL and MongoDB, applies the init scripts,
resets to a small hand-checkable baseline before every test, and drops the test databases at the
end. It never touches `bmtc_ttmc`.
