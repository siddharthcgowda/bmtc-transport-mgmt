# Technical Handbook

[`BMTC_Technical_Handbook.pdf`](BMTC_Technical_Handbook.pdf) is a 162-page textbook and developer
handbook for this repository. It teaches the system from first principles to implementation detail.
It is organised in six parts and seven appendices:

| Part | Chapters |
|---|---|
| I Foundations | 1 The problem and the system · 2 Concepts you need first · 3 Architecture and repository tour |
| II The data layer | 4 The relational schema · 5 Normalisation · 6 Views, functions, procedures and triggers · 7 Transactions and concurrency · 8 MongoDB and indexing |
| III The data | 9 Reference data from GTFS · 10 The synthetic operations generator |
| IV Intelligence | 11 Demand forecasting with ML · 12 Bus allocation with integer linear programming |
| V The application | 13 The Flask API · 14 The React frontend · 15 Security |
| VI Engineering practice | 16 Testing · 17 Running the system · 18 Design decisions · 19 Limitations and future work |
| Appendices | A End-to-end trace · B Glossary · C API endpoints · D Database objects · E File index · F Answers to the review questions · G Command cheat sheet |

All operational figures in the book come from the **synthetic** dataset (see the README disclaimer).

## Rebuilding the PDF

The book is generated from Markdown-like sources in `source/content/` with ReportLab. Figures
come from matplotlib, and display math from matplotlib's mathtext.

```bash
pip install reportlab matplotlib pyyaml pillow numpy
cd docs/handbook/source
python figures.py                                    # optional: regenerate figs/*.png
python build.py ../BMTC_Technical_Handbook.pdf
```

The build needs the FreeFont and DejaVu TrueType fonts (`fonts-freefont-ttf`, `fonts-dejavu`
on Debian/Ubuntu). It creates `figs/shots/`, downscaled copies of `docs/screenshots`, and
`figs/math/`, the rendered formulas. Both are git-ignored caches.

## Viva briefing (19 pages)

[`BMTC_Viva_Briefing.pdf`](BMTC_Viva_Briefing.pdf) is a short summary to read before presenting
the project. It covers the pitch, the architecture, the database design (keys, schema tricks,
normalisation, triggers, the approval transaction, concurrency), forecasting, the optimizer, the
application and its tests, a 25-minute demo script, likely examiner questions with answers,
limitations and the key numbers. Its sources are in `briefing_source/`, and it reuses the
handbook's figures:

```bash
cd docs/handbook/briefing_source
python build.py ../BMTC_Viva_Briefing.pdf
```

## DBMS technical documentation (20 pages)

[`BMTC_DBMS_Technical_Documentation.pdf`](BMTC_DBMS_Technical_Documentation.pdf) is the master
reference for the database layer. It covers the architecture, a profile of all 27 MySQL tables
(columns, types, NULL rules, defaults, keys, CHECKs, indexes and a real example row), all
43 foreign keys and a complete ER diagram, the four MongoDB collections, synthetic data generation
and its rules, normalisation, constraints and validation, verified row counts, how ML and the
optimizer use the database, the design decisions, and a list of discrepancies between the
documentation and the implementation.

Every figure in it was measured on a fresh build of this repository (`docker compose up`,
`python -m bmtc_datagen all`, `python -m bmtc_ml train` and `predict`,
`python -m bmtc_optim recommend`). The sources are in `dbms_source/`:

- `extract_schema.py` reads the live MySQL and MongoDB servers into `data/schema_snapshot.json`.
  It needs the running databases and the `MYSQL_ROOT_PASSWORD`, `MONGO_INITDB_ROOT_USERNAME` and
  `MONGO_INITDB_ROOT_PASSWORD` environment variables.
- `gen.py` writes the schema and relationship sections and the Graphviz figures from that snapshot.
  It needs Graphviz (`dot`).
- `content/*.md` holds the hand-written sections, and `build.py` builds the PDF.

```bash
cd docs/handbook/dbms_source
python gen.py
python build.py ../BMTC_DBMS_Technical_Documentation.pdf
```
