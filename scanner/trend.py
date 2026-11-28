"""Trend, swing points and trend-change setups (the owner's rules, 2026-11-26).

Each timeframe is read on its own, candle by candle:

* Uptrend. The trend holds until a candle CLOSES below the "break level". The
  break level moves up in two ways:
    - when price goes above the high the last pullback started from (even with
      one candle), the low it rallied from becomes the break level (MSFT,
      Nov 2026: 504.96);
    - when the first pullback after the trend's highest high finishes (the
      next up leg forms), its low becomes the break level (HON 4h: 211.94).
  Wicks below it do not count, and lower pullbacks inside the trend do not move
  it. Right after the trend turns up, the break level is the swing low.
* Downtrend: the mirror image. The break level is the high of the first bounce
  that finishes after the trend's lowest low so far; a candle must CLOSE above
  it. Right after the trend turns down, the break level is the swing high.
* Swing high = the highest point of the last uptrend (marked when it ends).
  Swing low  = the lowest point of the last downtrend (marked when it ends).

Setups (spec section 3) are the trend changes themselves:
  LONG  FRESH      a close above the downtrend's break level (the break of structure)
        CONFIRMED  the first pullback after it finishes above the swing low (a higher low)
        FAILED     a close back below the break level: the trend turns down again
  SHORT the mirror image.
"""
from __future__ import annotations

from dataclasses import dataclass, field, asdict

import numpy as np
import pandas as pd

from .structure import Leg, find_legs

MAX_AGE = {"1Day": 5, "4Hour": 10, "1Week": 3}
MAX_BREAKOUT_AGE = {"1Day": 20, "4Hour": 40, "1Week": 8}  # a CONFIRMED setup is only shown if its break is this recent (about 4 weeks)
NEW_HIGH_RULE = True   # a new trend high moves the break level to the low the move came from


@dataclass
class Setup:
    side: str             # "long" / "short"
    status: str           # FRESH / CONFIRMED / FAILED
    level: float          # break level that was closed through
    level_at: int
    stop_swing: float     # swing that must hold (swing low for longs, swing high for shorts)
    stop_at: int
    breakout_at: int
    confirm_at: int | None = None
    confirm_swing: float | None = None
    event_at: int = 0

    def dated(self, idx: pd.Index) -> dict:
        d = asdict(self)
        for k in ("level_at", "stop_at", "breakout_at", "confirm_at", "event_at"):
            d[k] = str(idx[d[k]].date()) if d[k] is not None else ""
        return d


@dataclass
class TrendState:
    trend: str | None = None          # "up", "down" or None (not known yet)
    trend_since: int | None = None
    swing_high: float | None = None
    swing_high_at: int | None = None
    swing_low: float | None = None
    swing_low_at: int | None = None
    break_level: float | None = None  # a close beyond this changes the trend
    break_level_at: int | None = None
    setups: list = field(default_factory=list)

    def bias(self) -> str:
        return {"up": "bullish", "down": "bearish"}.get(self.trend, "not enough data")


