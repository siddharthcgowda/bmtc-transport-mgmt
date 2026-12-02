"""The SQL demonstration script runs cleanly on the full dataset and leaves no trace."""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2] / "db" / "demo"))
import run_demo  # noqa: E402

from conftest import DB  # noqa: E402


def test_sql_demo_runs_and_rolls_back(sql, capsys):
    before = sql("SELECT (SELECT COUNT(*) FROM maintenance_record) AS m, (SELECT COUNT(*) FROM allocation_history) AS h, "
                 "(SELECT COUNT(*) FROM bus_availability) AS a")[0]
    assert run_demo.run(database=DB, quiet=True) == 0
    assert "0 problem(s); all changes rolled back" in capsys.readouterr().out
    after = sql("SELECT (SELECT COUNT(*) FROM maintenance_record) AS m, (SELECT COUNT(*) FROM allocation_history) AS h, "
                "(SELECT COUNT(*) FROM bus_availability) AS a")[0]
    assert after == before
