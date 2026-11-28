import pandas as pd

from scanner.volume import relative_volume, volume_label


def test_daily_relative_volume_and_labels():
    idx = pd.bdate_range("2026-01-05", periods=61)
    df = pd.DataFrame({"volume": [100.0] * 60 + [250.0]}, index=idx)
    rv = relative_volume(df, 60, "1Day")
    assert rv == 2.5 and volume_label(rv) == "strong"
    assert volume_label(1.2) == "weak (risky)" and volume_label(1.7) == "good"


def test_4h_compares_same_slot_only():
    times = []
    for d in pd.bdate_range("2026-01-05", periods=30):
        times += [d + pd.Timedelta(hours=9, minutes=30), d + pd.Timedelta(hours=13, minutes=30)]
    vol = [200.0, 50.0] * 30
    vol[-2] = 400.0  # last morning candle
    df = pd.DataFrame({"volume": vol}, index=pd.DatetimeIndex(times))
    assert relative_volume(df, len(df) - 2, "4Hour") == 2.0
