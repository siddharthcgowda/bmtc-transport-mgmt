"""Command line (run from ml/):

    python -m bmtc_ml train                    # train, evaluate, register, write docs/ML_REPORT.md
    python -m bmtc_ml predict --date YYYY-MM-DD
"""

import argparse
from datetime import date, timedelta


def main() -> None:
    ap = argparse.ArgumentParser(prog="bmtc_ml")
    ap.add_argument("command", choices=["train", "predict"])
    ap.add_argument("--date", type=date.fromisoformat, help="target date for `predict`")
    a = ap.parse_args()
    if a.command == "train":
        from .pipeline import train
        from .predict import predict
        run = train()
        r = run["results"]
        for name in ("baseline_last_week", "baseline_4wk_mean", "random_forest", "gradient_boosting"):
            v, t = r[name]["validation"], r[name]["test"]
            print(f"{name:20s} val MAE {v['mae']:8.1f}  test MAE {t['mae']:8.1f}  RMSE {t['rmse']:8.1f}  "
                  f"R2 {t['r2']:.3f}  WAPE {t['wape']:.2%}")
        print(f"selected: {run['selected']} (model_version_id {run['version_ids'][run['selected']]})")
        nxt = date.fromisoformat(run["data_end"]) + timedelta(days=1)
        out = predict(nxt)
        print(f"forecast for {nxt}: {len(out)} routes, total {out.predicted_demand.sum():,.0f} passengers")
    else:
        from .predict import predict
        if not a.date:
            ap.error("predict needs --date")
        print(predict(a.date).to_string(index=False))


if __name__ == "__main__":
    main()
