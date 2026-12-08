# Design decisions {#decisions}

Every non-trivial project is a sequence of choices between reasonable alternatives. This project recorded its choices in `docs/DECISIONS.md`: 48 numbered decisions (D1–D48), three optimization notes (N1–N3) and four process rules (P1–P4), each with a status and a rationale. This chapter does not repeat them one by one. It groups them by theme, explains the alternative that was *not* chosen and why, and shows how decisions constrain each other. The complete register is summarised at the end.

> [!KEY] Why keep a decision register
> Code shows *what* was built. It rarely shows *why*, or what else was considered. A decision register lets a newcomer (or an examiner, or you in six months) understand a design without reconstructing the discussion — and makes it obvious which assumptions to revisit if circumstances change. Each entry here names the alternative, the reason, and its status: *Approved* by the team, *Implemented* in a milestone, or *for review* when the implementer made a call the team should confirm.

## Theme 1 — The human stays in charge

| ID | Decision |
|---|---|
| D26 | The optimizer writes only PENDING recommendations; never `daily_allocation` |
| D30 | The official allocation changes only through approval (one transaction) or explicit manual edits |
| D36 | The UI's Generate calls only the recommendation endpoint; approval needs a ticked "I have reviewed" box |
| D43 | Operated days are refused explicitly |

**The alternative not chosen:** an optimizer that applies its result automatically each night. That is simpler and common in industry, but it makes the model's errors operational errors, removes accountability, and would make the project's riskiest component (a solver fed with forecasts from synthetic data) the one with the most power.

**How it is enforced** — at four independent levels, which is the point:

1. Code structure: the optimizer package has no write path to the table; a static test scans its source.
2. Runtime: the service compares a checksum of `daily_allocation` before and after generation.
3. Database: only `sp_approve_recommendation` copies lines, inside one transaction, revalidating every bus.
4. Interface: explicit confirmation naming the consequence.

## Theme 2 — Which store holds what

| ID | Decision |
|---|---|
| D5 | MongoDB for complaints, ML/optimization run documents, event logs; everything integrity-critical in MySQL |
| D4 | Tickets only as aggregates (trip × fare category × slab) |
| D21 | Every model, including baselines, is a `model_version` row; predictions in MySQL; run detail in Mongo |

**The alternative not chosen:** one database for everything. MySQL alone could store complaints as JSON columns; MongoDB alone could store allocations as documents. The split follows the shape and the guarantees each kind of data needs:

| Data | Needs | Store |
|---|---|---|
| Allocations, recommendations, trips | Foreign keys, multi-row transactions, triggers, joins | MySQL |
| Complaints | Optional, varying fields; a status-history array; free text | MongoDB |
| ML run / optimizer explanation | Nested, variable structure; written once, read whole | MongoDB |
| Event logs | Append-only, high volume, schema loose | MongoDB |

The rule "if approval depends on it, it is in MySQL" means the critical transaction never spans two stores. The price is the cross-store issues discussed in Chapter 13 (references checked in code; best-effort event log written after the MySQL commit).

**D4** trades analytical detail for size: individual tickets would have been about 36 million rows (one per boarding) with no analysis that needs them; aggregates are 7.65 million rows and answer every revenue question asked.

## Theme 3 — Honest data

| ID | Decision |
|---|---|
| D3 | Every reference record carries a provenance label and source URL; nothing unverifiable is presented as real |
| D11 | Public holidays out of scope |
| D12 | One synthetic bus type: seats 40 < rated 60 < crush 80 |
| D13 | Ambiguous routes 500-A and V-500A excluded |
| D14 | Synthetic stop-count fares, not BMTC fares |
| D15 | "Banashankari Bus Station" in GTFS = Banashankari TTMC (documented) |
| D35 | Provenance chips and notices in the interface |

**The alternative not chosen:** "realistic-looking" invented values presented without labels. That would make the screenshots more convincing and the project less honest. Each of these decisions removes a fact the team could not verify (holiday calendars, fleet specifications, fare rules) and replaces it with a clearly labelled assumption in one configurable place (`05_synthetic_defaults.sql`, `datagen/config.yaml`).

**Consequences ripple.** D12 (one bus type) means the optimizer effectively chooses *how many* buses each route gets; Stage 2 then decides *which* buses, keeping individual assignments stable. The compatibility table and triggers are kept as a mechanism and tested with a second, test-only bus type, so a mixed fleet would need data, not schema changes. D14 introduced a new table (`fare_slab`), three functions and a procedure, and changed the ticket aggregate's grain.

## Theme 4 — The simulation

