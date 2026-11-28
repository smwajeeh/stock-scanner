import pandas as pd

from scanner.structure import Leg, candle_signals, find_legs, structure


def bars(rows):
    idx = pd.bdate_range("2026-01-05", periods=len(rows))
    return pd.DataFrame(rows, columns=["open", "high", "low", "close"], index=idx)


BASE = (10, 10.5, 9.5, 10)


def test_green_needs_green_close_and_higher_high():
    df = bars([BASE, (10, 11, 9.8, 10.8), (10.8, 10.9, 10.5, 10.85), (10.85, 10.9, 10.2, 10.5)])
    # bar1 qualifies; bar2 is green but its high (10.9) is below 11 -> does not count;
    # bar3 is red and its low (10.2) is below 10.5 -> counts as red
    assert list(candle_signals(df)) == ["", "G", "", "R"]


def test_red_needs_red_close_and_lower_low():
    df = bars([BASE, (10, 10.2, 9.6, 9.7), (9.7, 9.9, 9.65, 9.66)])
    # bar1: red, low 9.6 is NOT below 9.5 -> does not count. bar2: red, 9.65 not below 9.6 -> no.
    assert list(candle_signals(df)) == ["", "", ""]


def test_doji_counts_by_its_own_colour():
    # green doji with a higher high -> G; red doji with a lower low -> R; flat candle -> nothing
    df = bars([BASE, (10, 10.8, 9.7, 10.02), (10.02, 10.5, 9.6, 10.0), (10, 10.9, 9.0, 10)])
    assert list(candle_signals(df)) == ["", "G", "R", ""]


def test_bullish_structure_up_down_up_and_swing_points():
    df = bars([
        BASE,
        (10, 11, 9.8, 10.8),        # 1 G
        (10.8, 12, 10.5, 11.8),     # 2 G  -> up leg formed
        (11.8, 13, 11.5, 12.8),     # 3 G  (swing high 13)
        (12.8, 12.9, 11.0, 11.2),   # 4 R
        (11.2, 11.4, 10.2, 10.4),   # 5 R  -> down leg formed
        (10.4, 10.6, 9.6, 9.8),     # 6 R  (swing low 9.6)
        (9.8, 10.9, 9.7, 10.7),     # 7 G
        (10.7, 11.6, 10.5, 11.5),   # 8 G  -> up leg formed
    ])
    legs = find_legs(df)
    assert [x.direction for x in legs] == ["up", "down", "up"]
    assert [x.start for x in legs] == [1, 4, 7]
    assert legs[0].extreme == 13 and legs[0].extreme_at == 3
    assert legs[1].extreme == 9.6 and legs[1].extreme_at == 6
    assert legs[2].label == "LH"  # 11.6 is below the previous swing high of 13
    # up-down-up alone is not bullish any more: it needs a higher high AND a higher low
    assert structure(legs) == "not enough legs"


def test_single_opposite_candle_does_not_flip_the_leg():
    df = bars([
        BASE,
        (10, 11, 9.8, 10.8),        # 1 G
        (10.8, 12, 10.5, 11.8),     # 2 G -> up leg
        (11.8, 11.9, 11.0, 11.1),   # 3 R (one red)
        (11.1, 12.5, 11.05, 12.4),  # 4 G (green again: the single red is forgotten)
        (12.4, 12.45, 11.0, 12.0),  # 5 R (low 11.0 below 11.05)
        (12.0, 12.2, 11.95, 12.1),  # 6 does not count -> breaks the pair (they must be next to each other)
        (12.1, 12.15, 11.5, 11.6),  # 7 R (only one red in a row)
        (11.6, 11.7, 11.2, 11.3),   # 8 R -> 7 and 8 are back to back: down leg starts at 7
    ])
    legs = find_legs(df)
    assert [x.direction for x in legs] == ["up", "down"]
    assert legs[1].start == 7 and legs[1].confirm == 8
    assert legs[0].extreme == 12.5  # swing high of the up leg


def test_bearish_structure():
    df = bars([
        BASE,
        (10, 10.1, 9.2, 9.3),       # 1 R
        (9.3, 9.4, 8.6, 8.7),       # 2 R -> down leg
        (8.7, 9.5, 8.65, 9.4),      # 3 G
        (9.4, 9.9, 9.3, 9.8),       # 4 G -> up leg (swing low 8.6)
        (9.8, 9.85, 9.1, 9.2),      # 5 R
        (9.2, 9.25, 8.4, 8.5),      # 6 R -> down leg
    ])
    legs = find_legs(df)
    assert [x.direction for x in legs] == ["down", "up", "down"]
    assert legs[2].label == "LL"


def _legs(*pairs):
    return [Leg(d, i, i, i, 0.0, i, label=lab) for i, (d, lab) in enumerate(pairs)]


def test_bullish_needs_higher_high_and_higher_low():
    assert structure(_legs(("up", ""), ("down", ""), ("up", "HH"), ("down", "HL"))) == "bullish"
    assert structure(_legs(("down", ""), ("up", ""), ("down", "HL"), ("up", "HH"))) == "bullish"
    assert structure(_legs(("up", ""), ("down", ""), ("up", "HH"), ("down", "LL"))) == "mixed"


def test_bearish_needs_lower_high_and_lower_low():
    assert structure(_legs(("up", ""), ("down", ""), ("up", "LH"), ("down", "LL"))) == "bearish"
    assert structure(_legs(("up", ""), ("down", ""), ("up", "LH"), ("down", "HL"))) == "mixed"