def analyse(df: pd.DataFrame, legs: list[Leg] | None = None) -> TrendState:
    legs = find_legs(df, refine=False)   # swings without look-ahead
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    c = df["close"].to_numpy(dtype=float)
    n = len(df)
    st = TrendState()

    # Legs whose extreme becomes known at each bar (when the next leg forms).
    finished: dict[int, list[Leg]] = {}
    for k in range(len(legs) - 1):
        finished.setdefault(legs[k + 1].confirm, []).append(legs[k])
    formed: dict[int, list[Leg]] = {}
    for leg in legs:
        formed.setdefault(leg.confirm, []).append(leg)
    peak = peak_at = None            # trend extreme a pullback started from (uptrend: a high)

    last_hi = last_lo = None         # latest finished swing high / low (used before a trend is known)
    ext = ext_at = None              # highest high (uptrend) / lowest low (downtrend) of the current trend
    level_set_for = None             # the extreme whose first pullback already set the break level
    active: Setup | None = None

    def flip(i, new):
        nonlocal ext, ext_at, level_set_for, active
        old_level, old_level_at = st.break_level, st.break_level_at
        if new == "up":
            if st.trend == "down":
                st.swing_low, st.swing_low_at = ext, ext_at
            st.trend, st.trend_since = "up", i
            st.break_level, st.break_level_at = st.swing_low, st.swing_low_at
            ext, ext_at = h[i], i
            side, stop, stop_at = "long", st.swing_low, st.swing_low_at
        else:
            if st.trend == "up":
                st.swing_high, st.swing_high_at = ext, ext_at
            st.trend, st.trend_since = "down", i
            st.break_level, st.break_level_at = st.swing_high, st.swing_high_at
            ext, ext_at = l[i], i
            side, stop, stop_at = "short", st.swing_high, st.swing_high_at
        level_set_for = None
        peak = peak_at = None
        if active is not None and active.status != "FAILED":
            active.status = "FAILED"
        active = Setup(side, "FRESH", old_level, old_level_at, stop, stop_at, i, event_at=i)
        st.setups.append(active)

    for i in range(n):
        # 1) trend change: a close beyond the break level
        if st.trend == "up" and c[i] < st.break_level:
            flip(i, "down")
        elif st.trend == "down" and c[i] > st.break_level:
            flip(i, "up")
        elif st.trend is None and last_hi is not None and last_lo is not None:
            if c[i] > last_hi[0]:
                st.swing_low, st.swing_low_at = min((x for x in (last_lo,)), key=lambda x: x[0])
                st.break_level, st.break_level_at = last_hi
                st.trend = "down"; ext, ext_at = st.swing_low, st.swing_low_at
                flip(i, "up")
                st.setups.clear(); active = None
            elif c[i] < last_lo[0]:
                st.swing_high, st.swing_high_at = last_hi
                st.break_level, st.break_level_at = last_lo
                st.trend = "up"; ext, ext_at = st.swing_high, st.swing_high_at
                flip(i, "down")
                st.setups.clear(); active = None

        # 2) extremes of the current trend; a new extreme beyond the point the last
        #    pullback started from moves the break level to where the move came from
        if st.trend == "up" and h[i] > ext:
            if NEW_HIGH_RULE and peak is not None and h[i] > peak:
                j = peak_at + int(np.argmin(l[peak_at:i + 1]))
                if l[j] > st.break_level:
                    st.break_level, st.break_level_at = float(l[j]), j
                peak = peak_at = None
            ext, ext_at = h[i], i
        elif st.trend == "down" and l[i] < ext:
            if NEW_HIGH_RULE and peak is not None and l[i] < peak:
                j = peak_at + int(np.argmax(h[peak_at:i + 1]))
                if h[j] < st.break_level:
                    st.break_level, st.break_level_at = float(h[j]), j
                peak = peak_at = None
            ext, ext_at = l[i], i
        # a pullback leg forming inside the trend: remember the extreme it started from
        for leg in formed.get(i, []):
            if st.trend == "up" and leg.direction == "down" and peak is None:
                peak, peak_at = ext, ext_at
            elif st.trend == "down" and leg.direction == "up" and peak is None:
                peak, peak_at = ext, ext_at

        # 3) swings that finish on this bar
        for leg in finished.get(i, []):
            if leg.direction == "up":
                last_hi = (leg.extreme, leg.extreme_at)
            else:
                last_lo = (leg.extreme, leg.extreme_at)
            if st.trend == "up" and leg.direction == "down" and leg.extreme_at > ext_at and level_set_for != ext_at:
                st.break_level, st.break_level_at = leg.extreme, leg.extreme_at
                level_set_for = ext_at
                if active is not None and active.side == "long" and active.status == "FRESH":
                    active.status, active.confirm_at, active.confirm_swing, active.event_at = "CONFIRMED", i, leg.extreme, i
            elif st.trend == "down" and leg.direction == "up" and leg.extreme_at > ext_at and level_set_for != ext_at:
                st.break_level, st.break_level_at = leg.extreme, leg.extreme_at
                level_set_for = ext_at
                if active is not None and active.side == "short" and active.status == "FRESH":
                    active.status, active.confirm_at, active.confirm_swing, active.event_at = "CONFIRMED", i, leg.extreme, i
    return st


def find_setup(df: pd.DataFrame, timeframe: str = "1Day", legs: list[Leg] | None = None,
               max_age: int | None = None, state: TrendState | None = None) -> Setup | None:
    """The live setup on this chart, or None. FAILED and stale setups are dropped."""
    st = analyse(df, legs) if state is None else state
    max_age = MAX_AGE.get(timeframe, 5) if max_age is None else max_age
    if not st.setups:
        return None
    s = st.setups[-1]
    if s.status == "FAILED" or len(df) - 1 - s.event_at >= max_age:
        return None
    if len(df) - 1 - s.breakout_at >= MAX_BREAKOUT_AGE.get(timeframe, 20):
        return None
    return s
