@part Part VI | Engineering practice | Testing; Running the system; Design decisions; Limitations and future work

# Testing {#testing}

The project has 309 automated tests in six layers, plus a SQL demonstration script that the integration suite runs. This chapter explains what each layer is for, how it is isolated from real data, and what good tests in this codebase look like — so you can read them as documentation and write new ones with confidence.

## The test pyramid

@fig test_pyramid.png | The test layers. Lower layers are faster, more numerous and more isolated; upper layers are slower but exercise the real system end to end. | 0.85

| Layer | Location | Tool | Count | Needs |
|---|---|---|---|---|
| Pure unit: generator | `datagen/tests` | pytest | 14 | nothing |
| Pure unit: ML | `ml/tests` | pytest | 13 | nothing |
| Pure unit: optimizer | `optim/tests` | pytest | 21 | nothing (CBC ships with PuLP) |
| Database | `db/tests` | pytest | 141 | Docker (MySQL, MongoDB) |
| API | `backend/tests` | pytest + Flask test client | 43 | Docker |
| Frontend | `frontend/src/**/*.test.ts(x)` | Vitest + Testing Library + jsdom | 43 | Node |
| System integration | `e2e/integration` | pytest over HTTP | 19 | Docker, full dataset |
| Browser end-to-end | `e2e/tests` | Playwright (Chromium) | 15 | Docker, full dataset, Node |

`python -m pytest` at the repository root runs the first five rows — **232 tests** — configured by `pytest.ini`:

```ini
[pytest]
testpaths = db/tests datagen/tests ml/tests optim/tests backend/tests
pythonpath = . datagen ml optim
addopts = -p no:cacheprovider
```

The two end-to-end layers run through `python e2e/run.py`, because they need running servers and a database they are allowed to modify (D42).

> [!KEY] The principle behind the pyramid
> Put each check at the **lowest layer that can catch the bug**. "The ILP leaves a bus in reserve when the reserve floor demands it" is an optimizer unit test (milliseconds). "A breakdown after generation makes approval fail and roll back" is a database test (it needs triggers). "The approve button is disabled until the box is ticked" is a component test. "All of it works together on the full dataset in a real browser" is an end-to-end test — but only a handful of those, because they are slow and their failures are harder to diagnose.

## Isolation: tests never touch your data

Every layer that needs a database uses its **own** database, created and destroyed by the tests:

| Suite | Database | Contents |
|---|---|---|
| Database tests | `bmtc_test` | schema from `db/mysql/init/*.sql`, re-seeded with a tiny hand-checkable baseline before **each** test |
| API tests | `bmtc_api_test` | schema + a small seeded dataset, created once per session |
| End-to-end | `bmtc_e2e` | a full clone of `bmtc_ttmc`, dropped afterwards |

The database fixture applies the real init scripts by piping them into `mysql` inside the container — the same path Docker uses on first start, so the tests exercise exactly the shipped DDL, including `DELIMITER` handling:

```python
@pytest.fixture(scope="session")
def mysql_schema():
    _mysql_root(f"DROP DATABASE IF EXISTS {TEST_DB}; CREATE DATABASE {TEST_DB}; "
                f"GRANT ALL PRIVILEGES ON {TEST_DB}.* TO '{user}'@'%';")
    ... # apply every db/mysql/init/*.sql in order

@pytest.fixture()
def cn(mysql_schema):
    """Connection to a freshly reset database containing the baseline dataset."""
```

The per-test baseline uses **fixed IDs** (bus 1, 2, 3…; route 1, 2, 3; dates `D1`, `D2`), so a test can say "allocate bus 2 to route 1 on D1" and assert exact results.

For the end-to-end stack (D41), `e2e/stack.py` clones `bmtc_ttmc` into `bmtc_e2e` with `mysqldump | mysql` and `mongodump | mongorestore` (about 20 seconds; the 7.6-million-row ticket table is cloned empty because nothing under test reads it), creates a throw-away admin with a random password that exists only in the runner's memory, starts Flask on port 5001 and the **production** frontend build with `vite preview` on port 4174, runs both suites, and drops everything.

