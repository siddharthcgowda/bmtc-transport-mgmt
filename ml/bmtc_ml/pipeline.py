"""Train, evaluate, select and register demand-prediction models.

    python -m bmtc_ml train

Steps (docs/ML_METHODOLOGY.md):
 1. Read observed daily demand from MySQL and build leakage-safe features.
 2. Chronological splits: train Jul-Sep, validation Oct, test Nov.
 3. Tune Random Forest and Gradient Boosting on the validation month; evaluate baselines.
 4. Choose the deployed model by validation MAE (never by test results).
 5. Refit the tuned models on train + validation; evaluate once on the test month.
 6. Save artifacts; register every model in `model_version`; store test-period predictions
    in `demand_prediction`; write one `ml_runs` document to MongoDB (after MySQL commits).
 7. Forecast the next day after the data with the deployed model.
"""

from __future__ import annotations

import json
import uuid
from datetime import datetime, timedelta, timezone
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
from sklearn.inspection import permutation_importance

from . import report
from .common import REPO, load_config, mongo_db, mysql_conn, read_history, read_routes
from .features import FEATURES, TARGET, build_features, select
from .models import ALGORITHM_NAMES, SameWeekdayMean, SeasonalNaive, fit_model, grid, metrics, metrics_by


def _interval(cfg, y, p) -> dict:
    """Relative-error quantiles from out-of-sample predictions (validation month)."""
    rel = (np.asarray(y, float) - np.asarray(p, float)) / np.asarray(p, float)
    lo, hi = np.quantile(rel, cfg["interval_quantiles"])
    return {"rel_lower": float(min(lo, 0.0)), "rel_upper": float(max(hi, 0.0))}


def train(cfg: dict | None = None, write: bool = True, database: str | None = None) -> dict:
    cfg = cfg or load_config()
    seed = cfg["seed"]
    cn = mysql_conn(database)
    history, routes = read_history(cn), read_routes(cn)
    frame = build_features(history, routes)
    sp = cfg["splits"]
    tr, va, te = (select(frame, sp[k]["start"], sp[k]["end"]) for k in ("train", "validation", "test"))
    trva = pd.concat([tr, va], ignore_index=True)
    route_no = dict(zip(routes.route_id, routes.route_no))

    results: dict[str, dict] = {}

    # ---------------------------------------------------------------- baselines
    for b in (SeasonalNaive(), SameWeekdayMean()):
        pv, pt = b.predict(va), b.predict(te)
        results[b.name] = {"kind": "baseline", "algorithm": b.algorithm, "params": {}, "model": b,
                           "validation": metrics(va[TARGET], pv), "interval": _interval(cfg, va[TARGET], pv),
                           "test_pred": pt}

    # ---------------------------------------------------------------- learned models: tune on validation
    for kind in ("random_forest", "gradient_boosting"):
        trials = []
        for params in grid(cfg["models"][kind]):
            m = fit_model(kind, params, seed, tr[FEATURES], tr[TARGET])
            pv = m.predict(va[FEATURES])
            trials.append({"params": params, "validation": metrics(va[TARGET], pv), "model": m, "pv": pv})
        best = min(trials, key=lambda t: (t["validation"]["mae"], json.dumps(t["params"], sort_keys=True)))
        imp = permutation_importance(best["model"], va[FEATURES], va[TARGET], scoring="neg_mean_absolute_error",
                                     n_repeats=5, random_state=seed)
        final = fit_model(kind, best["params"], seed, trva[FEATURES], trva[TARGET])
        results[kind] = {
            "kind": kind, "algorithm": ALGORITHM_NAMES[kind], "params": best["params"], "model": final,
            "validation": best["validation"], "interval": _interval(cfg, va[TARGET], best["pv"]),
            "test_pred": final.predict(te[FEATURES]),
            "tuning": [{"params": t["params"], "validation_mae": t["validation"]["mae"]} for t in trials],
            "importance": sorted(({"feature": f, "importance": float(v)}
                                  for f, v in zip(FEATURES, imp.importances_mean)),
                                 key=lambda d: -d["importance"]),
        }

    # ---------------------------------------------------------------- selection (validation only)
    learned = [k for k in results if results[k]["kind"] != "baseline"]
    selected = min(learned, key=lambda k: results[k]["validation"]["mae"])

    # ---------------------------------------------------------------- test evaluation
    te = te.copy()
    te["route_no"] = te.route_id.map(route_no)
    te["segment"] = np.where(te.is_weekend == 1, "weekend", "weekday")
    for name, res in results.items():
        te[f"pred_{name}"] = res["test_pred"]
        res["test"] = metrics(te[TARGET], res["test_pred"])
        res["test_by_route"] = metrics_by(te, f"pred_{name}", "route_no").to_dict("records")
        res["test_by_segment"] = metrics_by(te, f"pred_{name}", "segment").to_dict("records")

    run = {
        "run_id": str(uuid.uuid4()),
        "created_at": datetime.now(timezone.utc).replace(microsecond=0),
        "selected": selected,
        "splits": {k: {"start": str(v["start"]), "end": str(v["end"]),
                       "rows": int(len({"train": tr, "validation": va, "test": te}[k]))} for k, v in sp.items()},
        "features": FEATURES,
        "results": results,
        "test_frame": te,
        "data_end": str(history.cal_date.max().date()),
    }
    if write:
        _persist(cfg, run, routes, database)
    report.write(run, routes)
    cn.close()
    return run


