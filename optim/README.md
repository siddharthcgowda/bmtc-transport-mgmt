# optim/

Bus-to-route allocation optimizer (Milestone 4). Method: [`docs/OPTIMIZER_METHODOLOGY.md`](../docs/OPTIMIZER_METHODOLOGY.md);
latest results: [`docs/OPTIMIZER_REPORT.md`](../docs/OPTIMIZER_REPORT.md).

| Path | Contents |
|---|---|
| `config.yaml` | reserve floor, profile window, trip-load quantiles, solver settings, backtest period |
| `bmtc_optim/model.py` | the two-stage ILP (PuLP + CBC), standee evaluation, greedy benchmark (no database) |
| `bmtc_optim/data.py` | builds a problem from MySQL (predictions, fleet, policy, profiles) and MongoDB (deployed model) |
| `bmtc_optim/store.py` | stores a PENDING recommendation (MySQL, one transaction) and its explanation (MongoDB) |
| `bmtc_optim/backtest.py` | validation against current practice, with an independent passenger re-simulation |
| `bmtc_optim/report.py` | writes `docs/OPTIMIZER_REPORT.md` |
| `tests/` | priorities, constraints, Stage 2, uneven loading, greedy equivalence, no writes to `daily_allocation` |
| `artifacts/` | backtest output (git-ignored) |

## Usage

Requires the loaded dataset (Milestone 2), a trained model (Milestone 3) and running databases.

```bash
pip install -r optim/requirements.txt          # pins PuLP 2.9.0, which bundles the CBC solver
cd optim
python -m bmtc_optim recommend --date 2026-12-01            # store a PENDING recommendation
python -m bmtc_optim recommend --date 2026-12-01 --dry-run  # solve and explain only
python -m bmtc_optim backtest                               # ~2 min: validation + report
```

The optimizer **never changes `daily_allocation`**. An administrator applies a recommendation
with `CALL sp_approve_recommendation(<recommendation_id>, <admin_user_id>)`.
