"""MongoDB collection validators and indexes."""

import uuid
from datetime import datetime, timezone

import pytest
from pymongo.errors import DuplicateKeyError, WriteError

NOW = datetime(2026, 6, 1, 9, 30, tzinfo=timezone.utc)


def complaint(**over):
    doc = {
        "tracking_code": "CMP-20260601-AB12CD",
        "kind": "COMPLAINT",
        "category": "OVERCROWDING",
        "description": "Bus was extremely crowded at the morning peak.",
        "status": "OPEN",
        "refs": {"route_id": 1, "route_no": "500-L"},
        "details": {"approx_standing": 30},
        "status_history": [{"status": "OPEN", "at": NOW}],
        "created_at": NOW,
        "data_origin": "user_submitted",
    }
    doc.update(over)
    return doc


def test_collections_exist_with_strict_validators(mdb):
    infos = {c["name"]: c for c in mdb.list_collections()}
    assert set(infos) >= {"complaints", "ml_runs", "optimization_runs", "event_logs"}
    for name in ("complaints", "ml_runs", "optimization_runs", "event_logs"):
        opts = infos[name]["options"]
        assert "$jsonSchema" in opts["validator"]
        assert opts["validationLevel"] == "strict" and opts["validationAction"] == "error"


def test_valid_complaint_accepted(mdb):
    mdb.complaints.insert_one(complaint())
    assert mdb.complaints.count_documents({}) == 1


@pytest.mark.parametrize("override", [
    {"category": "NOT_A_CATEGORY"},
    {"tracking_code": "12345"},
    {"description": "short"},
    {"status": "CLOSED"},
    {"rating": 9},
    {"refs": {"route_id": 1, "unexpected": True}},
    {"contact": {"email": "not-an-email"}},
    {"status_history": []},
    {"data_origin": "made_up"},
])
def test_invalid_complaints_rejected(mdb, override):
    with pytest.raises(WriteError):
        mdb.complaints.insert_one(complaint(**override))


def test_missing_required_field_rejected(mdb):
    doc = complaint()
    del doc["created_at"]
    with pytest.raises(WriteError):
        mdb.complaints.insert_one(doc)


def test_tracking_code_unique(mdb):
    mdb.complaints.insert_one(complaint())
    with pytest.raises(DuplicateKeyError):
        mdb.complaints.insert_one(complaint())


def test_validator_applies_to_updates(mdb):
    mdb.complaints.insert_one(complaint())
    with pytest.raises(WriteError):
        mdb.complaints.update_one({}, {"$set": {"status": "DONE"}})
    mdb.complaints.update_one({}, {"$set": {"status": "RESOLVED"},
                                   "$push": {"status_history": {"status": "RESOLVED", "at": NOW, "by_user_id": 1}}})


def test_category_specific_details_are_flexible(mdb):
    mdb.complaints.insert_one(complaint(tracking_code="CMP-20260601-AAAAAA", category="DELAY",
                                        details={"waited_minutes": 25, "expected_at": "08:10"}))
    mdb.complaints.insert_one(complaint(tracking_code="CMP-20260601-BBBBBB", category="BUS_CONDITION",
                                        details={"issue": "broken seat", "seat_row": 4}))
    assert mdb.complaints.count_documents({}) == 2


def run_doc(direction="FROM_TTMC"):
    return {
        "run_id": str(uuid.uuid4()), "recommendation_id": 1, "target_date": NOW, "created_at": NOW,
        "solver": {"name": "CBC", "stage1_status": "Optimal", "stage2_status": "Optimal", "stage1_objective": 12.5},
        "routes": [{"route_id": 1, "marginal_benefit_next_bus": 3.0,
                    "bands": [{"band_id": 2, "direction": direction, "expected_load": 900.0,
                               "seat_trips": 880, "standee_trips": 20.0}]}],
    }


def test_optimization_run_validation(mdb):
    mdb.optimization_runs.insert_one(run_doc())
    with pytest.raises(WriteError):
        mdb.optimization_runs.insert_one(run_doc(direction="NORTH"))
    bad = run_doc()
    bad["routes"][0]["bands"][0]["standee_trips"] = -1
    with pytest.raises(WriteError):
        mdb.optimization_runs.insert_one(bad)


def test_ml_run_validation(mdb):
    doc = {"run_id": str(uuid.uuid4()), "algorithm": "RandomForestRegressor", "created_at": NOW,
           "train_window": {"start": NOW, "end": NOW}, "metrics": {"test": {"mae": 120.5}},
           "feature_importances": [{"feature": "dow", "importance": 0.31}]}
    mdb.ml_runs.insert_one(doc)
    doc2 = dict(doc, run_id="not-a-uuid")
    doc2.pop("_id", None)
    with pytest.raises(WriteError):
        mdb.ml_runs.insert_one(doc2)


def test_event_log_validation(mdb):
    mdb.event_logs.insert_one({"event_type": "recommendation.approved", "at": NOW,
                               "actor": {"kind": "admin", "user_id": 1}, "payload": {"recommendation_id": 1}})
    with pytest.raises(WriteError):
        mdb.event_logs.insert_one({"event_type": "Approved!", "at": NOW, "actor": {"kind": "admin"}})
    with pytest.raises(WriteError):
        mdb.event_logs.insert_one({"event_type": "x.y", "at": NOW, "actor": {"kind": "robot"}})


def test_indexes_present(mdb):
    assert any(ix.get("unique") and list(ix["key"]) == ["tracking_code"]
               for ix in mdb.complaints.list_indexes())
    assert any(ix.get("unique") and list(ix["key"]) == ["run_id"]
               for ix in mdb.optimization_runs.list_indexes())
