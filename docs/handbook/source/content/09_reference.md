@part Part III | The data | Reference data from GTFS; The synthetic operations generator

# Reference data from GTFS {#reference}

The network in the database — routes, stops, ordered stop patterns, timetables — is real. This chapter explains where it comes from, how 20 routes were chosen out of 400, and how the raw feed is reduced to clean, reproducible CSV files.

## The source: bmtc-gtfs

BMTC does not publish an official bulk dataset, and its websites were not reachable from the development environment. The project therefore uses **bmtc-gtfs**, a community-maintained GTFS feed derived from the official Namma BMTC app, licensed under the **Open Database License (ODbL) 1.0**. It is pinned for reproducibility:

| Field | Value |
|---|---|
| Repository | `github.com/Vonter/bmtc-gtfs` |
| Pinned commit | `a4702664d65bfbb37290a5f75effaa24ead1d9dd` |
| File | `gtfs/bmtc.zip`, verified by SHA-256 `812c7d47…8a45` |
| Feed version | `20261109` |
| Accessed on | 2026-11-29 |

Pinning to a commit and checking the hash means anyone running the build script later gets exactly the same input, even if the upstream repository changes. The publisher's own caveat — that the app's timetables and stop timings are known to be inaccurate but representative — is quoted in `reference/SOURCES.md`. "Verified" in this project therefore means *verified against BMTC's published app data via this dataset*.

## A short tour of GTFS

A GTFS feed is a zip file of CSV tables. The ones used here:

| File | One row is… | Key columns |
|---|---|---|
| `routes.txt` | a route | `route_id`, `route_short_name` (e.g. 375-D), `route_desc` (service type) |
| `trips.txt` | one scheduled journey | `trip_id`, `route_id`, `service_id`, `shape_id` |
| `stop_times.txt` | a trip calling at a stop | `trip_id`, `stop_sequence`, `stop_id`, `arrival_time`, `departure_time`, `shape_dist_traveled` |
| `stops.txt` | a stop or station | `stop_id`, `stop_name`, `stop_lat`, `stop_lon`, `parent_station` |
| `calendar.txt` | on which weekdays a `service_id` runs | `monday` … `sunday` |
| `fare_attributes.txt`, `fare_rules.txt` | published fares | (used for context only) |

Note the shape of the data: GTFS stores **trips**, each with its own list of stop times. It has no notion of a single "stop pattern" per route — two trips of the same route may skip different stops. The build script must *derive* a canonical pattern.

## Identifying the TTMC (decision D15)

The feed never uses the name "TTMC". The terminal is "Banashankari Bus Station": a parent station `station:banashankari` with platforms 1–9 and three stand-alone stop IDs of the same name. The project:

- treats "Banashankari Bus Station" as Banashankari TTMC (a documented team decision, supported by external references);
- merges all those stop IDs into the single parent station, so every route shares one terminal record;
- keeps the source name unchanged in the data and flags the stop with `is_ttmc = TRUE`. "TTMC" appears only in prose and the user interface.

## The selection rule

About 400 GTFS routes touch the TTMC. A route is **eligible** only if:

1. at least 90 % of its trips start or end at the TTMC (exactly one end);
2. no trip passes *through* the TTMC mid-route;
3. no trip is circular (starts and ends at the TTMC, so inbound/outbound is undefined);
4. the route number has no space-separated variant designation (e.g. `13 SGH-BSK`), i.e. base routes only;
5. the route number maps to exactly one GTFS route.

Eligible routes are ranked by the number of scheduled trips that start or end at the TTMC, and the top 20 are selected. Note the honest wording in the source register: **"popular" means most frequently scheduled, not most used** — BMTC publishes no ridership data. Every one of the ~400 candidates and the reason for each exclusion is written to `route_selection.csv`.

Rule 5 excluded `500-A` and `V-500A`, each of which maps to two GTFS routes with different service types (decision D13). They must not be confused with the selected `500-CA` and `V-500CA`; the validator compares route numbers exactly and checks both facts.

## The 20 routes

