# Roadmap and Development Workflow

## Milestones

| # | Milestone | Key deliverables | Depends on | Testing |
|---|---|---|---|---|
| 0 | Foundation | Repository layout, README, `.gitignore`, `.env.example`, `docker-compose.yml`, architecture, decisions, limitations | — | Compose config valid; no secrets committed |
| 1 | Database | ER diagram; DDL; constraints; views; triggers; stored procedures (incl. `sp_min_service`, `sp_refresh_route_profiles`); Mongo validators; normalisation notes | 0 | SQL test script exercises every trigger and the approval rollback |
| 1b | Reference research | `reference/*.csv` + source register (URL, access date, provenance); **team review before M2** | — | Provenance on every row; foreign keys resolve |
| 2 | Synthetic data | Generator with carry-over queues; `config.yaml`; loader; validation report; assumptions document | 1, 1b | Σ boardings = demand; onboard ≤ crush (except logged end-of-day); configured ratios reproduced; determinism hash |
| 3 | Machine learning | Feature pipeline; two baselines; Random Forest; gradient boosting; evaluation report; versioned model; `predict(date)` | 2 | Leakage tests; reproducible metrics |
| 4 | Optimization | Two-stage ILP; current-allocation evaluation; explanations; what-if runs | 3 | Hand-solvable cases; short fleet; infeasible minimum service; compatibility; reserve floor |
| 5 | Backend | Flask API; JWT auth; services over views/procedures; Mongo integration | 1–4 | pytest API tests against a test database |
| 6 | Frontend | Passenger and admin interfaces; recommendation compare/edit/approve workflow | 5 | Component smoke tests; manual test script |
| 7 | Integration | End-to-end tests (Playwright); SQL demonstration script; fixes | 6 | Full predict → recommend → approve flow |
| 8 | Release | Final documentation; screenshots; demo guide; GitHub Release (optional data dump) | 7 | Fresh-clone setup works |

## Milestone workflow

1. Implement the approved scope.
2. Run tests and validation.
3. Inspect changes; check for secrets, generated files and unnecessary dependencies.
4. Summarise the milestone, list files and present the proposed commit message.
5. **Obtain team approval.**
6. Commit and push; verify the push on GitHub.
7. Report: milestone, commit hash, branch, files, tests, push status, remaining milestones.

## Branching

- `main` is always stable and reflects approved milestones only.
- Milestones 2–6 are developed on `feature/<module>` branches (e.g. `feature/datagen`) and
  merged into `main` after approval.
- No force-pushes, history rewrites or branch deletions without explicit team approval.

## Commit messages

```
<area>: <imperative summary, ≤ 72 chars>

<what changed and why, wrapped at 72 chars>
```

Areas: `chore`, `docs`, `db`, `datagen`, `ml`, `optim`, `backend`, `frontend`, `test`.
