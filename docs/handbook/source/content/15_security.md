# Security {#security}

Security is not a feature added at the end; in this project it is a property that emerges from decisions made at every layer — schema, procedures, API, browser. This chapter collects those decisions into one picture. It starts with a **threat model** (who might attack what), then walks through each defence, and ends with an honest list of what a real deployment would still need.

## A threat model

A threat model answers four questions: what are we protecting, from whom, how could they attack, and what stops them?

| Asset | Why it matters |
|---|---|
| The official daily allocation | Decides which bus runs where; wrong data strands passengers |
| Administrator accounts | Whoever holds one can change the allocation |
| Complaint contact details | Personal data of passengers |
| Integrity of history (trips, audit trail) | Basis for ML training and accountability |
| Availability of the public site | Passengers rely on timetables and fares |

| Adversary | Capability | Main defences |
|---|---|---|
| Anonymous Internet user | Can send any HTTP request to public and admin endpoints | Authentication on every admin endpoint; input validation; parameterised SQL |
| Password guesser | Tries many passwords for a known username | bcrypt cost 12; rate limit 5 / 5 min; no user enumeration |
| Malicious website visited by an admin | Can make the admin's browser send requests (with cookies) | SameSite=Lax cookies; double-submit CSRF token; CORS allow-list |
| Script injected into the page (XSS) | Runs JavaScript in the admin's browser | React escapes output; JWT in HttpOnly cookie (unreadable by scripts) |
| Curious passenger with a tracking code | Can query one complaint | Public projection hides description and contact details; unguessable codes |
| Buggy or careless code path (including future code) | May try to write invalid data | Database constraints and triggers enforce rules regardless of caller |

The last row is unusual in a security discussion, and important. Many failures are not attacks but mistakes. The project's strongest security property is that **the database refuses invalid states no matter who asks** (Chapter 6).

## Defence in depth: the layers

@fig architecture.png | The layers a request crosses. Each one enforces something the others do not, so a failure in one layer is not a failure of the system. | 0.9

| Layer | Enforces |
|---|---|
| Browser (React) | Confirmation dialogs, client-side guard, displays server messages — *convenience only* |
| Transport | Cookies scoped to `/api/`, SameSite=Lax, HttpOnly; CORS allow-list; security headers |
| API (Flask) | Authentication, CSRF, authorisation (role + active), validation (pydantic), parameterised SQL, error mapping that hides internals |
| Database (MySQL) | Keys, foreign keys, CHECKs, triggers (availability, compatibility, PENDING-only edits, append-only audit), procedures with transactions, UNIQUE generated columns |
| Infrastructure | Databases published on 127.0.0.1 only; secrets in `.env`, never committed |

## Passwords

Passwords are never stored. `app_user.password_hash` holds a **bcrypt** hash, and a CHECK constraint makes the column refuse anything that does not look like one:

```sql
password_hash VARCHAR(255) NOT NULL COMMENT 'bcrypt hash only; never plaintext',
CONSTRAINT ck_app_user_hash CHECK (password_hash LIKE '$2%')
```

A bcrypt hash such as `$2b$12$Q9…` encodes the algorithm (`2b`), the **cost** (`12`, meaning $2^{12}$ iterations) and a random 128-bit **salt**, followed by the hash. The salt means two administrators with the same password have different hashes, and precomputed "rainbow tables" are useless. The cost makes every guess slow: an attacker who steals the table must spend the same fraction of a second per guess per account.

Accounts are created only from the command line, never through the API and never with a default password:

```bash
python -m backend.manage create-admin --username asha --full-name "Asha Rao"
```

`manage.py` reads the password with `getpass` (not echoed, not in shell history) or from `BMTC_ADMIN_PASSWORD` for automation, requires at least 10 characters, and asks twice interactively. It also offers `set-password` and `deactivate`.

## Login hardening

Three measures in `auth.login` (Chapter 13) work together:

1. **Rate limiting** — five failures per `username|address` within five minutes produce 429. This caps online guessing at about 1,440 attempts per day per pair, against which a 10-character password is safe.
2. **No user enumeration** — unknown usernames, wrong passwords and disabled accounts produce the same message, and the dummy-hash comparison keeps the timing comparable.
3. **Logging** — failures are written to `event_logs` with the attempted username (truncated to 40 characters), so an administrator can see an attack in progress.

## Sessions: why a cookie, and why HttpOnly

There are two common places to keep a session token in a browser application:

| Option | XSS can steal it? | CSRF possible? |
|---|---|---|
| `localStorage` + `Authorization` header | **Yes** — any script can read localStorage | No — the browser never sends it automatically |
| Cookie, HttpOnly | **No** — scripts cannot read HttpOnly cookies | **Yes** — the browser sends cookies automatically |

The project chooses the HttpOnly cookie (D29, D34) and closes the CSRF hole explicitly. Stolen-token attacks through XSS are the more dangerous failure, because a stolen token can be used from anywhere for hours; CSRF can be prevented completely with the measures below.

Cookie attributes:

