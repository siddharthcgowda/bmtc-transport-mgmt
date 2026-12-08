# Limitations and future work {#limitations}

A good engineer can say precisely what their system does *not* do, and why. `docs/LIMITATIONS.md` lists 54 numbered items in twelve sections. This chapter organises them by their **consequence** — what they mean for the trustworthiness of each result — and then turns to the roadmap: what a next version would build, and in what order.

## The one limitation that frames all others

> [!WARN] Everything operational is synthetic
> The network (routes, stops, timetables) is real. Buses, passengers, trips, tickets, maintenance and complaints are generated. Therefore:
> - The forecast's 7.3 % WAPE shows that the **pipeline is correct**, not that BMTC demand can be predicted to 7 %.
> - The optimizer's 21.7 % reduction in standee-trips is measured **inside the same synthetic world** that produced the data.
> - Any figure in this book about crowding, demand or revenue describes the simulation.

This is not a weakness to hide. A course project cannot obtain BMTC's ticketing data, and building the full pipeline on a well-understood synthetic world is how one *should* develop such a system before real data arrives: every stage can be tested against known ground truth.

There is a subtler issue, **circularity** (Limitation 12). The model learns patterns the generator was designed to produce: a weekly cycle and day-to-day persistence. That the same-weekday mean and the 7-day lag dominate feature importance (Chapter 11) is partly a discovery and partly a reflection of the generator's design. With real data, other features (weather, events, school terms) might matter more.

## Limitations by component

### Crowding model (items 1–7, 32–33)

The optimizer cannot simulate every passenger for every candidate allocation, so it **estimates** standee-trips from daily demand, fixed time-band shares, a peak-load ratio and the spread of trip loads.

