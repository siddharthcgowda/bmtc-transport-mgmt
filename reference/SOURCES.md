# Reference Data — Source Register

Every record in `reference/data/` carries `provenance`, `source_url` and `accessed_on`.
This register describes each source, how it was used, and its known limitations.

## Provenance labels

| Label | Meaning |
|---|---|
| `verified` | Stated by, or computed directly (count / median) from, the cited public source |
| `approximate` | Not published; estimated by a documented method |
| `synthetic` | Generated for this project; not real BMTC information |

All files currently in `reference/data/` are `verified`. Nothing in this directory is synthetic.

---

## S1 — bmtc-gtfs (primary source)

| Field | Value |
|---|---|
| Name | bmtc-gtfs — unofficial GTFS dataset for BMTC bus services |
| Publisher | Vonter (GitHub), data sourced from the official **Namma BMTC** app |
| Repository | https://github.com/Vonter/bmtc-gtfs |
| Pinned commit | `a4702664d65bfbb37290a5f75effaa24ead1d9dd` |
| File | `gtfs/bmtc.zip`, SHA-256 `812c7d472ff116024ca1e0a7ff6e28662f762ca09265da8d5c7e9f6241cf8a45` |
| Feed version | `20261109` (feed validity 2026-11-09 → 2027-11-09) |
| Accessed on | 2026-11-29 |
| Licence | Open Database License (ODbL) 1.0; some contents © BMTC — see [`data/LICENSE.md`](data/LICENSE.md) |

**Publisher's caveat (quoted):** *"the Namma BMTC 2.0 app has inaccurate data, and is known
to have incorrect timetables and stop timings. Nonetheless, the data is representative of BMTC
services and can be used to understand trends in the BMTC network."* Arrival times missing from
the source are interpolated by distance.

**Why this source:** BMTC's own websites (`mybmtc.karnataka.gov.in`, Namma BMTC web portal)
were not reachable from the development environment, and BMTC does not publish an official
bulk dataset. bmtc-gtfs is the most complete open, machine-readable, versioned derivative of
BMTC's own published app data. "Verified" in this project therefore means *verified against
BMTC's published app data via this dataset*, not against an official BMTC data release.

### Used for

| Output | Derivation |
|---|---|
| `routes.csv` | Route number, GTFS service type, terminals; distance = median trip length (from `shape_dist_traveled`); running time = median scheduled first-to-last-stop time; trips per direction on a representative Wednesday / Saturday / Sunday |
| `stops.csv` | Stop names, codes and coordinates for every stop on a canonical pattern |
| `route_stops.csv` | Canonical pattern = the most frequent ordered stop sequence per route and direction; distance and scheduled offset = medians over trips following that pattern |
| `timetable.csv` | First-stop departure times of every scheduled trip, by direction and day type |
| `fares_ttmc.csv` | Published fare between the TTMC and each stop (`fare_rules.txt` × `fare_attributes.txt`). **Context only:** the project's fare model is a synthetic stop-count model (D14) and does not use these values. |
| `route_selection.csv` | Eligibility of every route touching the TTMC (see selection rule) |

Regenerate with `python reference/scripts/build_reference.py`; validate with
`python reference/scripts/validate_reference.py`.

---

## Identification of Banashankari TTMC (decision D15)

The GTFS feed does not use the name "TTMC". The terminal is named **"Banashankari Bus Station"**
(parent station `station:banashankari`, platforms 1–9, plus three stand-alone stop IDs of the
same name). **For this project, "Banashankari Bus Station" is accepted as Banashankari TTMC**
(team decision D15).

- **Naming:** the original source name *"Banashankari Bus Station"* is preserved unchanged in
  `stops.csv`, `routes.csv` and the database (`stop.stop_name`); the stop is flagged
  `is_ttmc = True`. "Banashankari TTMC" is used only in project prose and the user interface.
- **Merging:** all GTFS stop IDs and platforms of that name are merged into the single parent
  station `station:banashankari` so every route shares one terminal record.

- Supporting evidence (seen in web-search results; pages not reachable for full reading):
  OpenStreetMap's Bengaluru bus route listing refers to a route "Banashankari TTMC → ITPL",
  which matches routes V-500CA / 500-CA "Banashankari Bus Station ⇔ ITPL" in the feed; the
  Citizen Matters article on BMTC TTMCs refers to "Banashankari TTMC".
- Status: **accepted by the team (D15).** The equivalence is a documented project assumption,
  not a statement found in the source dataset.
- Not included: "Depot-20 Banashankari" (a depot stop, distinct from the bus station) and the
  "Banashankari Temple" / "Banashankari Hunasemara" stops.

## Route selection rule (approved scope D3: 15–25 routes)

A GTFS route is **eligible** only if all of the following hold:

1. ≥ 90 % of its trips **start or end** at the TTMC (exactly one end);
2. **no** trip passes through the TTMC mid-route (approved: pass-through routes excluded);
3. no circular trips (start *and* end at the TTMC — inbound/outbound is undefined);
4. the route number has no space-separated variant designation (e.g. `13 SGH-BSK`,
   `O EXP-600F`), i.e. base routes only;
5. the route number maps to exactly one GTFS route (unambiguous).

Eligible routes are ranked by the number of **scheduled trips** that start or end at the TTMC,
and the top 20 are selected. **"Popular" therefore means most frequently scheduled, not most
used:** the ranking reflects *scheduled trip frequency*, not passenger ridership, which BMTC does
not publish. All 400 routes touching the TTMC and the reason for each exclusion are in
`route_selection.csv`.

**Notable exclusions**

| Route | Why excluded | Status |
|---|---|---|
| 500-A | Ambiguous: the route number has two GTFS routes (Ordinary and Vajra) | Excluded by team decision **D13**; not resolved further |
| V-500A | Ambiguous: the route number has two GTFS routes (Vajra and Vayu Vajra) | Excluded by team decision **D13**; not resolved further |
| 13 SGH-BSK, O EXP-600F, O EXP-213V | Variant designations of selected routes | Rule 4 |
| 510, 510-A | Circular | Rule 3 |

`500-A` / `V-500A` must not be confused with **`500-CA`** (Ordinary, rank 20) and **`V-500CA`**
(Vajra, rank 4), which are different route numbers and are selected. The validator compares
route numbers exactly and checks both facts.

---

## Items deliberately NOT taken from real-world sources

| Item | Needed for | Decision |
|---|---|---|
| Bus types and capacities | `bus_type` | **Not reference data.** One common synthetic bus type with configurable seating / rated / crush capacities (decision D12). Defined in Milestone 2 configuration, labelled `synthetic`; never presented as a BMTC specification. |
| Public holidays | `calendar_date` | **Out of scope** (decision D11). Demand uses weekday/weekend and route-specific patterns only. |
| Route ↔ bus-type compatibility | `route_bus_type_compat` | With one bus type every selected route is compatible with it. The table and its triggers remain as a schema mechanism. The verified route service type (Ordinary / Vajra / Vayu Vajra) still drives the headway policy. |
| Layover time at terminals | `route.layover_min` | Not published in GTFS; a documented **synthetic** policy assumption in Milestone 2. |
| Fares | `fare_slab` | **Not reference data.** The project uses an illustrative synthetic stop-count fare model (D14). Real published fares remain in `fares_ttmc.csv` for context only and are not loaded into the fare model. |
