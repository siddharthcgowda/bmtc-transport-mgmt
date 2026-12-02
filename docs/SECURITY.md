# Security Considerations

Scope: a locally run academic project (Docker databases, Flask development server, Vite dev or
preview server). This document lists the protections that are implemented and tested, what a real
deployment would still need, and how to report a problem.

## Implemented

| Area | Measure | Where / tested by |
|---|---|---|
| Secrets | Passwords and keys only in `.env` (git-ignored); `.env.example` has placeholders; the app **refuses placeholder or short (< 32 chars) secrets** outside `development` / `testing` | `backend/app/config.py`; D29 |
| Admin accounts | No default accounts; created only with `python -m backend.manage` (password ≥ 10 characters, read interactively or from `BMTC_ADMIN_PASSWORD`); can be deactivated | `backend/manage.py` |
| Passwords | bcrypt (12 rounds); a CHECK constraint requires a bcrypt hash in `app_user.password_hash`; same response and comparable timing for unknown users and wrong passwords | `backend/app/auth.py`, API tests |
| Brute force | 5 failed logins per username and client address in 5 minutes → 429 | API tests, E2E |
| Session | JWT in an **HttpOnly, SameSite=Lax** cookie (8 h, path `/api/`); never readable by JavaScript or stored in local storage; `JWT_COOKIE_SECURE=true` for HTTPS | D29, D34 |
| CSRF | Double-submit token: every POST/PUT/PATCH/DELETE on an authenticated endpoint must echo the `csrf_access_token` cookie in `X-CSRF-TOKEN` | API tests; E2E (request without the header → 401) |
| Authorization | `/api/admin/*` checks a valid session, the ADMIN role and an **active** account on every request; passengers' endpoints are read-only except complaint submission | `admin_required` |
| Input validation | pydantic models with **unknown fields rejected**, length and range limits; 64 KB request limit; route, bus and stop references checked against MySQL before a MongoDB document is stored | `backend/app/schemas.py` |
| SQL injection | All SQL parameterised; the only dynamic column names come from the schema, not the client | code review, API tests |
| Database rules | Triggers, constraints and stored procedures enforce availability, compatibility, approval-only-when-PENDING, append-only audit trail, one approved recommendation per day — even if the API were bypassed | `db/tests` (141 tests), SQL demo |
| Transactions | Approval, swaps and manual changes run in one MySQL transaction (commit or full rollback) | `db/tests`, E2E |
| Audit | `allocation_history` records every allocation change with the acting admin (database trigger); admin actions and logins (including failures) are logged to MongoDB `event_logs` | E2E |
| Personal data | Complaint contact details are visible only to admins; the public tracking view returns status and history only | API and E2E tests |
| Transport / browser | CORS limited to `CORS_ORIGINS` with credentials; headers `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Cache-Control: no-store` | `backend/app/__init__.py` |
| Network | Docker publishes MySQL and MongoDB on `127.0.0.1` only | `docker-compose.yml` |
| Dependencies | Exact frontend and E2E versions in lock files; `npm audit`: 0 vulnerabilities at release. Python requirements give minimum versions (backend also upper bounds; PuLP pinned, D25); the tested versions are listed in `TESTING.md` | `frontend/`, `e2e/`, `*/requirements.txt` |
| Test isolation | Tests use separate databases (`bmtc_test`, `bmtc_api_test`, `bmtc_e2e`) and throw-away accounts; the E2E admin password exists only in the runner process | `e2e/stack.py` |

## Not covered (needed for a real deployment)

1. **HTTPS and a production server.** `flask run` and `vite` are development servers. Deploy with a
   WSGI server (e.g. gunicorn) behind a reverse proxy with TLS, serve `frontend/dist` from the same
   origin, and set `JWT_COOKIE_SECURE=true` and `FLASK_ENV=production`.
2. **Least-privilege database accounts.** The MySQL application user receives all privileges on
   the application database (Docker image default), and the API connects to MongoDB with the root
   account. Create dedicated users with only the needed privileges (SELECT/INSERT/UPDATE/DELETE and
   EXECUTE on MySQL; readWrite on one MongoDB database).
3. **Shared rate limiting.** The login limiter is in memory per process; use a shared store (e.g.
   Redis) with several workers.
4. **Session revocation.** Logging out clears the cookies but a stolen token stays valid until it
   expires (8 h); a token deny-list would be needed. There is no password reset by e-mail and no
   multi-factor authentication.
5. **Abuse protection for the public complaint form** (CAPTCHA or per-address limits).
6. **Content Security Policy** and HSTS headers on the web server.
7. **Backups and retention** of MySQL/MongoDB and a privacy policy for complaint contact data.
8. **Security testing.** No penetration test, dependency scanning in CI or load test was performed.

## Reporting

This is a course project without a production deployment. Report security issues privately to the
project team through the GitHub repository owner rather than in a public issue.
