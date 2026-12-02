# Release Notes

## v1.0.0 — 2 December 2026

First complete release of the **Public Transport Management System — BMTC @ Banashankari TTMC**,
a DBMS course project at RV College of Engineering, Bengaluru (team: Siddharth C, Siddharth Dhanush R,
Amith Gowda N). All eight milestones are complete.

> Operational data in this release is **synthetic**; route, stop and timetable data is reference data
> derived from bmtc-gtfs (ODbL). Results show that the pipeline works on the simulated system; they are
> not claims about real BMTC operations.

### Highlights

- **Relational core (MySQL 8.4):** 27 tables in 3NF, 7 views, 11 stored procedures, 4 functions and
  17 triggers enforcing availability, compatibility, the approval workflow and an append-only audit
  trail; transactional approval and swaps.
- **Document store (MongoDB 7):** complaints, ML and optimizer run documents, event logs, each with a
  `$jsonSchema` validator.
- **Reference and synthetic data:** 20 real routes from Banashankari TTMC with ordered stops and
  timetables; a deterministic six-month simulation (237 buses, ~617,000 trips, 623 complaints) that
  passes 39 validation checks.
- **Demand forecasting:** leakage-safe one-day-ahead models; the deployed Random Forest has a 7.3 %
  weighted error on the November test month, 22 % lower than the best baseline.
- **Allocation optimizer:** two-stage integer programme (PuLP + CBC) minimising standee-trips, then
  changes to the current allocation; **21.7 % fewer standee-trips** than current practice in an
  independent re-simulation of November. Recommendations are advisory only.
- **REST API (Flask):** 43 endpoints; JWT in HttpOnly cookies with CSRF protection; database rule
  messages returned as 409.
- **Web interface (React + TypeScript):** passenger site (routes, stops, timetables, crowding,
  journey search, fares, complaints) and admin area (dashboard, fleet, allocations, maintenance,
  demand, ML, recommendations with confirmed approval, complaints, policy and fares).
- **Testing:** 232 pytest tests, 43 frontend tests, and end-to-end suites (19 integration + 15
  browser tests) on an isolated copy of the full dataset; a SQL demonstration script.

### Milestones

| # | Milestone | Commit |
|---|---|---|
| 0 | Project foundation | `89db954` |
| 1 | Database | `6d20f1e` |
| 1b | Reference research | `c5159ff` |
| 2 | Synthetic data | `5666268` (scheduler fix in `6364400`) |
| 3 | ML demand prediction | `5c5caa9` |
| 4 | Allocation optimizer | `6364400` |
| 5 | Backend API | `8057983` |
| 6 | Frontend | `a46e17d` |
| 7 | Integration & testing | `523b646` |
| 8 | Documentation & release | `10e88d9` (final status in the tagged commit) |

### Changes in Milestone 8

- Documentation: passenger and administrator guides, demonstration guide, security considerations,
  future scope, final architecture summary, consolidated testing results, 25 screenshots, these notes.
- Fix: data validation no longer reports a false failure for the calendar day added by the ML
  forecast (D48).
- Release tooling: `python e2e/run.py --screenshots` regenerates the screenshots from an isolated copy.
- Setup instructions verified twice from a fresh clone with empty databases, the second time with the
  final README (all suites pass); versions set to 1.0.0.

### Upgrade / installation

New installation: follow [Getting started](../README.md#getting-started) (about 10 minutes). The
dataset, trained models and recommendations are not in the repository; they are rebuilt
deterministically. No data dump is attached to the release (D47).

### Known limitations

See [`LIMITATIONS.md`](LIMITATIONS.md) (54 items) and [`SECURITY.md`](SECURITY.md). Most relevant:
development servers only (no HTTPS deployment); one admin role; no create/edit pages for routes,
stops and staff; edited recommendations are not re-scored; one-day-ahead forecasts only; tested on
Linux with desktop Chromium.

### Decisions awaiting the team's review

D16–D24, D27 and D32 are implemented and marked "for review" in [`DECISIONS.md`](DECISIONS.md); the
most significant is **D22** (uneven-loading term added to the approved optimizer formulation).
