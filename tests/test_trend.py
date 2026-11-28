import numpy as np
import pandas as pd

from scanner.trend import analyse, find_setup


def path(points, steps=3):
    """Candles that walk in straight legs between the given prices."""
    rows, price = [], points[0]
    for target in points[1:]:
        for p in np.linspace(price, target, steps + 1)[1:]:
            o, c = price, p
            rows.append((o, max(o, c) + 0.1, min(o, c) - 0.1, c))
            price = p
    idx = pd.bdate_range("2026-01-05", periods=len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


# up to 120, down to 100 (trend turns down), bounce 108, low 90, bounce 100, low 85
DOWN = [100, 120, 100, 108, 90, 100, 85]


def test_downtrend_break_level_is_first_bounce_after_lowest_low():
    st = analyse(path(DOWN + [92]))
    assert st.trend == "down"
    assert round(st.swing_high, 1) == 120.1
    # lowest low 84.9, first finished bounce after it -> 92.1 once the next leg forms
    st2 = analyse(path(DOWN + [92, 88]))
    assert round(st2.break_level, 1) == 92.1


def test_long_fresh_on_close_above_break_level():
    df = path(DOWN + [92, 88, 95])
    s = find_setup(df, "1Day", max_age=10)
    assert s and s.side == "long" and s.status == "FRESH"
    assert round(s.stop_swing, 1) == 84.9


def test_long_confirmed_after_higher_low():
    df = path(DOWN + [92, 88, 95, 90, 97])
    s = find_setup(df, "1Day", max_age=20)
    assert s and s.side == "long" and s.status == "CONFIRMED"
    assert s.confirm_swing > s.stop_swing


def test_wick_below_break_level_does_not_change_trend():
    df = path(DOWN + [92, 88, 95, 90, 97])
    st = analyse(df)
    lvl = st.break_level
    i = len(df)
    extra = pd.DataFrame([(97, 97.5, lvl - 1, lvl + 0.5)], columns=df.columns,
                         index=[df.index[-1] + pd.offsets.BDay(1)])
    st2 = analyse(pd.concat([df, extra]))
    assert st2.trend == "up"


def test_pullbacks_inside_uptrend_do_not_flip_it():
    # after turning up, a shallow dip that closes above the break level keeps the uptrend
    df = path(DOWN + [92, 88, 95, 90, 97, 93, 99])
    assert analyse(df).trend == "up"
