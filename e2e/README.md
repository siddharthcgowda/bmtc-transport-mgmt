# e2e/

System integration and end-to-end tests (**Milestone 7**). See [`docs/TESTING.md`](../docs/TESTING.md)
for what they cover and the issues they found.

```bash
docker compose up -d                 # and the full dataset, models and recommendation built (README)
(cd frontend && npm ci)
(cd e2e && npm ci)
python e2e/run.py                    # clone DBs → build → start API :5001 + frontend :4174 → both suites → clean up
```

| Path | Contents |
|---|---|
| `run.py` | orchestrates the run (`--only api|browser`, `--skip-build`, `--keep`, `--screenshots`) |
| `stack.py` | clones `bmtc_ttmc` into `bmtc_e2e` (MySQL + MongoDB), creates the throw-away `e2e_admin`, drops it (`python e2e/stack.py up|down`) |
| `integration/` | pytest suite: HTTP against the running API, assertions in MySQL and MongoDB, SQL demo |
| `tests/` | Playwright suite (Chromium) against the production frontend build |
| `playwright.config.ts` | serial run, one worker (the tests share and change one database) |
| `screenshots/`, `playwright.screenshots.config.ts` | capture of the 25 documentation screenshots into `docs/screenshots` (`python e2e/run.py --screenshots`) |

The application databases are never changed. Logs go to `e2e/logs/`, the Playwright report to
`e2e/playwright-report/` (git-ignored).
