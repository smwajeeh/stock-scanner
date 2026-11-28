"""Stage 4: relative volume of the breakout candle (spec section 4).

Relative volume = breakout candle volume / average volume of the 50 days before it.
  * Daily: the breakout day's volume against the 50 previous days.
  * 4-hour: the breakout candle against the same 4-hour slot (morning 9:30-13:30
    or afternoon 13:30-16:00) on the 50 previous days, so a morning candle is
    not compared with quieter afternoons.
Below 1.5x = weak (risky), 1.5x-2x = good, above 2x = strong. Thresholds are settings.
"""
from __future__ import annotations

import pandas as pd

WEAK_BELOW = 1.5
STRONG_ABOVE = 2.0
LOOKBACK_DAYS = 50


def relative_volume(df: pd.DataFrame, i: int, timeframe: str) -> float | None:
    v = df["volume"]
    if timeframe == "4Hour":
        t = df.index[i]
        same = v.iloc[:i][df.index[:i].time == t.time()]
        base = same.iloc[-LOOKBACK_DAYS:]
    else:
        base = v.iloc[max(0, i - LOOKBACK_DAYS):i]
    if len(base) < 20 or base.mean() <= 0:
        return None
    return float(v.iloc[i] / base.mean())


def volume_label(rv: float | None) -> str:
    if rv is None:
        return "unknown"
    if rv < WEAK_BELOW:
        return "weak (risky)"
    if rv <= STRONG_ABOVE:
        return "good"
    return "strong"