| ID | Decision |
|---|---|
| D1 | Each bus serves one route all day; time bands only for estimating crowding |
| D2 | Demand independent of supply; passengers who cannot board wait for the next bus; everyone eventually boards |
| D16 | Trips generated from each day's allocation at an even headway, not replayed from the real timetable |
| D17 | Synthetic operating policy (service hours, max headways, layover, five bands) |
| D18 | "Current practice" allocation: home routes, spares replace breakdowns, up to 2 buses moved monthly |
| D27 | Scheduling fix: even headway `cycle/n` in each direction (the earlier version bunched departures) |
| N1 | Crowding evaluated per direction |

**D2 is the most consequential modelling choice.** If passengers who could not board simply vanished (a `left_behind` count), daily boardings would depend on the fleet: more buses → more boardings. The ML target would then mix demand with supply, and a model trained on history would learn the old allocation's effect. Making demand independent of supply keeps the forecast target clean — total boardings equal total demand — at the cost of not modelling lost passengers (Limitation 8).

**D18 deliberately makes the baseline imperfect.** A historical allocation that was already optimal would leave nothing for the optimizer to improve, and the backtest would show nothing. Home routes plus slow monthly adjustment are a plausible description of manual practice, and the documentation says so.

**D27 is a lesson in validation.** The original generator alternated start terminals by bus index; with an odd number of buses this produced gaps of about 4 and 12 minutes instead of 8. It was found only when the optimizer's validation compared expected and simulated loads (Milestone 4), fixed, and the whole dataset regenerated. Decisions marked "for review" exist precisely so such calls can be revisited.

## Theme 5 — Forecasting methodology

| ID | Decision |
|---|---|
| D8 | Six months of data; chronological split |
| D19 | One-day-ahead forecast; 16 features using only information up to d−1; train Jul–Sep, validate Oct, test Nov, refit on Jul–Oct |
| D20 | Model selection by validation MAE only; the test month is evaluated once |
| D21 | All models registered; empirical 10–90 % intervals from validation errors |

**The alternatives not chosen:** random K-fold cross-validation (leaks the future into training for time series), selecting on test error (optimistic), deep learning (no benefit at 20 routes × 120 days, harder to explain). Chapter 11 discusses each. D20 is a discipline more than a technique: once you look at test results and change anything, the test set has become a validation set.

## Theme 6 — Optimization formulation

| ID | Decision |
|---|---|
| D6 | Compatibility, minimum service and reserve rules enforced |
| N2 | Two-stage lexicographic optimization; reserve floor ρ default 0 |
| N3 | Minimum buses $m_r = \max(1, \lceil C_r / H^{max}_{s(r)} \rceil)$ |
| D22 | Uneven-loading term with J = 20 load quantiles |
| D23 | Profiles and quantiles from the 28 days before the target date |
| D24 | Status quo = latest allocation limited to available buses; predictions from the deployed model |
| D25 | PuLP pinned to 2.9.0 (bundles CBC) |
| D7 | Crews not optimized |

**N2 instead of a weighted sum.** A single objective "standees + λ·changes" forces someone to choose λ — how many standing passengers is one bus move worth? No defensible number exists. Lexicographic optimization states the priority directly: first meet minimum service, then minimise standing, *then* among equally good solutions prefer the fewest changes. Each stage has a clear meaning and the result is explainable to an administrator.

**N3 instead of hand-picked minimums.** Minimum service follows from a policy (maximum headway per service type) and a physical quantity (cycle time), so changing the policy in Settings changes every route's minimum consistently — which the integration suite tests.

**D22 extends the approved model without replacing it.** With J = 1 it is exactly the band model; with J = 20 it captures standees on fuller-than-average trips. Chapter 12's backtest shows why it mattered: the plain band model captured only 39 % of simulated standees, the extended model 81 %.

## Theme 7 — The application

| ID | Decision |
|---|---|
| D10 | Passengers do not log in; tracking codes for complaints |
| D28 | API conventions: public vs admin prefixes, uniform errors, strict validation, 409 with trigger messages, parameterised SQL, views and procedures reused |
| D29 | Session security: HttpOnly cookie JWT, double-submit CSRF, bcrypt, rate limit, no default accounts, weak secrets refused |
| D31 | Complaint workflow with conditional updates; event logs |
| D32 | React 18 + TS 5.9 + Vite 6 + MUI 6 + Recharts 2 + React Router 7; exact pins |
| D33 | Same-origin API access through the Vite proxy |
| D34 | Browser session handling via `/auth/me` and 401 listeners |
| D37 | Admin dates in the URL; the API picks a meaningful default |
| D38 | Accessible charts, each with a table |
| D40 | No new endpoints for the frontend milestone; gaps recorded |
| D44 | The API extends the calendar for planning days |
| D45 | Integration fixes: unavailable buses flagged, operated days read-only, dialogs reset, accessible names |

