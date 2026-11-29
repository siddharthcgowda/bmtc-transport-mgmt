# db/

| Path | Contents | Milestone |
|---|---|---|
| `mysql/` | Schema (DDL), views, stored procedures, triggers, SQL tests | 1 |
| `mysql/init/` | `*.sql` / `*.sh` files executed automatically by Docker on the **first** start of an empty MySQL volume | 1 |
| `mongo/` | Collection validators and indexes | 1 |
| `mongo/init/` | `*.js` / `*.sh` files executed automatically by Docker on the **first** start of an empty MongoDB volume | 1 |

Init scripts run only once per volume. To re-run them: `docker compose down -v && docker compose up -d`.
