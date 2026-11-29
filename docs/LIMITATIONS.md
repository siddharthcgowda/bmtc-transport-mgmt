# Assumptions and Limitations

> Draft — expanded as each milestone is completed.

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
13. **Short history.** Six months cannot capture annual seasonality, and holiday effects are
    estimated from a small number of holidays.

## 4. Scope

14. Only routes originating from or terminating at Banashankari TTMC; one notional fleet pool.
15. Drivers and conductors are not optimised; crew availability is assumed sufficient.
16. Reference data that could not be verified from public sources is labelled
    `approximate` or `synthetic` and must not be cited as BMTC fact.