| Assumption | Effect on results |
|---|---|
| Passengers spread evenly within a band (without D22's correction) | Plain band model is a **lower bound** on standees: $\sum_k \max(0, L_k - S) \ge \max(0, \sum_k L_k - \sum_k S)$ |
| Profiles $h$ and $\alpha$ are 28-day averages | Unusual days (rain, festivals) are not anticipated |
| Fractional trips per bus per band; fixed cycle times | Peak capacity is somewhat overstated |
| Load spread measured under the old allocation | A very different allocation could change the spread |
| Forecast error flows directly into expected loads | Partly exposed by the upper-bound what-if |

The backtest's independent re-simulation is the honest measure of effect: the optimizer's own estimate (55,159 standee-trips) is lower than what the simulation then produces (77,394), because the estimate is still an approximation — though a much better one than the plain band model.

### Simulation (items 8–11, 21–26)

- **Demand does not respond to supply** (D2): overcrowding never drives passengers away, and waiting time is not measured.
- **Carry-over boarding:** passengers who cannot board wait for the next bus and always board; at the end of service they board the last trip, which can exceed crush capacity (counted, rare).
- **Every boarding produces a ticket** — real systems have passes and fare evasion.
- **Trips are generated, not replayed** from the real timetable (D16); short turns and depot runs are absent.
- **Stylised demand:** 50/50 direction split, smooth two-peak curves, four route profiles.
- **Complaints are templated** with assumed rates.

### Forecasting (items 12–13, 27–31)

- **One day ahead only**; the forecast needs yesterday's observations.
- **Three months of training** cannot learn seasonality; trees cannot extrapolate beyond levels seen in training.
- **Intervals are empirical**, one relative band for all routes, not calibrated probabilities.
- **Per-route R² is low** on some routes whose variation is mostly noise; MAE and WAPE are the better measures.
- **No holidays or events** (D11).

### Optimization (items 34–36)

- **One-day horizon**: no multi-day planning; change-minimisation in Stage 2 is the only stability mechanism.
- **Drivers, depots and dead mileage** are not modelled; every bus can start on any compatible route.
- **Homogeneous fleet** (D12): the optimizer effectively chooses counts.

### Scope and reference data (items 14–20)

- Only TTMC routes, one notional fleet pool.
- Reference data comes from a **community GTFS feed**, not an official release; its publisher warns of timetable errors.
- "Popular" means **most scheduled**, not most used.
- One canonical stop pattern per direction; minority variants ignored.
- Running times are scheduled medians, not observed.

### Application (items 37–46)

- Development servers only; synchronous recommendation generation (2–3 s); in-memory rate limiting; one role; no password reset.
- **Cross-store writes are not atomic**: a recommendation's MySQL rows commit before its MongoDB explanation; event logs are best effort.
- **Edited recommendations are not re-scored**: after an administrator moves buses, the page shows new counts but the optimizer's original standee estimate.
- Some admin features have no page because no endpoint exists (route, stop and staff editing; audit-log viewer; stop map).
- Admin layout is desktop-first.

### Testing and release (items 47–54)

- End-to-end suites need the full local build; there is **no CI**.
- Browser tests cover desktop Chromium only.
- No load or penetration testing.
- The fresh-clone check was done on Linux only.

## Reading limitations as a reviewer

When you evaluate any data-driven system — this one or another — ask four questions of each limitation:

1. **Direction of bias.** Does it make results look better or worse than reality? (The plain band model's lower bound flatters crowding; the backtest corrects it.)
2. **Size.** Is it a rounding issue or does it change conclusions? (Circularity changes what the accuracy *means*; AUTO_INCREMENT gaps after the SQL demo do not matter.)
3. **Detectability.** Would you notice if it bit? (A cross-store failure leaves a recommendation without an explanation — visible. A stale crowding profile on a festival day would silently under-allocate.)
4. **Fix cost.** Is it a configuration change, a new feature, or a different architecture? (Holidays need data and a feature; intraday reassignment needs a new optimization model.)

## Future work

The roadmap orders ideas roughly by value. None is implemented.

| Area | Next steps | Builds on |
|---|---|---|
| **Data** | Real ridership from ticketing (ETM) data; holidays, events and seasonality; real fares | Replace the generator stage; keep the schema |
| **Forecasting** | Multi-day horizons; hourly or band-level forecasts; weather and event features; scheduled retraining with drift monitoring | `model_version` registry already supports many models |
| **Optimization** | Intraday reassignment (relax D1); crew scheduling (D7); mixed bus types (D12); depot and dead-running constraints; re-scoring of edited recommendations | Compatibility tables and triggers already exist |
| **Administration** | CRUD pages for routes, stops, staff; event-log viewer; separate planner and approver roles (separation of duties) | The role claim in the JWT |
| **Passengers** | Stop map; real-time arrivals (GTFS-Realtime); Kannada language support; accessibility audit; mobile admin | Public API |
| **Operations** | Production deployment (WSGI, TLS proxy, least-privilege users, shared rate limiting, backups); CI running all suites; load testing | Chapter 15's list |

> [!EX] Project ideas for you
> Each of these is a self-contained extension that would teach you a lot about one part of the system:
> 1. **Holidays.** Add `is_holiday` back to `calendar_date`, generate lower demand on a few dates, add the flag as a feature, and measure the effect on forecast error on those days.
> 2. **Re-scoring.** Add an endpoint that evaluates an edited recommendation's expected standee-trips with the optimizer's scoring function (no solving), and show it on the detail page.
> 3. **Two roles.** Add a PLANNER role that may generate and edit but not approve; enforce it in `@admin_required` and in `sp_approve_recommendation` (check the approver's role in SQL as well — defence in depth).
> 4. **A second bus type.** Add a 30-seat midi-bus, make some routes incompatible with it, and observe the optimizer choose *which* buses go where, not only how many.
> 5. **CI.** Write a GitHub Actions workflow that starts the two databases as services and runs `python -m pytest` and `npm test`.

> [!Q] Check your understanding
> 1. Explain circularity in your own words. Why does it not make the ML work pointless?
> 2. Give one limitation that biases results in the optimizer's favour, and one that biases against it.
> 3. Why is "edited recommendations are not re-scored" a usability risk for administrators?
> 4. Which roadmap item would require the largest change to the *database schema*? Justify.