**D28's "409 with the trigger's message"** is what makes the database-centric design usable: the rules live in one place (SQL), and their messages reach the user unchanged. Without it, every rule would need a duplicate check in Python to produce a readable error, and the two copies would drift apart.

**D40** shows scope discipline: the frontend milestone was not allowed to grow the API. Missing pages (route and staff editing, an audit-log viewer, a stop map) are listed as limitations rather than half-built.

## Theme 8 — Testing and release

| ID | Decision |
|---|---|
| D39 | Vitest with mocked fetch; Playwright smoke script |
| D41 | E2E stack cloned into `bmtc_e2e`; throw-away admin; production build |
| D42 | Two E2E layers outside the default pytest run |
| D46 | SQL demonstration script, executed by the integration suite |
| D47 | Release `v1.0.0` with notes; no data dump attached |
| D48 | Validation counts only the generated calendar |
| P1–P4 | Milestone commits after team approval; `main` stable, feature branches; no generated data or models committed; secrets only in `.env` |

**P3 and D47** rely on determinism: because every artefact is reproducible from code and seed in about five minutes, publishing a 215 MB dump would add nothing but a second source of truth that could drift from the code.

## How decisions interact

Decisions are not independent. A few chains worth tracing:

- **D2 → D19 → N2.** Supply-independent demand gives a clean forecast target (D19), which feeds the optimizer's expected standee-trips (N2). If D2 changed, the ML target and the backtest would both need rethinking.
- **D12 → D14 → `trip_ticket_summary`.** One bus type made capacity a single number; the stop-count fare model replaced published fares; the ticket aggregate's grain changed to fare slab.
- **D26 → D30 → D36 → D43.** Recommendation-only optimization requires an approval path (D30), an interface that makes approval deliberate (D36), and clear handling of days that can no longer be changed (D43).
- **D44 → D48.** Letting the API add calendar days for planning broke a validation count, which needed its own decision.

## The register at a glance

| ID | Short title | ID | Short title |
|---|---|---|---|
| D1 | One route per bus per day; bands for crowding | D25 | PuLP 2.9.0 pinned (CBC bundled) |
| D2 | Demand independent of supply; carry-over boarding | D26 | Recommendations only |
| D3 | Scope and provenance labels | D27 | Even-headway scheduling fix |
| D4 | Ticket aggregates only | D28 | API conventions |
| D5 | MongoDB for documents only | D29 | Session security |
| D6 | Compatibility, minimum service, reserve | D30 | Who may change the allocation |
| D7 | Crews not optimised | D31 | Complaint workflow and audit |
| D8 | Six months; chronological split | D32 | Frontend stack and versions |
| D9 | Build order DB → data → ML → optim → API → UI | D33 | Same-origin API in development |
| D10 | No passenger login; admin JWT + bcrypt | D34 | Browser session handling |
| D11 | No public holidays | D35 | Provenance labels in the UI |
| D12 | One synthetic bus type 40/60/80 | D36 | Recommendation review UX |
| D13 | 500-A and V-500A excluded | D37 | Admin dates in the URL |
| D14 | Stop-count fare slabs | D38 | Accessible charts |
| D15 | TTMC identity | D39 | Frontend testing |
| D16 | Trips generated from the allocation | D40 | No new endpoints for the UI milestone |
| D17 | Synthetic operating policy | D41 | Isolated E2E stack |
| D18 | Current-practice allocation | D42 | Two E2E layers outside pytest |
| D19 | ML setup | D43 | Operated days reported explicitly |
| D20 | Select on validation MAE | D44 | Planning days after the data |
| D21 | Storage of ML outputs | D45 | Frontend integration fixes |
| D22 | Uneven-loading term | D46 | SQL demonstration script |
| D23 | Trailing 28-day window | D47 | Release packaging |
| D24 | Status quo and deployed model | D48 | Validation counts the generated calendar |
| N1 | Crowding per direction | P1 | Milestone commits after approval |
| N2 | Two-stage lexicographic ILP | P2 | Stable `main`, feature branches |
| N3 | Minimum buses from max headway | P3 | No generated data in git |
| | | P4 | Secrets only in `.env` |

> [!Q] Check your understanding
> 1. Pick any decision marked "for review" and argue the alternative. What would change in the code and the results?
> 2. Explain why D2 is necessary for the ML target to be meaningful.
> 3. Why is a lexicographic objective easier to defend to an administrator than a weighted sum?
> 4. Trace what would have to change if the fleet had two bus types with different capacities (start from D12).