## Reading the database tests

The database tests are the most important suite in the project: they prove that the rules of Chapter 6 hold. A representative test:

```python
def test_approval_rolls_back_when_a_bus_became_unavailable(cn, cur):
    allocate(cur, D1, 1, 1)
    before = allocation(cur)
    rec = new_recommendation(cur, D1, [(2, 1), (3, 2)])
    # bus 3 breaks down after the recommendation was generated
    cur.execute("INSERT INTO maintenance_record (bus_id, maint_type, start_date, end_date) "
                "VALUES (3, 'BREAKDOWN', %s, %s)", (D1, D1))
    with pytest.raises(mysql.connector.Error) as e:
        call(cn, "sp_approve_recommendation", (rec, 1))
    assert "unavailable" in e.value.msg
    assert allocation(cur) == before                   # old allocation intact (delete rolled back)
    assert status(cur, rec) == ("PENDING", None)       # status unchanged
```

It follows the **Arrange–Act–Assert** pattern and checks *three* things after the failure: the right error, the old allocation untouched (proving the DELETE inside the procedure was rolled back), and the recommendation still PENDING. Asserting only the exception would miss a partial-rollback bug.

The 141 tests are grouped by concern:

| File | Count | Examples |
|---|---|---|
| `test_constraints.py` | 23 | CHECKs, UNIQUE generated columns, FK actions |
| `test_fares.py` | 15 | every slab boundary; reversed journeys refused |
| `test_triggers.py` | 15 | availability, compatibility, PENDING-only line edits, append-only audit |
| `test_procedures_views.py` | 13 | `sp_quote_fare`, `sp_routes_between_stops`, minimum-service view |
| `test_mongo.py` | 11 | `$jsonSchema` validators, unique indexes |
| `test_transactions.py` | 10 | approval atomicity, supersede, rollback, swaps |
| `test_schema.py` | 9 | expected tables, views, routines, triggers exist |
| `test_synthetic_defaults.py` | 5 | SQL defaults match generator configuration |

(Counts are of *test cases*; parametrised tests expand into several cases.)

> [!NOTE] What the concurrency test does and does not prove
> `test_second_session_cannot_approve_superseded_recommendation` opens two real connections and approves competing recommendations one after the other; the second fails and exactly one APPROVED row remains. Its docstring says plainly that true interleaving is not simulated. Truly concurrent tests are possible (threads plus a barrier) but flaky; the project relies instead on the UNIQUE `approved_marker` index, which makes the invariant hold regardless of timing.

## Unit tests for the analytical code

The generator, ML and optimizer tests need no database. They build small inputs in memory and check properties that would be invisible in aggregate output.

**Leakage tests (ML).** The most valuable ML test tampers with the future and checks that nothing changes:

```python
def test_features_for_day_d_ignore_day_d_and_later():
    h = toy_history()
    d = START + timedelta(days=50)
    base = build_features(h, toy_routes())
    tampered = h.copy()
    later = tampered.cal_date >= pd.Timestamp(d)
    tampered.loc[later, [TARGET, "standee_trips", "overcrowded_trips", "trips_operated"]] *= 7
    f2 = build_features(tampered, toy_routes())
    for r in (1, 2, 3):
        assert row(base, r, d)[FEATURES].equals(row(f2, r, d)[FEATURES])
```

If any feature for day $d$ depended on day $d$ or later, multiplying those values by 7 would change it. This is a **metamorphic test**: instead of knowing the right answer, it checks a relation that must hold between two runs. Others in the file: lags of a missing day never become longer lags, the first complete day needs 29 days of history, the splits are chronological and disjoint, the baselines use only past values, training is reproducible, and the forecast refuses to predict more than one day ahead.

