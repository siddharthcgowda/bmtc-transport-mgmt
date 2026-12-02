# Administrator Guide

The administration area is at **`/admin`** (locally `http://127.0.0.1:5173/admin`). All figures on
these pages come from **synthetic** operational data; the "Synthetic data" label in the top bar is a
reminder.

> **The one rule to remember.** The optimizer only **recommends**. The official bus-to-route
> allocation changes only when an administrator **approves** a recommendation (or edits the
> allocation manually). Forecasting, generating, editing and rejecting never change it.

## 1. Accounts, login and logout

There are no default accounts. An administrator account is created on the server:

```bash
python -m backend.manage create-admin --username <name> --full-name "<Full Name>"   # asks for a password (≥ 10 characters)
python -m backend.manage set-password --username <name>                             # reset a password (re-activates)
python -m backend.manage deactivate --username <name>                               # block the account
```

Open `/admin`, sign in, and use **Log out** in the top bar when done. The session lasts 8 hours and is
kept in a secure cookie; after five failed attempts in five minutes the login is blocked for a while.
If a session expires, the next action returns you to the login page.

![Login](screenshots/10-admin-login.jpg)

## 2. Dashboard

The dashboard shows one operating day (the latest allocated day unless you pick a date): fleet size
and availability, passengers and trips, **standee-trips** (standing passengers × trips) and
overcrowded trips (above rated capacity), the five most crowded routes, complaints by status, and
alerts for **pending recommendations** and **allocation conflicts** (e.g. an allocated bus that is
now under maintenance).

![Dashboard](screenshots/11-dashboard.jpg)

## 3. Fleet status

Every active bus on a date: availability (Available, Maintenance, Breakdown), the reason, and the
route it is allocated to. Filter by status (including *Available, not allocated* = reserve) or search
by registration or route. For a future planning day every active bus is shown as available.

![Fleet status](screenshots/12-fleet.jpg)

## 4. Allocations (manual changes)

The official allocation for a date, with **buses per route against the minimum service** (rows in red
are below the minimum).

- **Change route**: pick another route in a bus's row.
- **Allocate bus**: give an unallocated bus a route.
- **Swap buses**: exchange the routes of two allocated buses in one transaction.
- **Remove** (bin icon): take a bus off the day's allocation (with confirmation).

The database checks every change: an unavailable or incompatible bus is refused and the message is
shown. Days whose trips have **already operated** are read-only. If an allocated bus has become
unavailable, a warning names it so you can move or remove it. Every change is recorded in the
allocation history with your name.

![Allocations](screenshots/13-allocations.jpg)

## 5. Allocation history

The audit trail for a date: inserts, updates and deletes of allocation rows, old and new route,
source (manual or recommendation) and the administrator who made the change (none for the generated history). It is
append-only (the database refuses edits).

![Allocation history](screenshots/22-allocation-history.jpg)

## 6. Maintenance and bus lifecycle

- **Record maintenance or a breakdown**: bus, type, start and end date (at most 366 days), optional
  cost and notes. The database marks the bus unavailable for those days. If the bus was already
  allocated on any of them, the page lists those **conflicting allocations** — fix them on the
  Allocations page (or by editing a pending recommendation).
- **Records** lists maintenance overlapping a date range (default: the last 28 days of data).
- **Bus lifecycle**: retire a bus or reactivate it (with confirmation).

![Maintenance](screenshots/23-maintenance.jpg)

## 7. Demand and overcrowding

For a date range (default: the last 28 days of data) and optionally one route: passengers per day,
standee-trips per day, standee-trips by route, a table of passengers, trips, overcrowded share and
average buses per route, and the time-band profile the optimizer uses (share of daily demand and
critical-load ratio α per band and direction).

![Demand and overcrowding](screenshots/14-demand-crowding.jpg)

## 8. ML demand models

- **Latest training run**: deployed model, selection rule (lowest validation error), training,
  validation (October) and test (November) periods.
- **Model comparison**: two baselines, Random Forest and Gradient Boosting — validation and test
  error (MAE, RMSE, WAPE, R²), weekday vs weekend, feature importance and error by route.
