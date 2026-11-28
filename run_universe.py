"""Stage 1: build today's stock list and change log.

    python run_universe.py                  # download from the fund issuers
    python run_universe.py --from-dir DIR   # use saved files SPY.xlsx, DIA.xlsx, IWM.csv, QQQ.json
"""
import argparse
import json
from pathlib import Path

from scanner.universe import build_universe

ap = argparse.ArgumentParser()
ap.add_argument("--data", default="data")
ap.add_argument("--from-dir")
a = ap.parse_args()
rep = build_universe(Path(a.data), Path(a.from_dir) if a.from_dir else None)
print(json.dumps({k: v for k, v in rep.items() if k != "changes_today"}, indent=2))
ch = rep.get("changes_today", [])
print(f"\n{len(ch)} changes today")
for c in ch[:40]:
    print(f"  {c['type']:<16} {c['ticker']:<7} {c['detail']}")
