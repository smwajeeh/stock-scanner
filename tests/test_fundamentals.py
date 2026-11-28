from datetime import date

import pandas as pd

from scanner import fundamentals as f


class FakeFH:
    def get(self, path, **p):
        return {
            "/stock/profile2": {"name": "Zimmer Biomet", "finnhubIndustry": "Health Care", "marketCapitalization": 20000, "weburl": "https://x"},
            "/stock/insider-transactions": {"data": [
                {"name": "A B", "change": -1000, "transactionPrice": 100, "transactionCode": "S", "transactionDate": "2026-11-01"},
                {"name": "C D", "change": 500, "transactionPrice": 100, "transactionCode": "P", "transactionDate": "2026-11-02"},
                {"name": "E F", "change": 9999, "transactionPrice": 0, "transactionCode": "A", "transactionDate": "2026-11-03"}]},
            "/institutional/ownership": "paid plan",
            "/stock/recommendation": [{"period": "2026-11-01", "strongBuy": 5, "buy": 10, "hold": 8, "sell": 1, "strongSell": 0}],
            "/stock/price-target": "paid plan",
            "/stock/earnings": [{"period": "2026-09-30", "actual": 2.0, "estimate": 1.8, "surprisePercent": 11.1},
                                {"period": "2026-06-30", "actual": 1.5, "estimate": 1.6, "surprisePercent": -6.2}],
            "/calendar/earnings": {"earningsCalendar": [{"date": "2026-12-05"}]},
        }[path]


def test_card_with_fake_finnhub():
    idx = pd.date_range("2025-11-01", periods=300, freq="B")
    d = pd.DataFrame({"high": range(10, 310), "low": range(0, 300), "close": range(5, 305), "open": 0, "volume": 1}, index=idx).astype(float)
    c = f.card("ZBH", "SPY,DIA", d, FakeFH(), {}, today=date(2026, 11, 27))
    assert c["indexes"] == "S&P 500, Dow 30" and c["category"] == "Health Care"
    assert c["insiders"]["tag"] == "net selling" and c["insiders"]["sold_usd"] == 100000
    assert not c["institutions"]["available"] and "free plan" in c["institutions"]["note"]
    assert c["analysts"]["buy"] == 10 and "free plan" in c["analysts"]["target_note"]
    assert [q["result"] for q in c["earnings"]["last_quarters"]] == ["beat", "miss"]
    assert c["earnings"]["days_to_next"] == 8 and c["earnings"]["warning"]
    assert c["week52"]["position_pct"] is not None
