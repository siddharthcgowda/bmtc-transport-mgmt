# backend/

Flask REST API (Milestone 5) connecting the React frontend (Milestone 6) to MySQL, MongoDB, the
ML forecasts (`ml/`) and the optimizer (`optim/`). Endpoint reference: [`docs/API.md`](../docs/API.md).

| Path | Contents |
|---|---|
| `app/__init__.py` | application factory, CORS, JSON encoding, security headers, `/api/health` |
| `app/config.py` | settings from `.env`; refuses placeholder secrets outside development/testing |
| `app/db.py` | MySQL connection pool, query / procedure / transaction helpers, MongoDB, audit events |
| `app/errors.py` | uniform JSON errors; database rule violations become 409 / 422 with the trigger's message |
| `app/auth.py` | login / logout / me, JWT HttpOnly cookie + CSRF, bcrypt, login rate limit, `admin_required` |
| `app/schemas.py` | pydantic request models (unknown fields rejected) |
| `app/routes/public.py` | passenger endpoints: routes, stops, timetable, search, fares, crowding |
| `app/routes/complaints.py` | complaint submission and tracking (public) and the admin workflow |
| `app/routes/admin.py` | dashboard, fleet, allocations, maintenance, demand, policy, fare slabs |
| `app/routes/ml.py` | models, latest run, forecasts |
| `app/routes/recommendations.py` | generate, list, view, edit, approve, reject |
| `app/services/recommendations.py` | optimizer integration with the `daily_allocation` checksum guard |
| `manage.py` | `create-admin`, `set-password`, `deactivate` (no default accounts exist) |
| `tests/` | 41 API tests against a separate `bmtc_api_test` database |

## Run (from the repository root)

```bash
docker compose up -d
pip install -r backend/requirements.txt
python -m backend.manage create-admin --username alice --full-name "Alice Admin"
flask --app backend.app run --port 5000
python -m pytest backend/tests          # API tests (create and drop their own databases)
```

`flask run` is the development server. A deployment would use a WSGI server (for example
`gunicorn "backend.app:create_app()"`) behind HTTPS with `JWT_COOKIE_SECURE=true`.
