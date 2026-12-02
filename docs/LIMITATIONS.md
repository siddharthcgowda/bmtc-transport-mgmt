# Assumptions and Limitations

> Final for the v1.0.0 release. Security limitations are detailed in [`SECURITY.md`](SECURITY.md);
> planned improvements are in [`ROADMAP.md`](ROADMAP.md#future-scope).

This project is built on **synthetic operational data**. All conclusions about forecast
accuracy and overcrowding reduction apply to the simulated system, not to real BMTC
operations.

## 1. Time-band demand estimation and overcrowding evaluation

The optimizer assigns each bus to one route for the whole day, but evaluates crowding in
time bands (e.g. early, morning peak, midday, evening peak, late) and separately per
direction. The following limitations apply.

1. **Uniform distribution within a band.** Passengers in a band are assumed to be spread
   evenly over all trips in that band. Real loads are uneven (bus bunching, irregular
   arrivals), so the computed standee-trips are a **lower bound** on actual standee-trips:
   Σ max(0, loadₖ − seats) ≥ max(0, Σ loadₖ − Σ seats).
2. **Band granularity.** A short spike inside a long band is averaged away. Narrower bands
   are more precise but make each band's historical share noisier.
3. **Static profiles.** The demand share `h` and critical-load ratio `α` are historical
   averages; they do not adapt to the forecast or to unusual days (festivals, heavy rain).
4. **Fractional trips.** `τ[r,b]` is an average number of trips per bus per band; real
   timetables have whole trips and band boundaries split cycles.
5. **Fixed cycle times.** Round-trip times do not vary with traffic; actual peak-hour
   capacity is likely lower than modelled.
6. **Seats as the comfort threshold.** Standing up to crush capacity is penalised, not
   forbidden; passenger comfort is reduced to a single seated/standing distinction.
7. **Forecast error propagation.** Errors in predicted daily demand flow directly into the
   expected loads. The upper-interval what-if run partially exposes this.

## 2. Synthetic demand and boarding simulation

8. **Demand is independent of supply.** Crowding does not cause passengers to switch to
   other modes, and suppressed demand is not modelled.
9. **Carry-over boarding.** Passengers who cannot board a full bus (crush limit) wait for
   the next service on the same route and direction and always board eventually. Extra
   waiting time is not measured. Carry-over smooths loads across consecutive trips, which
   partially agrees with assumption 1 within a band but not across band boundaries.
10. **End-of-service boundary.** Passengers still waiting at the end of service board the
    last trip, which may exceed the crush limit; these cases are counted and kept rare.
11. **Ticketing proxy.** In real BMTC operations, ticket counts may not equal boardings (for
    example, pass holders may not receive a ticket per journey). Synthetic data assumes every
    boarding is recorded.

## 3. Forecasting

12. **Circularity.** The model learns patterns the generator was designed to produce;
    test-set accuracy demonstrates pipeline correctness, not real-world validity.
13. **Short history, no calendar events.** Six months cannot capture annual seasonality, and
    public holidays, festivals and school terms are not modelled at all (decision D11). Real
    demand on such days would differ from the weekday/weekend pattern the model learns.

## 4. Scope

14. Only routes originating from or terminating at Banashankari TTMC; one notional fleet pool.
15. Drivers and conductors are not optimised; crew availability is assumed sufficient.
15a. **Homogeneous fleet (D12).** All buses share one synthetic bus type (seating 40, rated 60,
    crush 80). Real BMTC fleets mix ordinary, AC (Vajra / Vayu Vajra) and electric buses with
    different capacities; here Vajra and Vayu Vajra routes are served by the common type, and the
    route's service type only selects its headway policy. Capacity values are synthetic assumptions.
15b. **Simplified fares (D14).** Fares follow illustrative synthetic stop-count slabs, the same
    for every route and service type. Real BMTC fares depend on distance stages and service type
    (AC services cost more) and differ from these values. Stop intervals ignore the varying
    distance between stops. Fares affect only revenue figures, not demand or crowding.
16. Reference data that could not be verified from public sources is labelled
    `approximate` or `synthetic` and must not be cited as BMTC fact.

## 5. Reference data

17. **Secondary source.** "Verified" reference data comes from bmtc-gtfs, an open dataset
    derived from the official Namma BMTC app, not from an official BMTC data release. Its
    publisher warns that the app's timetables and stop timings are known to contain errors.
18. **Route "popularity"** is measured by scheduled trip frequency, not ridership (ridership is
    not published).
19. **Canonical stop pattern.** Each route-direction is represented by its most frequent stop
    sequence; minority variants (short turns, diversions) are not modelled.
20. **Running times** are medians of scheduled (not observed) times and exclude layover.

## 6. Synthetic data generation (Milestone 2)

21. **Trips are not the real timetable.** Trips are staggered round trips generated from each
    day's allocation (D16). Real departure times, short turns and depot runs are not replayed.
22. **Stylised demand shape.** A 50/50 direction split, smooth two-peak daily curves and four
    route profiles chosen by far terminal are simplifications. Route factors and profiles are
    synthetic, not measured.
23. **Timetable-aware arrivals.** Each stop's arrivals are spread over the hours that stop is
    served, so passengers never arrive after the last bus. Real demand outside service hours is
    ignored.
24. **Operations simplified.** Scheduled running times are fixed; actual times add random delay
    and a peak/off-peak factor but do not depend on crowding. Each bus has one driver and one
    conductor per shift; rest rules beyond one weekly day off are not modelled.
25. **Complaints are illustrative.** Rates depend on crowding and delay through assumed
    parameters, and the text is templated.
26. **Synthetic policy values** (headways, layover, time bands, planner behaviour) are explicit
    assumptions (D17, D18), not BMTC rules.

## 7. Demand prediction (Milestone 3)

27. **Synthetic validity only.** The model is trained and tested on generated data, and the
    features mirror the generator's structure (weekly pattern, day-to-day persistence). Real
    demand has influences the generator lacks (events, weather, holidays, network changes).
28. **One day ahead only.** Forecasts need the previous day's observed demand; multi-day-ahead
    forecasting is not implemented.
29. **Short history.** Three months of training data (plus one for validation) cannot capture
    seasonality. Tree models cannot extrapolate beyond the demand levels seen in training.
30. **Empirical intervals.** Prediction bounds are percentiles of one month of validation errors,
    applied as relative bands. They are not calibrated probabilistic guarantees, and are the same
    for every route.
31. **Per-route R² is low** on some routes because their day-to-day variation is mostly random
    noise. MAE and WAPE are the more meaningful accuracy measures here.

## 8. Allocation optimizer (Milestone 4)

32. **Approximate crowding model.** Standee-trips are estimated from daily predicted demand, fixed
    time-band shares, a peak-load ratio and the recent spread of trip loads. Waiting passengers,
    bunching caused by delays and crush-capacity effects are only reflected through that history.
    The independent simulation in the backtest is the better guide to real effect.
33. **Trip-load spread is measured under the old allocation.** Relative trip loads come from the
    last four weeks of current-practice operation; a very different allocation could change them.
34. **One-day horizon.** Each day is optimized on its own; there is no multi-day planning or
    penalty for frequent changes beyond Stage 2.
35. **Drivers, depots and dead mileage** are not modelled; every available bus is assumed able to
    serve any compatible route from the start of service.
36. **Validated only in simulation.** The backtest compares allocations inside the same synthetic
    world that generated the data; it cannot show the effect on real BMTC operations.

## 9. Backend API (Milestone 5)

37. **Development server only.** `flask run` is used locally. A deployment would need a WSGI server,
    HTTPS (`JWT_COOKIE_SECURE=true`) and a reverse proxy; none is configured here.
38. **Login rate limiting is in memory**, per process. It resets on restart and is not shared between
    several server processes.
39. **One role.** All administrators have the same rights. There is no self-service password reset;
    passwords are set with the `backend.manage` CLI.
40. **Cross-store writes are not atomic.** A recommendation's MySQL rows commit before its MongoDB
    explanation is written; if MongoDB failed in between, the recommendation would exist without its
    explanation (it can still be reviewed and approved). Audit events are best effort.
41. **Long requests.** Recommendation generation runs synchronously (about 2–3 s on the full
    dataset); there is no background job queue.

## 10. Frontend (Milestone 6)

42. **Not every architecture §7 admin feature has a page.** Create/edit/delete of routes, stops,
    route stops and staff, an audit-log viewer and a stop map are not built: the API has no
    endpoints for them (D40). Buses can be retired or reactivated and maintenance can be recorded.
43. **Development and preview servers only.** `npm run dev` / `npm run preview` proxy `/api` to Flask.
    A deployment would serve `frontend/dist` and the API from one origin behind a reverse proxy
    (with HTTPS), or list the frontend origin in `CORS_ORIGINS`.
44. **Edited recommendations are not re-scored.** After an admin moves or removes buses, the page
    shows the new bus counts per route, but the expected standee-trips remain the optimizer's
    estimate for its original proposal.
45. **"Next departures" use the browser's clock and the published timetable** (reference data);
    they are not real-time arrivals. Crowding levels and fares are synthetic.
46. **Desktop-first admin layout.** The admin area uses a permanent side menu and wide tables;
    passenger pages work on narrow screens, the admin pages are meant for desktop browsers.

## 11. Integration and testing (Milestone 7)

47. **The end-to-end suites need the full local build.** `python e2e/run.py` requires Docker, the
    generated dataset, trained models and Node dependencies (`frontend/`, `e2e/`); it takes about
    three minutes and is not part of `python -m pytest`. There is no CI configuration.
48. **Browser coverage is desktop Chromium only** (1400 × 900). Other browsers and phone layouts were
    not tested automatically.
49. **The SQL demo leaves AUTO_INCREMENT gaps.** Its writes are rolled back, but MySQL does not reuse
    the identifiers they consumed (for example one `maintenance_id`).
50. **Planning beyond the data extends the date dimension.** Maintenance or manual allocations for
    later days add `calendar_date` rows (D44); demand for those days can only be forecast one day
    after the last observed day.
51. **No load or security testing.** The suites check functional behaviour, session and CSRF rules;
    performance under concurrent users and penetration testing are out of scope.

## 12. Release (Milestone 8)

52. **Fresh-clone check in one environment.** The setup steps were verified from a fresh clone on
    Linux (Docker 29, Python 3.13, Node 22). Windows and macOS were not tested; Python packages were
    already installed in that environment, so only the project steps (not the package downloads) were
    exercised from scratch.
53. **No data dump is published.** The dataset (~215 MB) and models are rebuilt deterministically in
    about five minutes, so the release ships code and documentation only (P3).
54. **Screenshots show the synthetic dataset** at the release date, captured from an isolated copy;
    numbers in them change if the generator configuration or seed is changed.

