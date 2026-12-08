# Concepts you need first {#concepts}

This chapter collects every idea from outside a standard CS curriculum that the rest of the book relies on. Read it once now; come back to it when a later chapter uses a term you do not recognise. Each section ends by naming where the concept is used.

## Public-transport vocabulary

### Routes, directions, stop patterns

A **route** (for example `375-D`) is a named service between two **terminals**. In this project one terminal of every route is Banashankari TTMC, so each route has two **directions**: `FROM_TTMC` (away from the TTMC) and `TO_TTMC` (towards it). A **stop pattern** is the ordered list of stops a bus visits in one direction. Patterns differ by direction (one-way streets, different stops on each side of a road), which is why the project stores them separately in `route_stop`, keyed by `(route_id, direction, stop_sequence)`.

### Running time, layover, cycle time

- **Running time**: minutes a bus takes to travel from one terminal to the other. The **round-trip running time** $RT$ is the sum of both directions.
- **Layover**: time a bus waits at the terminals (driver rest, timetable recovery). BMTC does not publish it, so the project assumes `layover = max(10, round(0.1 · RT))` minutes (decision D17).
- **Cycle time** $C = RT + \text{layover}$: the time between two consecutive departures of the *same* bus from the TTMC.

### Headway and fleet size

**Headway** $H$ is the time between consecutive buses in the same direction. If $n$ buses run evenly spaced on a route with cycle time $C$, each bus completes one cycle in $C$ minutes, so departures are $C/n$ minutes apart:

$$ H = C / n \qquad\Longleftrightarrow\qquad n = C / H. $$

This is the most important relation in transit operations planning. A policy that headways must never exceed $H_{\max}$ (30 minutes for Ordinary services, 40 for Vajra, 60 for Vayu Vajra in this project) therefore gives a **minimum number of buses**:

$$ m_r = \max\left(1,\ \left\lceil C_r / H_{\max} \right\rceil\right). $$

This is decision **N3**. You will see it computed in SQL (view `v_route_min_service`), in the generator (`fleet.min_service`) and used as a constraint in the optimizer.

> [!EX] Minimum buses for route 375-D
> Route 375-D (Ordinary) has $RT = 67.3$ min. Layover $= \max(10, \text{round}(6.73)) = 10$ min, so $C = 77.3$ min. With $H_{\max} = 30$: $m = \lceil 77.3 / 30 \rceil = \lceil 2.58 \rceil = 3$ buses. With three evenly spaced buses the headway is $77.3/3 \approx 25.8$ minutes, under the 30-minute policy; with two it would be 38.7 minutes, over it.

### Trips per bus

In a service day from 05:00 to 23:00 (1,080 minutes), one bus completes $\lfloor 1080 / C \rfloor$ full cycles, each consisting of two one-way **trips**. The generator uses `trips_per_bus = 2 · ⌊1080 / C⌋`. For 375-D: $2 \cdot \lfloor 1080/77.3 \rfloor = 2 \cdot 13 = 26$ trips per bus per day.

### Capacity: seating, rated, crush

A bus has three capacities, and the difference matters:

| Capacity | Meaning | Value in this project (D12) |
|---|---|---|
| Seating | Maximum seated passengers | 40 |
| Rated | Designed total load (seated + comfortable standing) | 60 |
| Crush | Absolute maximum; nobody else can board | 80 |

A **standee** (standing passenger) is anyone on board beyond the seats. For one trip the number of standees at its busiest point is $\max(0, \text{peak load} - \text{seats})$. The project's measure of overcrowding is **standee-trips**: the sum of that quantity over trips. A route-day with 10 trips each peaking at 55 passengers has $10 \times 15 = 150$ standee-trips. The crush capacity is used only by the simulator, as the hard boarding limit.

### Time bands and peaks

Demand is not uniform over the day. The project divides the day into five **time bands** (decision D1): EARLY (00:00–07:00), AM_PEAK (07:00–10:30), MIDDAY (10:30–16:30), PM_PEAK (16:30–20:00) and LATE (20:00–24:00). Demand is **directional**: in the morning most people travel away from residential areas (here, for most routes, *away from* the TTMC towards work), and in the evening the flow reverses. Evaluating crowding separately per direction (decision N1) matters: averaging both directions would halve the apparent peak.

@fig demand_tod.png | Synthetic time-of-day intensity for one route profile: a morning peak dominates the FROM_TTMC direction, and the mirrored evening peak dominates TO_TTMC. Shaded areas are the five time bands. | 0.9

