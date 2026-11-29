# Decision Register

Records each significant design decision, its status and the reasoning behind it.
Status values: **Approved** (agreed by the team), **Proposed** (awaiting approval),
**Superseded** (replaced by a later decision).

| ID | Decision | Status | Rationale |
|---|---|---|---|
| D1 | Time bands are used **only** to estimate how daily demand is distributed over the day and to evaluate overcrowding. Every bus serves exactly one route for the whole day; there is no intraday reassignment. | Approved | Standing is driven by peak-period loads; daily totals alone would hide peak overcrowding. |
| D2 | Passenger demand is generated independently of fleet supply. There is no `left_behind` field. Passengers who cannot board a full bus (crush limit) wait for the next service on the same route and direction; every passenger eventually boards. | Approved | Keeps daily boardings equal to daily demand (a clean ML target) while still producing overcrowding. Documented as a simulation assumption. |
| D3 | Scope: 15–25 routes that originate from or terminate at Banashankari TTMC, served by one notional fleet pool. Every reference record carries a source URL and a provenance label (`verified` / `approximate` / `synthetic`). No unverifiable BMTC fact is presented as real. | Approved | Manageable scope; academic honesty about data origin. |
| D4 | Tickets are stored only as aggregates per trip × fare stage pair × fare category. No individual ticket records. | Approved | Six months of individual tickets would be ~10–15 M rows with little analytical benefit. |
| D5 | MongoDB stores complaints, ML/optimization run documents and event logs. Recommendations, allocations and all integrity-critical data stay in MySQL. | Approved | Mongo is used only where documents are genuinely semi-structured; approval must be transactional. |
| D6 | The optimizer enforces compatibility, minimum service and reserve-bus rules. | Approved | Detailed in N2 and N3. |
| D7 | Drivers and conductors are operational records only; they are not part of the optimization. | Approved | Keeps the optimization focused and explainable. |
| D8 | Data period 1 Jun – 30 Nov 2026. Chronological split: train Jun–Sep, validate Oct, test Nov. | Approved | Covers monsoon and several major holidays; chronological split prevents leakage. |
| D9 | Build order: database → data → ML → optimizer → backend → frontend. | Approved | De-risks the novel components first and fixes the interfaces the backend wraps. |
| D10 | Passengers do not log in; complaints are tracked with a tracking code. Admins authenticate with JWT (HttpOnly cookie) and bcrypt-hashed passwords. | Approved | Minimises scope without compromising admin security. |
| N1 | Overcrowding is evaluated separately for each direction (towards TTMC and away from TTMC). | Approved | Peak flows are directional; a combined figure would understate peak-direction crowding. |
| N2 | Two-stage (lexicographic) optimization: Stage 1 minimises minimum-service shortfall then standee-trips; Stage 2 holds standing at its optimum and minimises changes versus the current allocation, then buses used. Reserve floor ρ defaults to 0 % and is configurable by the admin. | Approved | Avoids arbitrary objective weights; surplus buses stay in reserve rather than being assigned arbitrarily. |
| N3 | Minimum buses per route are derived from a configurable maximum-headway policy: `m[r] = max(1, ⌈C[r] / H_max[service_type]⌉)`. | Approved | Standard transit fleet-sizing relation; no hand-picked bus counts. |

## Process decisions

| ID | Decision | Status |
|---|---|---|
| P1 | Milestone-based commits. Each milestone is tested, reviewed by the team and approved before it is committed and pushed. | Approved |
| P2 | `main` is kept stable. Substantial modules (Milestones 2–6) are developed on `feature/<module>` branches and merged after approval. No pull requests unless requested. | Approved |
| P3 | Generated datasets, trained model binaries and database dumps are not committed; they are reproducible from code + seed. Dumps may be attached to a GitHub Release. | Approved |
| P4 | Secrets live only in `.env` (git-ignored). `.env.example` contains placeholders. | Approved |