def _persist(cfg: dict, run: dict, routes: pd.DataFrame, database: str | None) -> None:
    art = REPO / cfg["artifacts_dir"] / run["run_id"]
    art.mkdir(parents=True, exist_ok=True)
    results, te = run["results"], run["test_frame"]
    sp = cfg["splits"]
    fit_start, fit_end = sp["train"]["start"], sp["validation"]["end"]

    cn = mysql_conn(database)
    cur = cn.cursor()
    version_ids = {}
    for name, res in results.items():
        if res["kind"] == "baseline":
            path = f"builtin:{name}"
        else:
            path = str((art / f"{name}.joblib").relative_to(REPO))
            joblib.dump({"model": res["model"], "features": FEATURES, "params": res["params"],
                         "interval": res["interval"], "kind": name, "run_id": run["run_id"]}, art / f"{name}.joblib")
        t = res["test"]
        cur.execute("""INSERT INTO model_version (algorithm, train_start, train_end, mae, rmse, wape, r2,
                                                  artifact_path, mongo_run_id)
                       VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s)""",
                    (res["algorithm"], fit_start, fit_end, round(t["mae"], 3), round(t["rmse"], 3),
                     round(t["wape"], 5), round(t["r2"], 5), path, run["run_id"]))
        version_ids[name] = cur.lastrowid
        lo, hi = res["interval"]["rel_lower"], res["interval"]["rel_upper"]
        rows = [(int(r.route_id), r.cal_date.date(), version_ids[name], round(float(p), 1),
                 round(float(p) * (1 + lo), 1), round(float(p) * (1 + hi), 1))
                for r, p in zip(te.itertuples(), res["test_pred"])]
        cur.executemany("""INSERT INTO demand_prediction (route_id, cal_date, model_version_id, predicted_demand,
                                                          lower_bound, upper_bound) VALUES (%s,%s,%s,%s,%s,%s)""", rows)
    cn.commit()
    cn.close()
    run["version_ids"] = version_ids

    # MongoDB run document (after MySQL has committed; run_id links the two stores)
    sel = run["selected"]
    doc = {
        "run_id": run["run_id"],
        "model_version_id": int(version_ids[sel]),
        "algorithm": results[sel]["algorithm"],
        "created_at": run["created_at"],
        "train_window": {"start": datetime.combine(fit_start, datetime.min.time()),
                         "end": datetime.combine(fit_end, datetime.min.time())},
        "hyperparameters": {k: results[k]["params"] for k in results if results[k]["kind"] != "baseline"},
        "features": FEATURES,
        "metrics": {name: {"model_version_id": int(version_ids[name]), "algorithm": res["algorithm"],
                           "validation": res["validation"], "test": res["test"],
                           "test_by_segment": res["test_by_segment"], "test_by_route": res["test_by_route"],
                           "interval": res["interval"]}
                    for name, res in results.items()},
        "feature_importances": results[sel]["importance"],
        "baselines": {n: results[n]["test"] for n in results if results[n]["kind"] == "baseline"},
        "tuning": {k: results[k]["tuning"] for k in results if "tuning" in results[k]},
        "selection_rule": "lowest validation MAE among learned models",
        "splits": run["splits"],
    }
    client, mdb = mongo_db(database)
    try:
        mdb.ml_runs.insert_one(doc)
    finally:
        client.close()

    meta = {k: v for k, v in doc.items() if k != "_id"}
    (art / "run.json").write_text(json.dumps(meta, indent=2, default=str) + "\n")
    te.drop(columns=[c for c in te.columns if c not in ["route_id", "route_no", "cal_date", TARGET]
                     and not c.startswith("pred_")]).to_csv(art / "test_predictions.csv", index=False)
    registry = {"run_id": run["run_id"], "selected": sel, "model_version_id": int(version_ids[sel]),
                "artifact": str((art / f"{sel}.joblib").relative_to(REPO)),
                "versions": {k: int(v) for k, v in version_ids.items()}}
    (REPO / cfg["artifacts_dir"] / "registry.json").write_text(json.dumps(registry, indent=2) + "\n")