### GTFS

The **General Transit Feed Specification** is the standard format in which transit agencies publish schedules: a set of CSV files (`routes.txt`, `stops.txt`, `trips.txt`, `stop_times.txt`, `calendar.txt`, …). The project's reference data comes from a community GTFS feed for BMTC. Chapter 9 explains how it is reduced to the 20 routes.

## Database concepts beyond the basics

You know tables, keys, joins and normal forms. The project also relies on the following MySQL features; Part II shows each one in context.

- **Generated columns.** A column whose value is computed from other columns of the same row: `day_of_week TINYINT GENERATED ALWAYS AS (DAYOFWEEK(cal_date)) STORED`. `STORED` means it is materialised on write and can be indexed — including with a `UNIQUE` constraint, which enables a powerful trick (Chapter 4).
- **CHECK constraints.** Enforced by MySQL since version 8.0.16. Before that they were parsed and silently ignored — a classic pitfall.
- **Views.** Named queries. They hold no data; they make complex joins reusable and give the application a stable read model.
- **Stored procedures and functions.** Programs stored in the database, written in SQL/PSM (the procedural SQL standard). A *function* returns one value and can be used inside a query; a *procedure* is called with `CALL` and can return result sets and run transactions.
- **Triggers.** Programs that run automatically `BEFORE` or `AFTER` an `INSERT`, `UPDATE` or `DELETE` on a table, once `FOR EACH ROW`, with access to the `OLD` and `NEW` row values.
- **SIGNAL.** Raises a user-defined error from a stored program: `SIGNAL SQLSTATE '45000' SET MESSAGE_TEXT = '…'`. The statement that fired it fails and (inside a transaction handler) can be rolled back. MySQL reports it to clients as error number 1644.
- **Transactions and isolation.** InnoDB, MySQL's storage engine, is ACID. Its default isolation level is **REPEATABLE READ**. `SELECT … FOR UPDATE` takes exclusive row locks so that concurrent transactions serialise on the same rows (Chapter 7).
- **Session variables.** `SET @app_user_id = 7` defines a variable that lives as long as the connection. Triggers can read it — the project uses it to record *who* changed an allocation.

## Machine-learning concepts for time series

### Forecasting as supervised regression

To forecast tomorrow's boardings $y_{r,d}$ on route $r$ and day $d$, the project builds a **feature vector** $x_{r,d}$ of things known at the end of day $d-1$ — yesterday's demand, the demand one week ago, the average of the same weekday over four weeks, the day of the week, route attributes — and fits a regression model $\hat y = f(x)$ on past days. This is called the **direct** approach to forecasting: time-series structure is turned into tabular features, and any regression algorithm can be used.

### Leakage

**Leakage** happens when a feature contains information that would not be available at prediction time. With time series the usual culprit is accidentally using day $d$'s own observations, or future ones, when building features for day $d$ — for example a rolling mean that includes the current day. Models trained with leakage look excellent in evaluation and fail in production. The project prevents it with a strict rule — every lag is computed with `shift(k)` for $k \ge 1$ on a complete daily grid — and with a test that tampers with all data from day $d$ onwards and checks that day $d$'s features do not change (Chapter 11).

### Chronological splits

Random train/test splits are invalid for time series: the model would be trained on days *after* some test days. The project splits by time: **train** July–September, **validation** October, **test** November (June is consumed as lag history). Hyperparameters and model choice use only validation; the test month is evaluated once, at the end.

@fig ml_split.png | Chronological data splits. June provides the 28-day lag history needed before the first feature row is complete. | 0.95

### Random Forests and gradient boosting

A **regression tree** splits the feature space with questions such as "is `same_weekday_mean_4w` ≤ 12,400?" and predicts the mean target in each leaf. One deep tree overfits. A **Random Forest** averages many trees, each grown on a bootstrap sample of the rows and considering only a random subset of features at each split (`max_features`). Averaging decorrelated trees reduces variance. **Gradient boosting** instead builds shallow trees *sequentially*, each fitting the residual errors of the ensemble so far, scaled by a learning rate. scikit-learn's `HistGradientBoostingRegressor` first bins each feature into at most 255 buckets, which makes it fast.

@fig forest.png | A Random Forest averages many trees grown on bootstrap samples with random feature subsets. | 0.9

### Metrics

For targets $y_i$ and predictions $\hat y_i$, $i = 1..n$:

