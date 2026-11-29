# datagen/

Reproducible synthetic data generator — **Milestone 2**.

Driven by a single `config.yaml` and one global seed (`DATAGEN_SEED`). Produces six months
(1 Jun – 30 Nov 2026) of interconnected operational records, a validation report and bulk-load
files. Output goes to `datagen/output/` (git-ignored). Methodology:
[`docs/ARCHITECTURE.md`](../docs/ARCHITECTURE.md) §4.
