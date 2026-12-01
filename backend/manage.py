"""Administrative commands (run from the repository root).

    python -m backend.manage create-admin --username alice --full-name "Alice Admin"
    python -m backend.manage set-password --username alice
    python -m backend.manage deactivate --username alice

Passwords are read interactively (or from the BMTC_ADMIN_PASSWORD environment variable for
automation) and stored only as bcrypt hashes. There are no default accounts.
"""

from __future__ import annotations

import argparse
import getpass
import os
import sys

from .app import create_app, db
from .app.auth import hash_password


def _password() -> str:
    pw = os.environ.get("BMTC_ADMIN_PASSWORD") or getpass.getpass("Password (min 10 characters): ")
    if len(pw) < 10:
        sys.exit("Password must have at least 10 characters")
    if not os.environ.get("BMTC_ADMIN_PASSWORD") and getpass.getpass("Repeat password: ") != pw:
        sys.exit("Passwords do not match")
    return pw


def main() -> None:
    ap = argparse.ArgumentParser(prog="backend.manage")
    ap.add_argument("command", choices=["create-admin", "set-password", "deactivate"])
    ap.add_argument("--username", required=True)
    ap.add_argument("--full-name")
    a = ap.parse_args()
    app = create_app()
    with app.app_context():
        with db.transaction() as cur:
            if a.command == "create-admin":
                cur.execute("INSERT INTO app_user (username, password_hash, full_name, role) VALUES (%s, %s, %s, 'ADMIN')",
                            (a.username, hash_password(_password()), a.full_name or a.username))
            elif a.command == "set-password":
                cur.execute("UPDATE app_user SET password_hash = %s, is_active = TRUE WHERE username = %s",
                            (hash_password(_password()), a.username))
            else:
                cur.execute("UPDATE app_user SET is_active = FALSE WHERE username = %s", (a.username,))
            if cur.rowcount == 0:
                sys.exit(f"No change: user {a.username!r} not found")
    print(f"{a.command}: {a.username} done")


if __name__ == "__main__":
    main()
