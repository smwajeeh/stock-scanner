"""Stage 2: read market structure for a few tickers and draw a chart for each.

    python run_structure.py AAPL NVDA IWM --start 2025-06-01
    python run_structure.py --demo          # the hand-made example candles from the tests
"""
import argparse
from pathlib import Path

import pandas as pd

from scanner.charts import draw
from scanner.structure import find_legs, legs_table, summarise, to_weekly

ap = argparse.ArgumentParser()
ap.add_argument("tickers", nargs="*")
ap.add_argument("--start", default="2025-06-01")
ap.add_argument("--daily-start", default=None, help="draw daily charts from this date (keeps them readable)")
ap.add_argument("--out", default="out/stage2")
ap.add_argument("--demo", action="store_true")
a = ap.parse_args()
out = Path(a.out)


def report(name, df):
    legs = find_legs(df)
    s = summarise(df, legs)
    print(f"{name:<18} {s['structure']:<16} leg now: {s['current_leg']} since {s['current_leg_started']}"
          f"  | swing high {s['last_swing_high']} ({s['last_swing_high_date']})"
          f"  swing low {s['last_swing_low']} ({s['last_swing_low_date']})  | {s['recent_swings']}")
    legs_table(df, legs).to_csv(out / f"{name}_legs.csv", index=False)
    draw(df, legs, name, out / f"{name}.png")
    return s


out.mkdir(parents=True, exist_ok=True)
if a.demo:
    idx = pd.bdate_range("2026-01-05", periods=9)
    demo = pd.DataFrame([(10, 10.5, 9.5, 10), (10, 11, 9.8, 10.8), (10.8, 12, 10.5, 11.8),
                         (11.8, 13, 11.5, 12.8), (12.8, 12.9, 11.0, 11.2), (11.2, 11.4, 10.2, 10.4),
                         (10.4, 10.6, 9.6, 9.8), (9.8, 10.9, 9.7, 10.7), (10.7, 11.6, 10.5, 11.5)],
                        columns=["open", "high", "low", "close"], index=idx)
    report("demo_bullish", demo)
else:
    from scanner.prices import get_bars
    bars = get_bars(a.tickers, "1Day", a.start)
    for t in a.tickers:
        if t not in bars:
            print(f"{t}: no data")
            continue
        report(f"{t}_daily", bars[t].loc[a.daily_start:] if a.daily_start else bars[t])
        report(f"{t}_weekly", to_weekly(bars[t]))
