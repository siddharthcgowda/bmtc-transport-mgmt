# reference/

Real-world reference data about BMTC routes that originate from or terminate at
Banashankari TTMC (Milestone 1b). **Kept strictly separate from synthetic operational data**,
which is produced by `datagen/` in Milestone 2.

| Path | Contents |
|---|---|
| `SOURCES.md` | Source register, selection rule (scheduled frequency), TTMC identification (D15), exclusions (D13) |
| `data/routes.csv` | 20 selected routes: service type, terminals, distance, running time, trips per direction and day type |
| `data/stops.csv` | 767 stops on the selected routes, with coordinates |
| `data/route_stops.csv` | Ordered stop pattern per route and direction |
| `data/timetable.csv` | Scheduled departures per route, direction and day type |
| `data/fares_ttmc.csv` | Published fare between the TTMC and each stop (context only; the project's fare model is synthetic, D14) |
| `data/route_selection.csv` | Every route touching the TTMC, eligibility and exclusion reason |
| `data/LICENSE.md` | ODbL 1.0 notice for the derived data |
| `scripts/build_reference.py` | Rebuilds `data/` from the pinned source (deterministic) |
| `scripts/validate_reference.py` | Integrity and provenance checks |

Every row carries:

| Column | Meaning |
|---|---|
| `provenance` | `verified`, `approximate` or `synthetic` (see `SOURCES.md`) |
| `source_url` | Source for the row |
| `accessed_on` | Date the source was consulted |

Directions are `FROM_TTMC` (departing the TTMC) and `TO_TTMC` (arriving at the TTMC).

```bash
pip install -r reference/requirements.txt
python reference/scripts/build_reference.py      # downloads the pinned feed (~93 MB)
python reference/scripts/validate_reference.py
```
