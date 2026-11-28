"""Stage 2: Wyckwolf market structure rules (spec section 2).

Rules (spec section 2, with the owner's answers of 2026-11-26):
  * A candle counts toward an up leg only if it closes green AND its high is
    above the previous candle's high. A doji counts the same way, by its own
    colour: a doji that closes slightly green can extend an up leg, one that
    closes slightly red can extend a down leg.
  * A candle counts toward a down leg only if it closes red AND its low is
    below the previous candle's low.
  * A candle that does not meet its condition does not count; the leg keeps
    waiting.
  * An up leg forms with two consecutive qualifying green candles; a down leg
    with two consecutive qualifying red candles.
  * A single opposite candle does not end a leg. The leg flips only when two
    qualifying candles of the opposite colour form.
  * Swing high = highest point of the last up leg. Swing low = lowest point of
    the last down leg.
  * Bullish (uptrend) = the latest swing high is a higher high AND the latest
    swing low is a higher low. Bearish (downtrend) = lower high AND lower low.
    Anything else is "mixed".
  * Each timeframe is read on its own.

Choices made where the rules are silent (settings below, easy to change):
  * "Consecutive" means consecutive among QUALIFYING candles: candles that do
    not qualify are skipped, they neither count nor reset the count.
  * A candle that closes exactly where it opened has no colour, so it does not
    count either way (FLAT_CANDLE_COUNTS = False).
  * A leg runs from its first qualifying candle up to and including the first
    candle of the next leg, so an outside bar that starts the next leg still
    counts toward the previous leg's extreme.
"""
from __future__ import annotations

from dataclasses import dataclass, asdict

import numpy as np
import pandas as pd

FLAT_CANDLE_COUNTS = False
CLOSE_BEYOND_COUNTS = False
STRICT_CONSECUTIVE = True  # the two qualifying candles must be next to each other  # also count a green candle that closes above the previous close (red: below)


@dataclass
class Leg:
    direction: str        # "up" or "down"
    start: int            # bar index of the first qualifying candle
    confirm: int          # bar index of the second qualifying candle (leg is formed here)
    end: int              # last bar index belonging to this leg
    extreme: float        # swing high for up legs, swing low for down legs
    extreme_at: int       # bar index of that extreme
    label: str = ""       # HH / LH for up legs, HL / LL for down legs
    complete: bool = True # False for the leg that is still running


def candle_signals(df: pd.DataFrame) -> pd.Series:
    """'G' = counts toward an up leg, 'R' = counts toward a down leg, '' = does not count."""
    o, h, l, c = (df[k].to_numpy(dtype=float) for k in ("open", "high", "low", "close"))
    prev_h = np.r_[np.nan, h[:-1]]
    prev_l = np.r_[np.nan, l[:-1]]
    flat = c == o
    is_green = (c > o) | (flat & FLAT_CANDLE_COUNTS)
    is_red = (c < o) | (flat & FLAT_CANDLE_COUNTS)
    prev_c = np.r_[np.nan, c[:-1]]
    up_ok = (h > prev_h) | ((c > prev_c) if CLOSE_BEYOND_COUNTS else False)
    dn_ok = (l < prev_l) | ((c < prev_c) if CLOSE_BEYOND_COUNTS else False)
    green = is_green & up_ok
    red = is_red & dn_ok & ~green
    out = np.where(green, "G", np.where(red, "R", ""))
    out[0] = ""  # the first bar has no previous candle
    return pd.Series(out, index=df.index)