$$ \text{MAE} = \frac{1}{n} \sum_i |y_i - \hat y_i|, \qquad \text{RMSE} = \sqrt{\frac{1}{n} \sum_i (y_i - \hat y_i)^2}, $$

$$ \text{WAPE} = \frac{\sum_i |y_i - \hat y_i|}{\sum_i |y_i|}, \qquad R^2 = 1 - \frac{\sum_i (y_i - \hat y_i)^2}{\sum_i (y_i - \bar y)^2}. $$

MAE is in passengers and easy to explain; RMSE penalises large errors more; WAPE is a scale-free percentage that does not explode on small values the way the mean absolute percentage error does; $R^2$ is the share of variance explained.

## Optimisation concepts

### Linear and integer linear programs

A **linear program** (LP) minimises a linear objective subject to linear constraints over continuous variables. An **integer linear program** (ILP) additionally requires some variables to be integers — here, the number of buses on a route. ILPs are solved by **branch and bound**: solve the LP relaxation (ignore integrality), and if a variable is fractional, branch into two subproblems ($y \le 2$ and $y \ge 3$), pruning subproblems whose relaxation is worse than the best integer solution found. The project uses **PuLP**, a Python modelling library, with the open-source **CBC** solver (COIN-OR Branch and Cut).

### Linearising a maximum

The quantity the optimizer minimises, standees $= \max(0,\ L - \text{capacity})$, is not linear. The standard trick is to introduce a variable $S \ge 0$ with the constraint $S \ge L - \text{capacity}$ and *minimise* $S$. At the optimum $S$ is pushed down onto $\max(0, L - \text{capacity})$, because nothing else forces it up. This works because we are minimising a convex function; it would not work if we wanted to maximise standees.

### Lexicographic (two-stage) optimisation

The allocation has several goals with a strict priority: first meet minimum service, then minimise standees, then minimise changes, then minimise buses used. Two classic ways to combine them are (i) a weighted sum with weights so different that a lower-priority goal can never outweigh a higher one (a "big-M" weight), and (ii) solving in stages, fixing the optimum of each stage as a constraint for the next. The project uses both: big-M inside Stage 1, then a second stage (decision N2). Chapter 12 explains why.

@fig two_stage.png | Two-stage (lexicographic) optimisation: Stage 2 keeps Stage 1's optimum and then minimises changes and buses. | 0.95

## Web-application concepts

- **REST API.** Resources identified by URLs (`/api/admin/recommendations/42`) manipulated with HTTP methods (`GET` reads, `POST` creates or performs an action, `PUT` replaces, `PATCH` modifies, `DELETE` removes), exchanging JSON. Status codes carry meaning: 200/201 success, 401 not logged in, 403 not allowed, 404 not found, 409 conflict with the current state, 422 invalid input, 429 too many requests.
- **Single-page application (SPA).** The browser loads one HTML page and a JavaScript bundle (here React); navigation happens in the browser, and data comes from the API.
- **Cookies.** Small key–value pairs the server asks the browser to store and send back with later requests to the same site. An **HttpOnly** cookie cannot be read by JavaScript, which protects it from theft by injected scripts. **SameSite=Lax** stops the browser from sending the cookie on most cross-site requests.
- **JWT.** A JSON Web Token is a signed, base64-encoded JSON object (`{"sub": "7", "role": "ADMIN", "exp": …}`). The server can verify it without a session table because only the server knows the signing key.
- **CSRF.** Cross-site request forgery: a malicious page makes the victim's browser send a request to our site, and the browser attaches our cookie automatically. The **double-submit** defence: the server also sets a *readable* CSRF cookie, and requires every state-changing request to copy its value into a header. A foreign page cannot read our cookies, so it cannot produce the header.
- **bcrypt.** A deliberately slow, salted password-hashing function. Storing only bcrypt hashes means a database leak does not reveal passwords.

> [!Q] Check your understanding
> 1. Route 600-F has a cycle time of 177.8 minutes and is an Ordinary service. What is its minimum number of buses?
> 2. Why does minimising $S$ subject to $S \ge L - c$, $S \ge 0$ give $S = \max(0, L - c)$? What would go wrong if the objective *maximised* $S$?
> 3. A rolling 7-day mean is computed as `y.rolling(7).mean()` and used as a feature for the same row. Is there leakage? How do you fix it?
> 4. Why can a malicious website not simply read our CSRF cookie and put it in the header?
