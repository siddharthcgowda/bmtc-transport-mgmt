"""Command line: python -m bmtc_datagen {generate|load|validate|all} [--days N] [--workers W]"""

import argparse
import json

from . import generate as gen


def main() -> None:
    ap = argparse.ArgumentParser(prog="bmtc_datagen")
    ap.add_argument("command", choices=["generate", "load", "validate", "all"])
    ap.add_argument("--days", type=int, help="generate only the first N days (pilot runs)")
    ap.add_argument("--workers", type=int)
    a = ap.parse_args()
    if a.command in ("generate", "all"):
        m = gen.generate(days=a.days, workers=a.workers)
        print(json.dumps({k: m[k] for k in ("days", "fleet_size", "staff")}),
              json.dumps({k: v for k, v in m["simulation"].items() if not isinstance(v, (list, dict))}))
    if a.command in ("load", "all"):
        from . import load
        load.load_all()
    if a.command in ("validate", "all"):
        from . import validate
        ok = validate.run()
        raise SystemExit(0 if ok else 1)


if __name__ == "__main__":
    main()