def find_legs(df: pd.DataFrame, refine: bool = True) -> list[Leg]:
    """refine=False keeps each swing inside its own leg (no look-ahead; used by the trend engine)."""
    sig = candle_signals(df).to_numpy()
    h = df["high"].to_numpy(dtype=float)
    l = df["low"].to_numpy(dtype=float)
    n = len(df)

    starts: list[tuple[str, int, int]] = []  # (direction, start, confirm)
    cur = None
    run: list[int] = []
    run_dir = None
    for i, s in enumerate(sig):
        if not s:
            if STRICT_CONSECUTIVE:
                run = []   # a candle in between breaks the pair (the owner, 2026-11-27)
            continue  # does not qualify: the leg keeps waiting
        d = "up" if s == "G" else "down"
        if cur is None:
            if d == run_dir:
                run.append(i)
            else:
                run, run_dir = [i], d
            if len(run) == 2:
                starts.append((d, run[0], run[1]))
                cur, run = d, []
        elif d == cur:
            run = []  # a single opposite candle followed by a same-colour one: no flip
        else:
            run.append(i)
            if len(run) == 2:
                starts.append((d, run[0], run[1]))
                cur, run = d, []

    legs: list[Leg] = []
    for k, (d, s, cf) in enumerate(starts):
        last = k == len(starts) - 1
        end = n - 1 if last else starts[k + 1][1]
        seg = slice(s, end + 1)
        if d == "up":
            j = s + int(np.argmax(h[seg]))
            ext = h[j]
        else:
            j = s + int(np.argmin(l[seg]))
            ext = l[j]
        legs.append(Leg(d, s, cf, end, float(ext), j, complete=not last))

    # A swing high is the highest point between the swing lows on either side of
    # it (and a swing low the lowest point between the swing highs), even when
    # that candle falls just after the next leg has formed (the owner, 2026-11-26:
    # HON 4-hour summer high 252.19).
    lows0 = {k: x.extreme_at for k, x in enumerate(legs)}
    for k, leg in enumerate(legs if refine else []):
        lo = lows0[k - 1] + 1 if k > 0 else leg.start
        hi = lows0[k + 1] if k + 1 < len(legs) else n - 1
        if hi < lo:
            continue
        seg = slice(lo, hi + 1)
        if leg.direction == "up":
            j = lo + int(np.argmax(h[seg]))
            if h[j] > leg.extreme:
                leg.extreme, leg.extreme_at = float(h[j]), j
        else:
            j = lo + int(np.argmin(l[seg]))
            if l[j] < leg.extreme:
                leg.extreme, leg.extreme_at = float(l[j]), j

    # Label each swing against the previous swing of the same kind.
    prev = {"up": None, "down": None}
    for leg in legs:
        p = prev[leg.direction]
        if p is not None:
            if leg.direction == "up":
                leg.label = "HH" if leg.extreme > p else "LH"
            else:
                leg.label = "HL" if leg.extreme > p else "LL"
        prev[leg.direction] = leg.extreme
    return legs


def structure(legs: list[Leg]) -> str:
    """Bullish = latest swing high is HH and latest swing low is HL.
    Bearish = latest swing high is LH and latest swing low is LL."""
    ups = [x for x in legs if x.direction == "up" and x.label]
    downs = [x for x in legs if x.direction == "down" and x.label]
    if not ups or not downs:
        return "not enough legs"
    hi, lo = ups[-1].label, downs[-1].label
    if hi == "HH" and lo == "HL":
        return "bullish"
    if hi == "LH" and lo == "LL":
        return "bearish"
    return "mixed"


def summarise(df: pd.DataFrame, legs: list[Leg]) -> dict:
    idx = df.index
    ups = [x for x in legs if x.direction == "up"]
    downs = [x for x in legs if x.direction == "down"]
    return {
        "structure": structure(legs),
        "current_leg": legs[-1].direction if legs else None,
        "current_leg_started": str(idx[legs[-1].start].date()) if legs else None,
        "last_swing_high": round(ups[-1].extreme, 2) if ups else None,
        "last_swing_high_date": str(idx[ups[-1].extreme_at].date()) if ups else None,
        "last_swing_low": round(downs[-1].extreme, 2) if downs else None,
        "last_swing_low_date": str(idx[downs[-1].extreme_at].date()) if downs else None,
        "recent_swings": " ".join(x.label or "-" for x in legs[-6:]),
        "legs": len(legs),
    }


def legs_table(df: pd.DataFrame, legs: list[Leg]) -> pd.DataFrame:
    rows = []
    for x in legs:
        r = asdict(x)
        for k in ("start", "confirm", "end", "extreme_at"):
            r[k + "_date"] = str(df.index[r.pop(k)].date())
        rows.append(r)
    return pd.DataFrame(rows)


def to_weekly(daily: pd.DataFrame) -> pd.DataFrame:
    """Weekly candles (Monday to Friday) built from daily ones."""
    w = daily.resample("W-FRI").agg({"open": "first", "high": "max", "low": "min",
                                     "close": "last", "volume": "sum"})
    return w.dropna(subset=["open"])
