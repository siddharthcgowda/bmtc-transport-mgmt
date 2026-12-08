# Database interaction with ML and optimisation {#mlopt}

| {w:13,43,44} Step | Reads (MySQL / MongoDB) | Writes |
|---|---|---|
| ML training (`bmtc_ml train`) | `v_route_daily_summary` (route, date, `total_boarded`, standee and overcrowded trips); `route` with a `route_stop` count | `model_version` (4 rows: train window Jul–Oct, **test-month** metrics, `artifact_path`, `mongo_run_id`); November test `demand_prediction`; one `ml_runs` document; model files in git-ignored `ml/artifacts/` |
| Forecast (`predict --date`) | History up to the day before; the deployed model is named by the latest `ml_runs` document | `INSERT IGNORE calendar_date`, then 20 `demand_prediction` rows with `lower_bound`/`upper_bound` (empirical −10.0 % / +11.5 %) |
| Optimizer (`bmtc_optim recommend`) | `CALL sp_refresh_route_profiles` over the 28 days before the target (**rewrites** `route_band_profile`); load quantiles from `v_trip_load` with `AVG(max_onboard) OVER (PARTITION BY route_id, cal_date, band_id, direction)`; `demand_prediction`; `route` ⋈ `service_policy` ⋈ `v_route_min_service`; `CALL sp_available_buses`; `route_bus_type_compat`; status quo = `daily_allocation` on the latest day ≤ target | In **one transaction**: an `allocation_recommendation` row (PENDING, objective values, `mongo_run_id`), 237 `recommendation_line` rows and 20 `recommendation_route_summary` rows. Then an `optimization_runs` document. **Never** `daily_allocation` |
| Admin review (API) | Recommendation header, lines and route summary; the `optimization_runs` document by `mongo_run_id`; `day_operated` flag | Line edits (`is_admin_edit = 1`; triggers allow them only while PENDING and re-check availability); `sp_reject_recommendation`; `sp_approve_recommendation` |

**Predictions, routes and dates.** The key `(route_id, cal_date, model_version_id)` lets several models predict one route-day; `ck_dp_interval` enforces lower ≤ prediction ≤ upper; a future day is first added to `calendar_date`, so the date FK holds.

**Current versus suggested allocations.**

| | Official allocation | Suggested allocation |
|---|---|---|
| Tables | `daily_allocation` (+ `allocation_history`, `trip` FK) | `allocation_recommendation`, `recommendation_line`, `recommendation_route_summary` |
| Written by | Admin manual edit or swap; `sp_approve_recommendation` | Optimizer (PENDING); admin line edits while PENDING |
| Validated by | `trg_daily_allocation_bi/bu` → `fn_allocation_error` | `trg_recommendation_line_bi/bu/bd` → the same function + PENDING check |
| Lifecycle | Frozen once trips exist (composite FK) | PENDING → APPROVED / REJECTED / SUPERSEDED; at most one APPROVED per date |
| Audited by | `allocation_history` (trigger, `changed_by` = `@app_user_id`) | `created_by`, `reviewed_by`, `reviewed_at`, `review_note` |

**How the rules stop invalid recommendations.** A bus that breaks down after generation is flagged on the recommendation page and refused at approval by the BEFORE INSERT trigger, so the whole approval rolls back. A day that has already operated cannot be replaced (composite FK; the API reports a 409 first, D43). The optimizer itself is checked: the verified run reported `daily_allocation_unchanged: True` (checksum before and after), and a unit test scans the optimizer package for writes to `daily_allocation`.

**Result reaching the admin in the verified run.** The 1 Dec recommendation stores `expected_standee_trips = 1518.1`, `buses_used = 237`, `changes_vs_current = 27`, `solver_status = Optimal/Optimal`; its MongoDB document holds the current allocation's 3,191.4 expected standee-trips and 5,648.2 → 3,235.4 at the forecast's upper bound. The API joins the MySQL rows with that document for the review page.
