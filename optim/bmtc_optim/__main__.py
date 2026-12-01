"""Command line (run from optim/):

    python -m bmtc_optim recommend --date 2026-12-01 [--reserve 0.05] [--forecast] [--dry-run]
    python -m bmtc_optim backtest                      # validation vs current practice + docs/OPTIMIZER_REPORT.md
"""

from __future__ import annotations

import argparse
import sys
from datetime import date, timedelta

from .data import REPO, build_problem, load_config, mongo_db, mysql_conn
from .model import solve
from .store import explain, persist


def _allocation_checksum(cn) -> tuple:
    cur = cn.cursor()
    cur.execute("SELECT COUNT(*), COALESCE(SUM(CRC32(CONCAT_WS(',', cal_date, bus_id, route_id, source))), 0) "
                "FROM daily_allocation")
    row = cur.fetchone()
    cur.close()
    return tuple(int(x) for x in row)


def recommend(target: date, reserve: float, forecast: bool, dry_run: bool) -> dict:
    cfg = load_config()
    if forecast:
        sys.path.insert(0, str(REPO / "ml"))
        from bmtc_ml.predict import predict
        predict(target)
    cn = mysql_conn()
    before = _allocation_checksum(cn)
    problem, ctx = build_problem(cn, target, reserve, profile_window_days=cfg["profile_window_days"],
                                 n_quantiles=cfg["load_quantiles"])
    sol = solve(problem, cfg["solver"]["time_limit_s"], cfg["solver"]["stage2_tolerance"])
    expl = explain(problem, ctx, sol)
    out = {"totals": expl["totals"], "status": sol.status, "runtime_s": sol.runtime_s}
    if not dry_run:
        client, mdb = mongo_db()
        try:
            out.update(persist(cn, mdb, problem, ctx, sol, expl))
        finally:
            client.close()
    after = _allocation_checksum(cn)
    cn.close()
    if before != after:
        raise AssertionError("daily_allocation changed during optimization — this must never happen")
    out["daily_allocation_unchanged"] = True
    return out


def main() -> None:
    ap = argparse.ArgumentParser(prog="bmtc_optim")
    ap.add_argument("command", choices=["recommend", "backtest"])
    ap.add_argument("--date", type=date.fromisoformat)
    ap.add_argument("--reserve", type=float, help="reserve floor rho (default from config.yaml)")
    ap.add_argument("--forecast", action="store_true", help="run the ML forecast for --date first")
    ap.add_argument("--dry-run", action="store_true", help="solve and explain without storing")
    a = ap.parse_args()
    cfg = load_config()
    reserve = cfg["reserve_fraction"] if a.reserve is None else a.reserve

    if a.command == "recommend":
        if not a.date:
            ap.error("recommend needs --date")
        out = recommend(a.date, reserve, a.forecast, a.dry_run)
        for k, v in out.items():
            print(f"{k:28s} {v}")
        return

    from . import backtest, report
    bc = cfg["backtest"]
    start, end = date.fromisoformat(str(bc["start"])), date.fromisoformat(str(bc["end"]))
    df = backtest.run(start, end, cfg)
    art = REPO / "optim" / "artifacts"
    art.mkdir(exist_ok=True)
    df.to_csv(art / "backtest.csv", index=False)
    bt = backtest.summarise(df)
    print(bt["totals"].round(3).to_string())
    print(f"optimized not worse than current on {bt['days_optimized_not_worse']} of {bt['days']} days")
    cn = mysql_conn()
    preview_date = end + timedelta(days=1)
    problem, ctx = build_problem(cn, preview_date, reserve, profile_window_days=cfg["profile_window_days"],
                                 n_quantiles=cfg["load_quantiles"])
    sol = solve(problem, cfg["solver"]["time_limit_s"], cfg["solver"]["stage2_tolerance"])
    cn.close()
    report.write(explain(problem, ctx, sol), ctx, bt)
    print(f"wrote docs/OPTIMIZER_REPORT.md (preview for {preview_date})")


if __name__ == "__main__":
    main()
