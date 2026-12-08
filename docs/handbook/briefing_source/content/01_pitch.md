# The project in two minutes {#pitch}

## The one-paragraph pitch

BMTC runs buses out of **Banashankari TTMC** in Bengaluru. Every day someone decides *which bus runs on which route*. If too few buses go to a busy route, passengers stand; too many on a quiet route waste the fleet. Our system is a **database-driven fleet management platform** for the 20 most frequently scheduled TTMC routes. It **forecasts tomorrow's demand per route** with machine learning, **recommends a bus-to-route allocation** with integer linear programming that minimises standing passengers, and lets an **administrator review, edit and approve** it. Approval replaces the day's official allocation in **one MySQL transaction**. Passengers get a public site with routes, timetables, crowding, fares and complaints.

> [!KEY] The sentence to repeat
> *The optimizer recommends; a human approves; the database enforces the rules.* The optimizer never writes the official allocation. Only an administrator's approval does, through one stored procedure, inside one transaction, with triggers re-checking every bus.

## What is real and what is synthetic (say this early)

| Real (reference data) | Synthetic (generated) |
|---|---|
| 20 route numbers, 767 stops, stop order per direction, distances, running times, 9,177 timetable departures | 237 buses, 1,186 staff, 616,914 trips, 35.9 M boardings, 7.65 M ticket-aggregate rows, 1,759 maintenance records, 623 complaints |
| Source: **bmtc-gtfs** (community GTFS feed from the Namma BMTC app, ODbL), pinned to one commit | Seeded, deterministic Python generator; six months, **1 Jun – 30 Nov 2026** |

Every record carries a **provenance** label (`verified` / `approximate` / `synthetic`) and the UI shows "Synthetic data" chips. BMTC publishes no ridership, fleet or fare data we could verify, so we did not invent "real-looking" numbers.

## The headline results

| Result | Number |
|---|---|
| Forecast accuracy (Random Forest, November test month) | **WAPE 7.25 %**, MAE 715 passengers/route-day, R² 0.972 — **22 % lower error** than the best baseline |
| Optimizer vs current practice (re-simulated November, same buses) | **21.7 % fewer standee-trips** (98,855 → 77,394); not worse on **any** of 30 days |
| Optimizer with the *same number* of buses | 6.5 % fewer (better on 28/30 days) — the gain comes from both redistribution and using idle spares |
| 1 Dec 2026 recommendation | expected standee-trips 3,191 → 1,518; 215 → 237 buses; 27 changes |
| Tests | 232 pytest + 43 Vitest + 19 integration + 15 browser = **309 automated tests**, all passing |

@fig pipeline.png | The whole pipeline: reference data → synthetic history → MySQL summaries → ML forecast → two-stage ILP → PENDING recommendation → admin review → approval in one transaction. | 0.95

## Team and stack

Siddharth C · Siddharth Dhanush R · Amith Gowda N — DBMS course project, RV College of Engineering.

| Layer | Technology |
|---|---|
| System of record | **MySQL 8.4** — 27 tables, 7 views, 11 procedures, 4 functions, 17 triggers |
| Documents | **MongoDB 7** — complaints, ML run documents, optimizer explanations, event logs |
| Data generation | Python, NumPy, Pandas (seeded, multiprocess) |
| Machine learning | scikit-learn (Random Forest; HistGradientBoosting and two baselines for comparison) |
| Optimization | PuLP 2.9 + CBC solver (integer linear programming) |
| Backend | Flask REST API, 43 endpoints, JWT in HttpOnly cookie |
| Frontend | React 18 + TypeScript, Vite, MUI, Recharts |
| Infrastructure | Docker Compose |
