"""Stage 6: the dark web dashboard (spec section 6), one self-contained HTML page.

Layout: a filterable, sortable pick list beside a live chart. Each pick shows ticker,
long/short, FRESH/CONFIRMED, relative volume, daily and weekly bias, index tags and
category, with a small price line. Selecting a pick shows an interactive candle chart
(zoom ranges, overlay toggles, price readout on hover, volume bars) with the swing
high, swing low, broken level, break level now and breakout candle marked; a
Fundamentals tab (spec section 7); and an index change-log panel.
On a phone the list is the home view and a pick opens full screen.
"""
from __future__ import annotations

import json
from pathlib import Path

import pandas as pd

CHART_LIB = "https://cdn.jsdelivr.net/npm/lightweight-charts@4.1.3/dist/lightweight-charts.standalone.production.js"


def _p(x) -> float:
    """Prices rounded to what matters, so the per-stock files stay small."""
    x = float(x)
    return round(x, 2) if abs(x) >= 10 else round(x, 4)


def chart_data(df: pd.DataFrame, s, st, bars: int) -> dict:
    """Candles plus the levels to draw. Indexes refer to the full df. `s` (the setup) may be None."""
    start = max(0, len(df) - bars)
    part = df.iloc[start:]
    ts = [int(pd.Timestamp(t).timestamp()) for t in part.index]

    def at(i):
        return int(pd.Timestamp(df.index[i]).timestamp()) if i is not None and i >= start else None

    marks = []
    if st.swing_high is not None:
        marks.append({"kind": "swing_high", "price": _p(st.swing_high), "t": at(st.swing_high_at)})
    if st.swing_low is not None:
        marks.append({"kind": "swing_low", "price": _p(st.swing_low), "t": at(st.swing_low_at)})
    if st.break_level is not None:
        marks.append({"kind": "break_now", "price": _p(st.break_level), "t": at(st.break_level_at)})
    if s is not None:
        marks.append({"kind": "level", "price": _p(s.level), "t": at(s.level_at)})
        marks.append({"kind": "breakout", "price": _p(df["close"].iloc[s.breakout_at]), "t": at(s.breakout_at)})
        if s.confirm_at is not None:
            marks.append({"kind": "confirm", "price": _p(s.confirm_swing), "t": at(s.confirm_at)})
    return {
        "candles": [[t, _p(o), _p(h), _p(lo), _p(c), int(v)]
                    for t, o, h, lo, c, v in zip(ts, part["open"], part["high"], part["low"], part["close"], part["volume"])],
        "marks": marks,
        "trend": st.trend,
        "side": s.side if s is not None else None,
        "status": s.status if s is not None else None,
    }


# How many candles each stock's own chart file keeps (about a year daily, ~5 months 4-hour, 2 years weekly).
STOCK_BARS = {"1Day": 250, "4Hour": 200, "1Week": 104}


def write_stock_chart(folder: Path, ticker: str, frames: dict) -> Path:
    """One small file per stock, read by the dashboard only when that stock is clicked.

    frames maps timeframe -> (df, setup or None, TrendState)."""
    data = {"ticker": ticker}
    for tf, (df, s, st) in frames.items():
        if df is not None and len(df):
            data[tf] = chart_data(df, s, st, STOCK_BARS.get(tf, 200))
    folder.mkdir(parents=True, exist_ok=True)
    f = folder / f"{safe_name(ticker)}.json"
    f.write_text(json.dumps(data, separators=(",", ":")))
    return f


def safe_name(ticker: str) -> str:
    return "".join(ch if ch.isalnum() else "-" for ch in ticker)


def render(picks: pd.DataFrame, cards: dict, charts: dict, changelog: pd.DataFrame, summary: dict, out: Path, stocks: dict | None = None) -> Path:
    rows = []
    for _, p in picks.iterrows():
        r = {k: (None if pd.isna(v) else v) for k, v in p.to_dict().items()}
        r["card"] = cards.get(p["ticker"], {})
        r["chart"] = charts.get((p["ticker"], p["timeframe"]))
        rows.append(r)
    log = changelog.fillna("").sort_values("date", ascending=False, kind="stable").to_dict("records") if changelog is not None else []
    data = {"summary": summary, "picks": rows, "changelog": log, "stocks": stocks}
    blob = json.dumps(data, default=str).replace("</", "<\\/")
    page = (Path(__file__).with_name("dashboard_template.html").read_text()
            .replace("__CHART_LIB__", CHART_LIB).replace("__DATA__", blob))
    f = out / "dashboard.html"
    f.write_text(page)
    return f
