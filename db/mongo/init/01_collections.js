// =====================================================================
//  01_collections.js : MongoDB collections, JSON-schema validators, indexes
//  Runs once on first start of an empty volume (docker-entrypoint-initdb.d),
//  in the database named by MONGO_INITDB_DATABASE. Can also be run manually:
//      mongosh "<uri>/bmtc_ttmc" db/mongo/init/01_collections.js
//  Idempotent: existing collections have their validator updated.
// =====================================================================

const dbName = (typeof process !== "undefined" && process.env.MONGO_INITDB_DATABASE) || db.getName();
const target = db.getSiblingDB(dbName);

function ensure(name, schema) {
  const opts = { validator: { $jsonSchema: schema }, validationLevel: "strict", validationAction: "error" };
  if (target.getCollectionNames().includes(name)) {
    target.runCommand(Object.assign({ collMod: name }, opts));
  } else {
    target.createCollection(name, opts);
  }
}

// ---------------------------------------------------------------------
// complaints — passenger complaints and feedback (D5, D10)
// References (route_id, bus_id, trip_id) are validated against MySQL by
// the backend before insert; MongoDB cannot enforce cross-store FKs.
// ---------------------------------------------------------------------
const STATUSES = ["OPEN", "IN_PROGRESS", "RESOLVED", "REJECTED"];
ensure("complaints", {
  bsonType: "object",
  required: ["tracking_code", "kind", "category", "description", "status", "status_history",
             "created_at", "data_origin"],
  additionalProperties: true,
  properties: {
    tracking_code: { bsonType: "string", pattern: "^CMP-[0-9]{8}-[A-Z0-9]{6}$" },
    kind:          { enum: ["COMPLAINT", "FEEDBACK"] },
    category: {
      enum: ["OVERCROWDING", "DELAY", "SKIPPED_STOP", "STAFF_BEHAVIOUR", "BUS_CONDITION",
             "CLEANLINESS", "SAFETY", "FARE_TICKETING", "OTHER"]
    },
    description:   { bsonType: "string", minLength: 10, maxLength: 2000 },
    rating:        { bsonType: "int", minimum: 1, maximum: 5 },
    status:        { enum: STATUSES },
    refs: {
      bsonType: "object",
      additionalProperties: false,
      properties: {
        route_id: { bsonType: "int", minimum: 1 },
        route_no: { bsonType: "string" },
        bus_id:   { bsonType: "int", minimum: 1 },
        trip_id:  { bsonType: ["int", "long"], minimum: 1 },
        stop_id:  { bsonType: "int", minimum: 1 }
      }
    },
    incident_at:   { bsonType: "date" },
    details:       { bsonType: "object", description: "category-specific fields" },
    contact: {
      bsonType: "object",
      additionalProperties: false,
      properties: {
        name:  { bsonType: "string", maxLength: 80 },
        phone: { bsonType: "string", pattern: "^[0-9+ -]{7,20}$" },
        email: { bsonType: "string", pattern: "^[^@\\s]+@[^@\\s]+\\.[^@\\s]+$" }
      }
    },
    status_history: {
      bsonType: "array",
      minItems: 1,
      items: {
        bsonType: "object",
        required: ["status", "at"],
        properties: {
          status: { enum: STATUSES },
          at:     { bsonType: "date" },
          by_user_id: { bsonType: "int" },
          note:   { bsonType: "string", maxLength: 1000 }
        }
      }
    },
    created_at:  { bsonType: "date" },
    updated_at:  { bsonType: "date" },
    data_origin: { enum: ["synthetic", "user_submitted"] }
  }
});
target.complaints.createIndex({ tracking_code: 1 }, { unique: true });
target.complaints.createIndex({ status: 1, created_at: -1 });
target.complaints.createIndex({ "refs.route_id": 1, created_at: -1 });
target.complaints.createIndex({ category: 1 });