- **HttpOnly** — invisible to JavaScript.
- **SameSite=Lax** — the browser does not attach the cookie to cross-site subrequests or cross-site POSTs, only to top-level GET navigations.
- **Path=/api/** — not sent with requests for static files.
- **Secure** — configurable (`JWT_COOKIE_SECURE`); must be true under HTTPS so the cookie never travels in clear text.
- **Expiry 8 hours** — a bounded window if a token is ever stolen.

## CSRF: the double-submit pattern

**Cross-Site Request Forgery**: an administrator, logged in, visits `evil.example`. That page contains a form that auto-submits `POST http://bmtc.local/api/admin/recommendations/42/approve`. The browser attaches the session cookie, and without protection the server would approve.

Two independent defences stop this:

1. **SameSite=Lax** — a modern browser will not attach the cookie to a cross-site POST at all.
2. **Double submit** — at login the server also sets a *readable* cookie `csrf_access_token` whose value is embedded in the JWT. Every mutating request must copy it into the `X-CSRF-TOKEN` header. Code on `evil.example` cannot read cookies of another site (same-origin policy), so it cannot produce the header; and custom headers on cross-origin requests trigger a CORS pre-flight that the API's allow-list refuses.

The end-to-end suite contains a test that sends a mutating request with a valid cookie but without the header, and expects 401.

> [!KEY] Same-origin policy, CORS and CSRF
> The **same-origin policy** stops a page from *reading* responses and cookies of another origin; it does not stop it from *sending* requests. **CSRF** exploits the sending. **CORS** is a controlled relaxation of the same-origin policy: the API lists the origins whose JavaScript may read its responses (and send custom headers) with credentials. A strict CORS list is therefore part of the CSRF defence, not a replacement for it.

## Authorisation

Every `/api/admin/*` handler is wrapped in `@admin_required`, which checks signature and expiry, CSRF (on mutations), the ADMIN role claim, and `is_active` from the database on every call. A deactivated administrator is locked out on their next request, not when their token expires.

Passenger endpoints are deliberately limited: all are GETs except complaint submission, and none return personal data. A route that needs an administrator but forgot the decorator would be a serious bug; the API tests request a sample of admin endpoints (dashboard, recommendations, complaints, ML models, `/auth/me`) without a session and expect 401, and the browser tests repeat the check from outside.

## Injection

**SQL injection** is prevented structurally: every query uses driver parameters (`%s`), never string concatenation of client input. The one dynamic SQL fragment — the `SET` list in `update_policy` — is built from field names of a pydantic model that forbids unknown fields, so the client cannot influence it. Stored procedures that take strings (`sp_quote_fare`, `sp_routes_between_stops`) use them only as values in `WHERE` clauses, never in `PREPARE`d dynamic SQL.

**NoSQL injection** in MongoDB usually happens when a client sends an object where a string was expected — `{"tracking_code": {"$ne": null}}` would match every complaint. Here the tracking code comes from the URL path (always a string), and filter values from query parameters (strings) are placed into filters as plain values; pydantic types forbid objects where strings are expected in bodies.

**Cross-site scripting** is mitigated by React, which escapes every string it renders; the code never uses `dangerouslySetInnerHTML`. A complaint description containing `<script>` is displayed as text. The `X-Content-Type-Options: nosniff` header stops browsers from interpreting JSON as HTML.

## Personal data

Complaint contact details (name, phone, e-mail) are optional, validated (the same e-mail pattern as the MongoDB `$jsonSchema` validator), visible only through admin endpoints, and excluded from the public tracking projection. Tracking codes are drawn with `secrets` from $36^6$ values per day, so guessing a valid code is impractical, and a guessed code reveals only status information. Event logs record usernames of failed logins but never passwords.

## Secrets and configuration

Secrets live in `.env`, which is git-ignored; `.env.example` holds placeholders. Outside development and testing the API refuses to start with a placeholder or a secret shorter than 32 characters. Docker publishes MySQL and MongoDB on `127.0.0.1` only, so they are not reachable from other machines.

```bash
python -c "import secrets; print(secrets.token_hex(32))"
```

generates a suitable 64-character value for `FLASK_SECRET_KEY` and `JWT_SECRET_KEY`.

## Integrity as security

The rules that protect *data integrity* also protect against misuse of a valid account:

- An administrator cannot allocate an unavailable or incompatible bus, even with crafted requests — the trigger refuses.
- An administrator cannot edit an approved recommendation, approve two recommendations for one day, or replace the allocation of a day that has operated.
- An administrator cannot rewrite history: `allocation_history` is append-only (UPDATE and DELETE triggers signal), and it records the acting user from `@app_user_id`.
- The optimizer cannot write the official allocation (checksum, static test, and code structure).

## What a real deployment would still need

The project is honest about its scope (docs/SECURITY.md):

1. **HTTPS and a production server**: gunicorn behind a TLS reverse proxy, `JWT_COOKIE_SECURE=true`, the built frontend served from the same origin.
2. **Least-privilege database users**: today the MySQL application user has all privileges on its database and the API uses MongoDB's root account.
3. **Shared rate limiting** (e.g. Redis) when running several worker processes.
4. **Token revocation**: logout clears cookies, but a stolen token stays valid until expiry; a deny-list would fix that. No password reset or multi-factor authentication.
5. **Abuse protection** for the public complaint form (CAPTCHA, per-address limits).
6. **Content-Security-Policy and HSTS** headers.
7. **Backups, retention and a privacy policy** for complaint data.
8. **Security testing**: penetration testing, dependency scanning in CI, load testing.

> [!Q] Check your understanding
> 1. Explain why storing the JWT in `localStorage` would make XSS more dangerous, and why the cookie choice makes CSRF possible.
> 2. Give two independent reasons why the evil-site auto-submitting form cannot approve a recommendation.
> 3. What does the CHECK constraint on `password_hash` protect against?
> 4. An administrator account is deactivated at 10:00; their token expires at 16:00. When do they lose access, and which line of code ensures it?
> 5. Why is "the database enforces the rules" listed as a security property?