- **Registered model versions** in the database.
- **Forecasts vs actuals**: pick a date and model version to compare predicted demand per route
  (with the 10–90 % band) with the observed demand.
- **Run deployed model for this date** stores a one-day-ahead forecast. It needs observed demand for
  the previous day (e.g. 1 Dec 2026 after the data ending 30 Nov). It writes predictions only.

![ML models](screenshots/15-ml-models.jpg)
![Forecasts vs actuals](screenshots/16-forecasts-vs-actuals.jpg)

## 9. Recommendations — generate, review, edit, approve or reject

### Generate

On **Recommendations**, choose the target date, the **reserve fraction** (share of available buses
kept in reserve, 0–0.5) and whether to **run the ML forecast first**, then press **Generate**. The
optimizer (two-stage integer programme) stores a **PENDING** recommendation and opens it. Generation
fails with a clear message if there are no predictions for that date.

![Recommendations](screenshots/17-recommendations.jpg)

### Review

The detail page shows:

- expected standee-trips (recommended vs current allocation), buses used, changes vs current and
  minimum-service shortfall;
- a chart and table **per route**: predicted demand, minimum buses, current and recommended buses,
  "after edits", expected standee-trips now → recommended;
- the **optimizer explanation**: parameters, solver status, totals, what-if checks (demand at the
  upper forecast bound, greedy heuristic) and, per route, the marginal benefit of one more bus and
  the expected load by time band.

![Recommendation detail](screenshots/18-recommendation-detail.jpg)
![Optimizer explanation](screenshots/19-optimizer-explanation.jpg)

### Edit (pending only)

In **Bus lines**: move a bus to another route, **add** a bus that is not in the recommendation, or
**take a bus out** (it stays in reserve). Edited lines are marked "admin edit"; the "After edits"
column recounts buses per route (the standee-trip estimates stay the optimizer's original figures).
Lines whose bus has become unavailable since generation are flagged — take them out before approving.

### Approve

Press **Approve…**, read the confirmation, tick **"I have reviewed…"** and press **Approve and replace
allocation**. In one database transaction the day's official allocation is replaced by these lines;
any other recommendation for that day becomes *Superseded*. If any rule fails (for example a bus
broke down meanwhile), **nothing changes** and the database message is shown in the dialog.
Recommendations for days that have already operated can be compared but not approved.

![Approve confirmation](screenshots/20-approve-confirmation.jpg)
![Approved](screenshots/21-recommendation-approved.jpg)

### Reject

Press **Reject…**, optionally add a note, and confirm. The allocation is not changed. Approved,
rejected and superseded recommendations can no longer be edited.

## 10. Complaints

Filter by status, category, kind, route and origin (*synthetic* seeded data or *user_submitted* from
the passenger site). Click a tracking code to see the full complaint with contact details and its
history, and move it **Open → In progress → Resolved / Rejected** (or directly to Resolved / Rejected)
with an optional note. Closed complaints cannot change. Passengers see the new status when tracking.

![Complaint management](screenshots/24-complaint-management.jpg)

## 11. Policy and fares

- **Service policy** per service type: maximum headway (minutes) and default reserve fraction.
  The minimum buses per route are recalculated from it: `max(1, ⌈cycle ÷ maximum headway⌉)`.
- **Fare slabs** (synthetic): fare per range of stops travelled; slabs may not overlap.
- Read-only: minimum service per route, the common bus type (40 seats / 60 rated / 80 crush,
  synthetic) and the time bands.

![Policy and fares](screenshots/25-policy-and-fares.jpg)

## Error messages

| Title | Meaning |
|---|---|
| *Rejected by a database rule* (409) | a trigger, procedure or constraint refused the change; the text names the rule, e.g. "Bus 7 is unavailable on 2026-12-01 (BREAKDOWN)" |
| *Please check the input* (422) | invalid fields, listed by name |
| *Not signed in* (401) | session missing or expired — sign in again |
| *Not allowed* (403) | the account is not an active administrator |
| *Too many attempts* (429) | wait a few minutes before logging in again |
