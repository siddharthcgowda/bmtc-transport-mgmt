# Entity–Relationship Diagram

Rendered automatically by GitHub (Mermaid). Source of truth: `db/mysql/init/01_schema.sql`.
Crow's-foot notation: `||` exactly one, `o|` zero or one, `}o` zero or more, `}|` one or more.

## Core: network, fleet and operations

```mermaid
erDiagram
    SERVICE_POLICY ||--o{ ROUTE : "governs"
    STOP ||--o{ ROUTE : "origin (TTMC)"
    STOP ||--o{ ROUTE : "destination"
    STOP ||--o{ ROUTE_STOP : "served at"
    ROUTE ||--|{ ROUTE_STOP : "ordered pattern"
    ROUTE ||--o{ TIMETABLE : "scheduled"
    ROUTE ||--o{ ROUTE_BUS_TYPE_COMPAT : ""
    BUS_TYPE ||--o{ ROUTE_BUS_TYPE_COMPAT : ""
    BUS_TYPE ||--o{ BUS : "model of"
    DEPOT ||--o{ BUS : "houses"
    DEPOT ||--o{ STAFF : "employs"
    STOP |o--o{ DEPOT : "located at"
    BUS ||--o{ BUS_AVAILABILITY : ""
    CALENDAR_DATE ||--o{ BUS_AVAILABILITY : ""
    BUS ||--o{ MAINTENANCE_RECORD : ""
    CALENDAR_DATE ||--o{ DAILY_ALLOCATION : ""
    BUS ||--o{ DAILY_ALLOCATION : "one route per day"
    ROUTE ||--o{ DAILY_ALLOCATION : ""
    DAILY_ALLOCATION ||--o{ TRIP : "operates"
    STAFF ||--o{ TRIP : "drives"
    STAFF |o--o{ TRIP : "conducts"
    TRIP ||--o{ TRIP_TICKET_SUMMARY : "ticket aggregates"
    FARE_SLAB ||--o{ TRIP_TICKET_SUMMARY : "priced by"

    SERVICE_POLICY {
        varchar service_type PK
        smallint max_headway_min
        decimal default_reserve_fraction
    }
    STOP {
        int stop_id PK
        varchar gtfs_stop_id UK
        varchar stop_name
        bool is_ttmc
    }
    ROUTE {
        smallint route_id PK
        varchar route_no UK
        varchar service_type FK
        decimal round_trip_min
        decimal layover_min
    }
    ROUTE_STOP {
        smallint route_id PK
        enum direction PK
        smallint stop_sequence PK
        int stop_id FK "UNIQUE per route+direction"
    }
    BUS_TYPE {
        smallint bus_type_id PK
        smallint seating_capacity
        smallint rated_capacity
        smallint crush_capacity
    }
    BUS {
        int bus_id PK
        varchar registration_no UK
        smallint bus_type_id FK
        enum lifecycle
    }
    CALENDAR_DATE {
        date cal_date PK
        tinyint day_of_week "generated"
        bool is_weekend "generated"
    }
    DAILY_ALLOCATION {
        date cal_date PK
        int bus_id PK
        smallint route_id FK
        enum source
    }
    TRIP {
        bigint trip_id PK
        date cal_date FK
        int bus_id FK
        smallint route_id FK
        enum direction
        smallint total_boarded
        smallint max_onboard
    }
    TRIP_TICKET_SUMMARY {
        bigint trip_id PK
        enum fare_category PK
        tinyint fare_slab_id PK
        smallint ticket_count
        decimal revenue_inr
    }
    FARE_SLAB {
        tinyint fare_slab_id PK
        smallint min_intervals UK
        smallint max_intervals "NULL = open-ended"
        decimal fare_inr "synthetic"
    }
```

## Decision support: predictions, recommendations, audit

```mermaid
erDiagram
    MODEL_VERSION ||--o{ DEMAND_PREDICTION : "produced"
    ROUTE ||--o{ DEMAND_PREDICTION : ""
    CALENDAR_DATE ||--o{ DEMAND_PREDICTION : "target date"
    MODEL_VERSION |o--o{ ALLOCATION_RECOMMENDATION : "based on"
    CALENDAR_DATE ||--o{ ALLOCATION_RECOMMENDATION : "target date"
    APP_USER |o--o{ ALLOCATION_RECOMMENDATION : "creates / reviews"
    ALLOCATION_RECOMMENDATION ||--o{ RECOMMENDATION_LINE : "bus -> route"
    ALLOCATION_RECOMMENDATION ||--o{ RECOMMENDATION_ROUTE_SUMMARY : "per-route comparison"
    BUS ||--o{ RECOMMENDATION_LINE : ""
    ROUTE ||--o{ RECOMMENDATION_LINE : ""
    ROUTE ||--o{ RECOMMENDATION_ROUTE_SUMMARY : ""
    ALLOCATION_RECOMMENDATION |o--o{ DAILY_ALLOCATION : "approved into"
    APP_USER |o--o{ DAILY_ALLOCATION : "assigned by"
    ROUTE ||--o{ DAILY_ROUTE_DEMAND : "summary"
    CALENDAR_DATE ||--o{ DAILY_ROUTE_DEMAND : ""
    ROUTE ||--o{ ROUTE_BAND_PROFILE : "h, alpha"
    TIME_BAND ||--o{ ROUTE_BAND_PROFILE : ""

    ALLOCATION_RECOMMENDATION {
        int recommendation_id PK
        date target_date FK
        enum status
        char mongo_run_id
    }
    RECOMMENDATION_LINE {
        int recommendation_id PK
        int bus_id PK
        smallint route_id FK
    }
    DAILY_ROUTE_DEMAND {
        smallint route_id PK
        date cal_date PK
        int total_boarded
        int standee_trips
    }
    ROUTE_BAND_PROFILE {
        smallint route_id PK
        tinyint band_id PK
        enum direction PK
        decimal demand_share
        decimal critical_load_ratio
    }
```

`ALLOCATION_HISTORY` (trigger-maintained audit log) deliberately has **no foreign keys** so the
history survives deletions; it is omitted from the diagrams.

## Cross-store references (MySQL ↔ MongoDB)

| MySQL column | MongoDB document | Integrity |
|---|---|---|
| `allocation_recommendation.mongo_run_id` | `optimization_runs.run_id` | MySQL committed first; Mongo write idempotent |
| `model_version.mongo_run_id` | `ml_runs.run_id` | same |
| `route.route_id`, `bus.bus_id`, `trip.trip_id` | `complaints.refs.*` | validated by the backend before insert |

## Fare calculation path (D14)

`fn_journey_fare(route, direction, boarding stop, destination stop)` reads the two positions from
`ROUTE_STOP` (same route and direction), computes `intervals = seq(destination) − seq(boarding)`,
and looks up the covering `FARE_SLAB`. No fare is stored per route or per stop.