**Hand-solvable optimizer cases.** Each optimizer test builds a problem small enough to solve on paper — two routes, three buses — and checks one property: minimum service comes before standees; a shortfall is reported, not invented; buses go where they remove most standees; compatibility is respected; each bus serves at most one route; the reserve floor holds; Stage 2 keeps an equally good current allocation; the ILP matches the greedy algorithm when buses are identical (for several random seeds); the solution is deterministic. And one **static test** reads the package's source:

```python
def test_optimizer_code_never_writes_daily_allocation():
    src = "\n".join(p.read_text() for p in (pathlib.Path(__file__).parents[1] / "bmtc_optim").glob("*.py"))
    assert not re.search(r"(INSERT\s+INTO|UPDATE|DELETE\s+FROM|REPLACE\s+INTO)\s+`?daily_allocation", src, re.I)
```

It is crude — a regular expression over source code — but it guards a design rule (D26, D30) against a future edit, at zero runtime cost.

**Generator tests** check that SQL defaults come from the single SQL source, the shape and mirroring of the arrival-intensity curves, the stop model's probabilities, reproducible daily demand (lower at weekends on the IT corridor), that the fleet plan meets minimum service with spares for breakdowns, that bus schedules stay within service hours with even headways in both directions, conservation of passengers within crush capacity, and that a whole generation run is byte-for-byte deterministic.

## API tests

`backend/tests` uses Flask's **test client**, which calls the application in-process without a network. A session fixture builds `bmtc_api_test`, and fixtures provide an anonymous `client` and a logged-in `admin` client (which handles the CSRF header). Coverage includes: the happy path of every endpoint group; 401 without a session; 401 for a mutating request without the CSRF header; a tampered token rejected; identical responses for wrong password and unknown user; disabled accounts; the rate limiter; validation errors; complaint references checked against MySQL and allowed status transitions; generation never touching `daily_allocation`; approval applying lines in one transaction and rolling back on failure; event logging in MongoDB; and the D43/D44 behaviours for operated days and new planning days.

## Frontend tests

Vitest runs components in **jsdom**, a simulated browser DOM, with `fetch` replaced by a mock that records every call. Tests use Testing Library, which finds elements the way a user would — by role and accessible name — so a test that passes is also evidence that the page is accessible.

```tsx
it("approval needs an explicit confirmation and shows a 409 rule message", async () => {
  const { calls } = mockFetch({
    "GET /admin/recommendations/1": REC,
    "GET /public/routes": ROUTES,
    "GET /admin/fleet": { date: "2026-12-01", buses: [] },
    "POST /admin/recommendations/1/approve": apiError(409, "Bus 2 is unavailable on 2026-12-01"),
  });
  renderAt(<RecommendationDetailPage />, { path: "/admin/recommendations/:id", route: "/admin/recommendations/1" });
  await userEvent.click(await screen.findByRole("button", { name: /Approve/ }));
  const dialog = await screen.findByRole("dialog");
  const confirm = within(dialog).getByRole("button", { name: "Approve and replace allocation" });
  expect(confirm).toBeDisabled();
  expect(calls.some((c) => c.url.endsWith("/approve"))).toBe(false);
  await userEvent.click(within(dialog).getByRole("checkbox"));
  await userEvent.click(confirm);
  expect(await within(dialog).findByText("Bus 2 is unavailable on 2026-12-01")).toBeInTheDocument();
  expect(calls.filter((c) => c.url.endsWith("/approve"))).toHaveLength(1);
});
```

Read it as a specification of D36: the dialog opens; confirm is disabled; **no request has been sent**; tick the box; confirm; exactly one POST; the database message appears inside the dialog. Its sibling test "generating calls only the recommendation endpoint" asserts that the Generate button produces exactly one write, to `/api/admin/recommendations`, and nothing touching `/allocations`.

## System integration and browser tests

The integration suite drives the running API over HTTP **on the full dataset** and checks effects directly in MySQL and MongoDB. Its central test walks the whole decision workflow:

| Step | Check |
|---|---|
| Forecast 1 Dec with the deployed model | 20 predictions stored; 2 Dec refused (one-day-ahead); allocation unchanged |
| Generate | PENDING recommendation; minimum service met; explanation in MongoDB; allocation and audit trail unchanged (checksum) |
| Edit, reject | admin edit flagged; incompatible route refused by trigger; REJECTED with note; further edits refused |
| Approve | the day's allocation equals the lines exactly; source RECOMMENDATION; audit rows by the approving admin; competitor SUPERSEDED; no other day changed; approving twice refused |
| Breakdown after generation | approval refused and rolled back; succeeds after taking the bus out |
| Operated day | comparable; approval refused with the clear message |

The Playwright suite repeats the important flows through Chromium against the production build: passenger browsing, journey planning, fares (including the reversed-journey rule message), complaints end to end (submitted by a passenger, handled by an admin, seen again by the passenger), and the admin workflows above. One test visits every admin page and fails on any console error.

## The SQL demonstration (D46)

`db/demo/sql_demo.sql`, run by `python db/demo/run_demo.py`, is both a teaching script and a test. It walks through joins, a view, the self-join procedure, stored functions, aggregation, window functions, generated columns, the minimum-service view, subqueries and forecasts vs actuals, then opens a transaction in which a breakdown fires `trg_maintenance_ai`, `v_allocation_conflicts` reports the stale allocation, and four statements marked `@expect-error` are refused by the database (trigger, foreign key, append-only audit trigger, CHECK). The runner prints each result and rolls the whole session back; the integration suite runs it and checks that nothing changed. It is the best single file to read when preparing a DBMS viva.

## Bugs the tests found

The end-to-end layers earned their cost during integration (Milestone 7). Among the problems they found and that were then fixed with new lower-layer tests:

1. Approving for an already-operated day returned the vague FK message; now a specific 409 (D43).
2. Recording maintenance for 2 December failed because the calendar ended in November (D44).
3. On such a new day the fleet list was empty, so the Allocate dialog had no options (D44).
4. Per-row route selects had no accessible name (the browser test could not find them by label) (D45).
5. Dialogs kept stale selections when reopened (D45).
6. After a breakdown, the recommendation page gave no hint why approval would fail (D45).

> [!TIP] When a high-level test finds a bug, add a low-level test too
> Each fix above came with an API or component test that reproduces the bug in milliseconds. The end-to-end test found it; the unit test keeps it fixed.

## Results at release

| Suite | Command | Result |
|---|---|---|
| Database, generator, ML, optimizer, API | `python -m pytest` | 232 passed |
| Frontend | `cd frontend && npm test` | 43 passed |
| Type check and build | `cd frontend && npm run build` | passes (strict) |
| Integration | `python e2e/run.py --only api` | 19 passed |
| Browser | `python e2e/run.py --only browser` | 15 passed |
| SQL demo | `python db/demo/run_demo.py` | 24 statements, 0 problems, rolled back |
| Data / reference validation | `python -m bmtc_datagen validate`, `validate_reference.py` | 39 / 50 checks pass |
| Dependency audit | `npm audit` | 0 vulnerabilities |

> [!Q] Check your understanding
> 1. Why does the database test for a failed approval assert the allocation *and* the recommendation status, not only the exception?
> 2. Explain what makes `test_features_for_day_d_ignore_day_d_and_later` a metamorphic test, and what bug it would catch.
> 3. Why do frontend tests find elements by role and accessible name rather than by CSS class?
> 4. Why is the ticket table cloned empty into `bmtc_e2e`?
> 5. Where in the pyramid would you put a test for "a fare slab boundary of 3 → 4 stops changes the fare from ₹10 to ₹15"? Why there?