// ---------------------------------------------------------------------
// ml_runs — one document per training run (schema varies by algorithm)
// ---------------------------------------------------------------------
ensure("ml_runs", {
  bsonType: "object",
  required: ["run_id", "algorithm", "created_at", "train_window", "metrics"],
  properties: {
    run_id:           { bsonType: "string", pattern: "^[0-9a-f-]{36}$" },
    model_version_id: { bsonType: "int", minimum: 1 },
    algorithm:        { bsonType: "string" },
    created_at:       { bsonType: "date" },
    train_window: {
      bsonType: "object",
      required: ["start", "end"],
      properties: { start: { bsonType: "date" }, end: { bsonType: "date" } }
    },
    hyperparameters: { bsonType: "object" },
    features:        { bsonType: "array", items: { bsonType: "string" } },
    metrics:         { bsonType: "object", description: "per split / per segment metrics" },
    feature_importances: {
      bsonType: "array",
      items: {
        bsonType: "object",
        required: ["feature", "importance"],
        properties: { feature: { bsonType: "string" }, importance: { bsonType: "double" } }
      }
    },
    baselines: { bsonType: "object" }
  }
});
target.ml_runs.createIndex({ run_id: 1 }, { unique: true });
target.ml_runs.createIndex({ model_version_id: 1 });

// ---------------------------------------------------------------------
// optimization_runs — full explanation of a recommendation
// run_id is stored in allocation_recommendation.mongo_run_id (MySQL).
// ---------------------------------------------------------------------
ensure("optimization_runs", {
  bsonType: "object",
  required: ["run_id", "recommendation_id", "target_date", "created_at", "solver", "routes"],
  properties: {
    run_id:            { bsonType: "string", pattern: "^[0-9a-f-]{36}$" },
    recommendation_id: { bsonType: "int", minimum: 1 },
    target_date:       { bsonType: "date" },
    created_at:        { bsonType: "date" },
    parameters:        { bsonType: "object" },
    solver: {
      bsonType: "object",
      required: ["name", "stage1_status", "stage2_status"],
      properties: {
        name: { bsonType: "string" },
        stage1_status: { bsonType: "string" },
        stage2_status: { bsonType: "string" },
        stage1_objective: { bsonType: ["double", "int"] },
        runtime_s: { bsonType: ["double", "int"] }
      }
    },
    routes: {
      bsonType: "array",
      items: {
        bsonType: "object",
        required: ["route_id", "bands"],
        properties: {
          route_id: { bsonType: "int" },
          bands: {
            bsonType: "array",
            items: {
              bsonType: "object",
              required: ["band_id", "direction", "expected_load", "seat_trips", "standee_trips"],
              properties: {
                band_id:       { bsonType: "int" },
                direction:     { enum: ["FROM_TTMC", "TO_TTMC"] },
                expected_load: { bsonType: ["double", "int"], minimum: 0 },
                seat_trips:    { bsonType: ["double", "int"], minimum: 0 },
                standee_trips: { bsonType: ["double", "int"], minimum: 0 }
              }
            }
          },
          marginal_benefit_next_bus: { bsonType: ["double", "int"] }
        }
      }
    },
    what_if: { bsonType: "array" }
  }
});
target.optimization_runs.createIndex({ run_id: 1 }, { unique: true });
target.optimization_runs.createIndex({ recommendation_id: 1 });
target.optimization_runs.createIndex({ target_date: -1 });

// ---------------------------------------------------------------------
// event_logs — append-only operational / audit events
// ---------------------------------------------------------------------
ensure("event_logs", {
  bsonType: "object",
  required: ["event_type", "at", "actor"],
  properties: {
    event_type: { bsonType: "string", pattern: "^[a-z]+(\\.[a-z_]+)+$" },
    at:         { bsonType: "date" },
    actor: {
      bsonType: "object",
      required: ["kind"],
      properties: {
        kind:    { enum: ["admin", "passenger", "system"] },
        user_id: { bsonType: "int" }
      }
    },
    payload: { bsonType: "object" }
  }
});
target.event_logs.createIndex({ at: -1 });
target.event_logs.createIndex({ event_type: 1, at: -1 });

print(`MongoDB collections ready in ${dbName}: ` + target.getCollectionNames().sort().join(", "));
