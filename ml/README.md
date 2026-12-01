# ml/

Daily route demand prediction (Milestone 3). Method: [`docs/ML_METHODOLOGY.md`](../docs/ML_METHODOLOGY.md);
latest results: [`docs/ML_REPORT.md`](../docs/ML_REPORT.md).

| Path | Contents |
|---|---|
| `config.yaml` | seed, chronological splits, hyperparameter grids, interval quantiles |
| `bmtc_ml/common.py` | configuration, MySQL / MongoDB connections, reading history and route attributes |
| `bmtc_ml/features.py` | leakage-safe feature engineering (16 features, forecast origin d−1) |
| `bmtc_ml/models.py` | two baselines, Random Forest, HistGradientBoosting, metrics |
| `bmtc_ml/pipeline.py` | tune → select (validation) → refit → test → register (MySQL + MongoDB) |
| `bmtc_ml/predict.py` | one-day-ahead forecast with the deployed model |
| `bmtc_ml/report.py` | writes `docs/ML_REPORT.md` |
| `tests/` | leakage, feature, split, baseline, metric, reproducibility and forecasting tests (no database) |
| `artifacts/` | trained models and run outputs (git-ignored; recreated by `train`) |

## Usage

Requires the loaded synthetic dataset (`datagen`, Milestone 2) and running databases.

```bash
docker compose up -d
pip install -r ml/requirements.txt
cd ml
python -m bmtc_ml train                        # ~20 s
python -m bmtc_ml predict --date 2026-12-01
```

Each `train` run registers new `model_version` rows and a new MongoDB `ml_runs` document (run
history is kept) and points `artifacts/registry.json` at the newly deployed model.
