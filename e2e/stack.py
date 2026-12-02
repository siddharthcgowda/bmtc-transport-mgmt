"""Isolated end-to-end test databases (Milestone 7).

The end-to-end tests change data (they approve recommendations, record breakdowns, submit
complaints), so they never run against the application databases. Instead, the full generated
dataset in `bmtc_ttmc` is cloned into `bmtc_e2e` (MySQL and MongoDB), a throw-away admin account
is created there with `backend.manage`, and everything is dropped afterwards.

    python e2e/stack.py up        # clone (about a minute) and create the e2e admin; prints nothing secret
    python e2e/stack.py down      # drop bmtc_e2e in MySQL and MongoDB

Normally `python e2e/run.py` calls these for you. Needs `docker compose up -d` and the dataset,
models and recommendation built as described in the README (Milestones 2-4).

`trip_ticket_summary` (about 10 million ticket aggregates) is cloned without rows: no API endpoint,
ML feature or optimizer input reads it, and copying it would triple the setup time.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
SOURCE = "bmtc_ttmc"
E2E_DB = os.environ.get("E2E_DATABASE", "bmtc_e2e")
E2E_ADMIN = "e2e_admin"
SKIP_ROWS = ("trip_ticket_summary",)


def env() -> dict[str, str]:
    out: dict[str, str] = {}
    p = REPO / ".env"
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                out[k.strip()] = v.strip()
    return {**out, **os.environ}


def _mysql_container() -> str:
    return os.environ.get("BMTC_MYSQL_CONTAINER", "bmtc-mysql")


def _mongo_container() -> str:
    return os.environ.get("BMTC_MONGO_CONTAINER", "bmtc-mongo")


def _sh_mysql(script: str) -> None:
    """Run a shell script inside the MySQL container as root (password via MYSQL_PWD, never on argv)."""
    e = env()
    _run(["docker", "exec", "-e", f"MYSQL_PWD={e['MYSQL_ROOT_PASSWORD']}", _mysql_container(), "bash", "-c",
          "set -euo pipefail; " + script])


def _sh_mongo(script: str) -> None:
    e = env()
    _run(["docker", "exec", "-e", f"MU={e['MONGO_INITDB_ROOT_USERNAME']}", "-e", f"MP={e['MONGO_INITDB_ROOT_PASSWORD']}",
          _mongo_container(), "bash", "-c", "set -euo pipefail; " + script])


def _run(cmd: list[str], **kw) -> None:
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        msg = "\n".join(x for x in (r.stderr or "").splitlines() if "Using a password" not in x)
        raise SystemExit(f"command failed ({r.returncode}): {' '.join(cmd[:2])} ...\n{msg or r.stdout}")


def clone_mysql() -> None:
    user = env().get("MYSQL_USER", "bmtc_app")
    ignore = " ".join(f"--ignore-table={SOURCE}.{t}" for t in SKIP_ROWS)
    opts = "-uroot --single-transaction --no-tablespaces --set-gtid-purged=OFF"
    _sh_mysql(
        f'mysql -uroot -e "DROP DATABASE IF EXISTS {E2E_DB}; CREATE DATABASE {E2E_DB}; '
        f"GRANT ALL PRIVILEGES ON {E2E_DB}.* TO '{user}'@'%';\"\n"
        f"{{ mysqldump {opts} --no-data --skip-triggers {SOURCE} {' '.join(SKIP_ROWS)}; "
        f"mysqldump {opts} --routines --triggers {ignore} {SOURCE}; }} "
        f'| mysql -uroot --init-command="SET SESSION sql_log_bin=0" {E2E_DB}')


def clone_mongo() -> None:
    _sh_mongo(
        'mongodump -u "$MU" -p "$MP" --authenticationDatabase admin --quiet --archive '
        f"--db {SOURCE} | mongorestore -u \"$MU\" -p \"$MP\" --authenticationDatabase admin --quiet --archive --drop "
        f"--nsFrom '{SOURCE}.*' --nsTo '{E2E_DB}.*'")


def create_admin(password: str) -> None:
    e = {**os.environ, "MYSQL_DATABASE": E2E_DB, "MONGO_DATABASE": E2E_DB, "BMTC_ADMIN_PASSWORD": password}
    _run([sys.executable, "-m", "backend.manage", "create-admin", "--username", E2E_ADMIN,
          "--full-name", "E2E Test Admin"], cwd=REPO, env=e)


def up(password: str) -> None:
    if E2E_DB == SOURCE:
        raise SystemExit("Refusing to use the application database for end-to-end tests")
    clone_mysql()
    clone_mongo()
    create_admin(password)


def down() -> None:
    if E2E_DB == SOURCE:
        raise SystemExit("Refusing to drop the application database")
    _sh_mysql(f'mysql -uroot -e "DROP DATABASE IF EXISTS {E2E_DB}"')
    _sh_mongo(f'mongosh -u "$MU" -p "$MP" --authenticationDatabase admin --quiet --eval '
              f'"db.getSiblingDB(\'{E2E_DB}\').dropDatabase()"')


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "up":
        pw = os.environ.get("E2E_ADMIN_PASSWORD")
        if not pw:
            raise SystemExit("Set E2E_ADMIN_PASSWORD (at least 10 characters) for the throw-away e2e admin")
        up(pw)
        print(f"{E2E_DB} ready; admin user {E2E_ADMIN}")
    elif cmd == "down":
        down()
        print(f"{E2E_DB} dropped")
    else:
        raise SystemExit("usage: python e2e/stack.py up|down")
