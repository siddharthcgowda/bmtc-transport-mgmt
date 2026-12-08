@part Part I | Foundations | The problem and the system; Concepts you need first; Architecture and repository tour

# The problem and the system {#problem}

## A morning at Banashankari

Banashankari, in south Bengaluru, has a **Traffic and Transit Management Centre (TTMC)**: a large bus station combined with commercial space, from which many city routes start. Imagine standing there at 08:30 on a Tuesday. Buses of route 375-D leave for Kengeri every few minutes and are full before they reach the first stop; passengers stand pressed against the doors. A few platforms away, a bus on route 12 to Majestic leaves half empty. Both routes were given a fixed number of buses weeks ago by a planner working from experience. Nobody moved a bus from route 12 to route 375-D this morning, because nobody had a reliable estimate of tomorrow's demand or a principled way to decide which route needs the next bus most.

That is the problem this project addresses. A transport operator has a **fleet** of buses and a set of **routes**. Every day, each available bus must be assigned to (at most) one route. The assignment should:

1. guarantee a **minimum level of service** on every route (no route may be left with buses so far apart that passengers wait an unacceptable time);
2. place the remaining buses where they reduce **overcrowding** the most — measured as passengers who must stand;
3. change as little as possible from yesterday's plan, because every change has an operational cost (crews, depots, habits);
4. respect hard facts: a bus in the workshop cannot run, and some buses cannot serve some routes.

To make good assignments you need to know **tomorrow's demand**. You need a **forecast**, and the forecast needs **historical data**. The historical data needs a **database** that keeps it consistent. And a human administrator must remain in control: the computer recommends, the human approves.

> [!KEY] The project in one sentence
> A database-centred management system that stores a bus operator's routes, fleet and daily operations, forecasts each route's passenger demand for the next day with machine learning, recommends a bus-to-route allocation with an integer linear program, and lets an administrator review and approve that recommendation in a web application.

## What the system does, by user

The system has two kinds of users.

**Passengers** (no login) can:

- browse the 20 routes that start or end at Banashankari TTMC, with their ordered stops and timetables;
- see a crowding indication by time of day for each route;
- search for routes between two stops, and get a fare quote for a journey;
- submit a complaint or feedback and later track its status with a tracking code.

**Administrators** (login required) can:

- see a dashboard of the fleet, demand, crowding, pending recommendations and complaints;
- view and edit the daily allocation of buses to routes, swap two buses, and see the full audit history;
- record maintenance and breakdowns, which automatically make buses unavailable;
- inspect demand and overcrowding history, the trained forecasting models and their accuracy;
- generate an allocation **recommendation** for a date, inspect the optimizer's explanation, edit it, and approve or reject it;
- manage complaints, and adjust service policy and fare slabs.

@fig shots/01-home.jpg | The passenger home page. Every page states that the site is a student project and not an official BMTC service. | 0.85

## The big picture in five steps

The core loop of the system, which you will meet again and again in this book, is:

1. **Record operations.** Every operated trip is stored in MySQL with how many people boarded and the peak number on board. A stored procedure summarises trips into one row per route per day (`daily_route_demand`).
2. **Forecast.** A Random Forest model, trained on that history, predicts tomorrow's total boardings per route (`demand_prediction`), with an uncertainty interval.
3. **Optimise.** An integer linear program converts each forecast into expected loads per time band and direction, and chooses how many buses each route should get so that expected standing passengers are minimised, subject to minimum service, availability, compatibility and a reserve. It produces a **PENDING recommendation** — it never touches the official allocation.
4. **Review and approve.** An administrator reads the recommendation and the explanation, optionally edits it, and approves it. Approval is a single database transaction (`sp_approve_recommendation`) that replaces the day's official allocation; database triggers re-validate every row and write an audit trail.
5. **Operate and repeat.** The day's trips run on the approved allocation, are recorded, and feed tomorrow's forecast.

@fig pipeline.png | The core loop: operations are recorded, forecast, optimised, reviewed and approved. The human approval step is the only path from a recommendation to the official allocation. | 0.98

## What is real and what is synthetic

A course project cannot get six months of real operational data from a transit agency. The project therefore combines two kinds of data, and is careful never to confuse them (decision D3):

| Kind | Examples | Origin | Label |
|---|---|---|---|
| Reference data | 20 routes, 767 stops, ordered stop patterns, 9,177 timetable departures | Community `bmtc-gtfs` dataset (GTFS format, ODbL licence), processed by `reference/scripts/build_reference.py` | `verified` / `approximate` |
| Synthetic data | 237 buses, staff, maintenance, 616,914 trips, 35.9 million boardings, ticket summaries, 623 complaints, fares, capacities | Generated by `datagen/` from `datagen/config.yaml` and a fixed seed | `synthetic` |

Every reference table has a `provenance` column (`verified`, `approximate` or `synthetic`) and, for verified rows, a `source_url` — enforced by a `CHECK` constraint. In the user interface, synthetic figures carry a "Synthetic data" chip.

> [!NOTE] Why synthetic data is still useful
> The point of the project is the *system*: the schema, the integrity rules, the forecasting pipeline, the optimizer and the application. A synthetic generator whose assumptions are written down lets you test all of these end to end, reproducibly. And because the generator knows the "true" demand it simulated, it is possible to check things you could never check with real data — for example whether the optimizer's estimate of standing passengers matches what the simulation actually produced (Chapter 12).

## Scope

The scope is deliberately bounded (decisions D1–D3, D7, D11):

- **20 routes** from or to Banashankari TTMC, chosen from the GTFS data; one notional depot; one common bus type (D12).
- Each bus serves **one route for a whole day**; there is no reassignment during the day (D1). Time-of-day bands are used to *describe* demand and *evaluate* crowding, not to move buses.
- Drivers and conductors are recorded on trips but are **not** part of the optimisation (D7).
- **Public holidays are out of scope** (D11): demand varies by day of week and route only.
- Data covers **1 June – 30 November 2026** (183 days); forecasts and recommendations are made for days after that, typically 1 December 2026.

## The team and the course

The project was built by Siddharth C, Siddharth Dhanush R and Amith Gowda N for a Database Management Systems course at RV College of Engineering. This explains its emphasis: the relational database is the system of record and does as much work as possible itself — keys, constraints, generated columns, views, stored procedures, functions and triggers — while the Python and TypeScript code around it stays thin.

> [!Q] Check your understanding
> 1. Why must the optimizer produce a *recommendation* rather than write the allocation directly?
> 2. Which data in the system is real, and which is generated?
> 3. Why does the system need a forecast at all — why not allocate buses using yesterday's demand?
