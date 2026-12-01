# datagen/

Reproducible synthetic data generator (Milestone 2). Produces six months (1 Jun – 30 Nov 2026)
of interconnected operational data for the 20 reference routes and loads it into MySQL and
MongoDB. Design and assumptions: [`docs/SYNTHETIC_DATA_DESIGN.md`](../docs/SYNTHETIC_DATA_DESIGN.md).
Latest validation: [`docs/DATA_VALIDATION_REPORT.md`](../docs/DATA_VALIDATION_REPORT.md).

| Path | Contents |
|---|---|
| `config.yaml` | All generator parameters (seed, policy, demand, operations, tickets, complaints). Synthetic assumptions. |
| `bmtc_datagen/common.py` | Config, seeding, reading the synthetic defaults (`05_synthetic_defaults.sql`) and reference data |
| `bmtc_datagen/demand.py` | Daily demand model, time-of-day intensity, boarding and destination weights |
| `bmtc_datagen/fleet.py` | Fleet, staff, maintenance, "current practice" allocation planner, crew roster |
| `bmtc_datagen/simulate.py` | Trip schedule and stop-level passenger simulation with crush capacity and waiting |
| `bmtc_datagen/generate.py` | Orchestration, tickets, complaints, output files and manifest |
| `bmtc_datagen/load.py` | Bulk load into MySQL (triggers active) and MongoDB |
| `bmtc_datagen/validate.py` | 39 consistency and realism checks; writes the validation report |
| `tests/` | Generator unit tests (no database needed) |

## Usage (from the repository root)

```bash
docker compose up -d                          # MySQL + MongoDB
pip install -r datagen/requirements.txt
cd datagen
python -m bmtc_datagen all                    # generate (~40 s) + load (~2 min) + validate
```

Individual steps: `python -m bmtc_datagen generate | load | validate`. Use `--days 14` for a
quick pilot run.

Output goes to `datagen/output/` (git-ignored, about 215 MB) and is fully reproducible from the seed.
The same seed always produces byte-identical files, whatever the number of worker processes.
The loader empties the operational tables first, so it can be re-run safely. It keeps the
synthetic defaults (`bus_type`, `fare_slab`) and checks that they match what the generator used.

`output/_demand_truth.csv` holds the generator's latent expected demand. It is for validation
only and must **not** be used as an ML feature.