| Route | Service | Far terminal | One-way km | Round-trip min | Stops (away / towards) |
|---|---|---|---|---|---|
| 375-D | Ordinary | Kengeri Bus Stand | 12.9 | 67.3 | 23 / 23 |
| 410-FA | Ordinary | Yeshwanthapura Bus Station | 21.2 | 106.4 | 31 / 32 |
| 600-F | Ordinary | Attibele | 31.2 | 161.8 | 39 / 39 |
| V-500CA | Vajra | ITPL | 28.8 | 135.3 | 44 / 43 |
| 13 | Ordinary | Shivajinagara Bus Station | 12.8 | 64.0 | 22 / 19 |
| MF-12 | Ordinary | Vijayanagara | 11.7 | 60.5 | 21 / 19 |
| V-500CK | Vajra | Kadugodi Bus Stand | 32.2 | 152.8 | 50 / 47 |
| 500-L | Ordinary | Tin Factory | 24.5 | 133.8 | 33 / 32 |
| 12 | Ordinary | Kempegowda Bus Station (Majestic) | 8.6 | 52.6 | 14 / 17 |
| 501-BH | Ordinary | Hebbala | 31.0 | 137.1 | 37 / 39 |
| 501-A | Ordinary | Hebbala | 38.2 | 203.5 | 64 / 64 |
| 213-V | Ordinary | Harohalli Kanakapura | 33.5 | 172.9 | 56 / 56 |
| 410-K | Ordinary | Jalahalli Cross | 24.6 | 123.5 | 37 / 35 |
| 410-AB | Ordinary | Jalahalli Cross | 26.3 | 128.1 | 46 / 42 |
| 212-M | Ordinary | Kengeri Bus Stand | 30.4 | 163.7 | 50 / 50 |
| 410-FC | Ordinary | Jalahalli Cross | 20.4 | 111.3 | 31 / 33 |
| 410-FG | Ordinary | Chikka Banavara | 26.1 | 135.4 | 41 / 43 |
| 201-G | Ordinary | Jeevanbheema Nagara | 18.0 | 96.0 | 33 / 33 |
| KIA-5 | Vayu Vajra | Kempegowda International Airport | 49.5 | 267.3 | 47 / 35 |
| 500-CA | Ordinary | ITPL | 32.9 | 157.6 | 46 / 42 |

The table is in selection-rank order (375-D has the most scheduled TTMC trips). There are 17 Ordinary, 2 Vajra (air-conditioned) and 1 Vayu Vajra (airport) routes — a mix that exercises all three headway policies.

## How each output is derived

`reference/scripts/build_reference.py` is deterministic: the same feed always produces byte-identical CSVs (sorting uses stable `mergesort`, and ties are broken by explicit rules).

- **`routes.csv`** — for each selected route: distance per direction = the **median** trip length from `shape_dist_traveled`; running time per direction = the median scheduled first-to-last-stop time; trips per direction on a representative Wednesday, Saturday and Sunday. Medians are used rather than means because a few malformed trips would otherwise distort the values.
- **`route_stops.csv`** — the **canonical pattern** per route and direction is the most frequent ordered stop sequence among that direction's trips (ties broken by sorting the candidate sequences). Distance from origin and scheduled offset at each stop are medians over trips following that pattern. The `pattern_share` column in `routes.csv` records how many trips follow it (for 375-D, 99.5 %).
- **`stops.csv`** — names, codes and coordinates of every stop on a canonical pattern: 767 stops.
- **`timetable.csv`** — first-stop departure times of every scheduled trip, by direction and day type: 9,177 departures. Same-minute duplicates are genuine and kept (the table has a surrogate key for that reason).
- **`fares_ttmc.csv`** — published fares between the TTMC and each stop, kept **for context only**. The project's fare model is synthetic (D14) and does not use them.

Each CSV row carries `provenance`, `source_url` and `accessed_on`, which flow into the database columns of the same names. `reference/scripts/validate_reference.py` re-checks the outputs (patterns start or end at the TTMC, no duplicate stops in a pattern, route numbers exact, and so on).

## What is deliberately not taken from the real world

| Item | Why not | What the project does instead |
|---|---|---|
| Bus types and capacities | No verifiable public data | One synthetic type, seating 40 / rated 60 / crush 80 (D12) |
| Layover times | Not in GTFS | `max(10, round(0.1 × RT))` minutes (D17) |
| Fares | Real fare rules are complex and change; the project needed a normalised, explainable model | Synthetic stop-count slabs (D14) |
| Ridership | Not published | Synthetic demand model (Chapter 10) |
| Public holidays | Out of scope | Not modelled (D11) |

> [!KEY] Real structure, synthetic behaviour
> The network's *structure* — which stops, in which order, how long the trips take, how often they are scheduled — is real. Everything about *how the network is used* — buses, passengers, crowding, tickets — is generated. The real timetable is used in one more place: it sizes the historical fleet (the number of buses each route needs to run its real weekday timetable).

> [!Q] Check your understanding
> 1. Why does the build script need to compute a "canonical" stop pattern? What does GTFS store instead?
> 2. Why is the median, rather than the mean, used for running times?
> 3. What does "verified" mean for a row in `routes.csv`, precisely?
