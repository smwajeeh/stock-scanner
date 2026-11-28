"""Stage 5: score each setup and pick at most 10 (spec section 5).

Score out of 100, three parts:
  * Volume (40): relative volume of the breakout candle, 0 at 1x rising to 40 at 3x or more.
  * Weekly agrees (30): long with a bullish weekly trend (or short with bearish) = 30,
    weekly not clear = 10, weekly against = 0.
  * Clean trend change (30):
      - decisive break (15): how far the breakout candle closed past the broken level,
        measured in ATR (average candle range); a full ATR or more = 15.
      - size of the structure broken (10): distance between the broken level and the
        swing that must hold, in ATR; 4 ATR or more = 10. Tiny wiggles score low.
      - status (5): CONFIRMED = 5, FRESH = 3.

Picks: never weak volume, score at least MIN_SCORE, one pick per stock (best timeframe),
highest scores first, at most MAX_PICKS. Fewer is fine.
"""
from __future__ import annotations

import numpy as np
import pandas as pd

MAX_PICKS = 10
MIN_SCORE = 60


def atr(df: pd.DataFrame, n: int = 14) -> pd.Series:
    pc = df["close"].shift()
    tr = np.maximum(df["high"] - df["low"], np.maximum((df["high"] - pc).abs(), (df["low"] - pc).abs()))
    return tr.rolling(n, min_periods=5).mean()


def clean_parts(df: pd.DataFrame, s) -> dict:
    a = atr(df).iloc[s.breakout_at]
    if not a or np.isnan(a):
        return {"break_atr": None, "structure_atr": None}
    c = df["close"].iloc[s.breakout_at]
    margin = (c - s.level) if s.side == "long" else (s.level - c)
    size = abs(s.level - s.stop_swing)
    return {"break_atr": round(float(margin / a), 2), "structure_atr": round(float(size / a), 2)}


def score(row: dict) -> float:
    rv = row.get("rel_volume")
    vol = 0.0 if rv is None or pd.isna(rv) else min(max(rv - 1, 0) / 2, 1) * 40
    want = "bullish" if row["side"] == "long" else "bearish"
    wk = row.get("weekly_bias")
    weekly = 30 if wk == want else (0 if wk in ("bullish", "bearish") else 10)
    b, z = row.get("break_atr"), row.get("structure_atr")
    brk = 0 if b is None or pd.isna(b) else min(max(b, 0), 1) * 15
    size = 0 if z is None or pd.isna(z) else min(z / 4, 1) * 10
    status = 5 if row["status"] == "CONFIRMED" else 3
    return round(vol + weekly + brk + size + status, 1)


def pick(res: pd.DataFrame) -> pd.DataFrame:
    ok = res[(res["volume"] != "weak (risky)") & (res["volume"] != "unknown") & (res["score"] >= MIN_SCORE)]
    ok = ok.sort_values(["score", "rel_volume"], ascending=False).drop_duplicates("ticker")
    return ok.head(MAX_PICKS).reset_index(drop=True)
