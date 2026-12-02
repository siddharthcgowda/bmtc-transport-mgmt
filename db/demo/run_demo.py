"""Run the SQL demonstration script and print every result (Milestone 7).

    python db/demo/run_demo.py                       # against MYSQL_DATABASE (default bmtc_ttmc)
    python db/demo/run_demo.py --database bmtc_e2e   # another copy of the data
    python db/demo/run_demo.py --quiet               # only the check summary

Uses the application's MySQL account from `.env`. Everything runs in one session that is rolled
back at the end, so the database is left exactly as it was. Exits non-zero if a statement fails
unexpectedly or a statement marked `@expect-error` succeeds.
"""

from __future__ import annotations

import argparse
import os
import sys
import warnings
from pathlib import Path

import mysql.connector

warnings.filterwarnings("ignore", message=".*MappingWarning.*")
HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]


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


def parse(path: Path) -> list[dict]:
    """Statements with their title and whether they are expected to fail."""
    steps, buf, title, expect_error = [], [], "", False
    for raw in path.read_text().splitlines():
        line = raw.rstrip()
        s = line.strip()
        if s.startswith("-- @title"):
            title = s[len("-- @title"):].strip()
            continue
        if s.startswith("-- @expect-error"):
            expect_error = True
            continue
        if s.startswith("--") or (not s and not buf):
            continue
        buf.append(line)
        if s.endswith(";"):
            steps.append({"title": title, "sql": "\n".join(buf).rstrip(";").strip(), "expect_error": expect_error})
            buf, expect_error = [], False
    return steps


def table(cols: list[str], rows: list[tuple]) -> str:
    cells = [[("" if v is None else str(v)) for v in r] for r in rows]
    widths = [max([len(c)] + [len(r[i]) for r in cells]) for i, c in enumerate(cols)]
    line = "  ".join(c.ljust(w) for c, w in zip(cols, widths))
    out = [line, "  ".join("-" * w for w in widths)]
    out += ["  ".join(v.ljust(w) for v, w in zip(r, widths)) for r in cells]
    return "\n".join(out)


def run(database: str | None = None, quiet: bool = False) -> int:
    e = env()
    db = database or e.get("MYSQL_DATABASE", "bmtc_ttmc")
    cn = mysql.connector.connect(host=e.get("MYSQL_HOST", "127.0.0.1"), port=int(e.get("MYSQL_PORT", 3306)),
                                 user=e.get("MYSQL_USER", "bmtc_app"), password=e["MYSQL_PASSWORD"], database=db,
                                 autocommit=False)
    steps = parse(HERE / "sql_demo.sql")
    failures, shown = [], None
    try:
        for st in steps:
            if not quiet and st["title"] != shown:
                print(f"\n=== {st['title']}")
                shown = st["title"]
            cur = cn.cursor()
            try:
                results = []
                if st["sql"].upper().startswith("CALL"):
                    # a CALL returns its result sets followed by a status; read them all
                    cur.execute(st["sql"], map_results=True)
                    for _stmt, rows in cur.fetchsets():
                        if cur.description:
                            results.append(([d[0] for d in cur.description], rows))
                else:
                    cur.execute(st["sql"])
                    if cur.with_rows:
                        results.append((cur.column_names, cur.fetchall()))
                if st["expect_error"]:
                    failures.append(f"expected an error but it succeeded: {st['title']}")
                    if not quiet:
                        print("!! expected an error, but the statement succeeded")
                elif not quiet:
                    for cols, rows in results:
                        print(table(list(cols), rows) if rows else "(no rows)")
                    if not results:
                        print(f"ok ({cur.rowcount} row(s) affected)" if cur.rowcount >= 0 else "ok")
            except mysql.connector.Error as err:
                if st["expect_error"]:
                    if not quiet:
                        print(f"refused by the database, as expected: [{err.errno}] {err.msg}")
                else:
                    failures.append(f"{st['title']}: [{err.errno}] {err.msg}")
                    if not quiet:
                        print(f"!! unexpected error: [{err.errno}] {err.msg}")
            finally:
                cur.close()
    finally:
        cn.rollback()          # the demo never changes the database
        cn.close()
    print(f"\n{len(steps)} statements, {len(failures)} problem(s); all changes rolled back (database: {db}).")
    for f in failures:
        print(" -", f)
    return 1 if failures else 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--database")
    ap.add_argument("--quiet", action="store_true")
    a = ap.parse_args()
    sys.exit(run(a.database, a.quiet))
