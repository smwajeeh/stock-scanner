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


def chart_data(df: pd.DataFrame, s, st, bars: int) -> dict:
    """Candles plus the levels to draw, for one pick. Indexes refer to the full df."""
    start = max(0, len(df) - bars)
    part = df.iloc[start:]
    ts = [int(pd.Timestamp(t).timestamp()) for t in part.index]

    def at(i):
        return int(pd.Timestamp(df.index[i]).timestamp()) if i is not None and i >= start else None

    marks = []
    if st.swing_high is not None:
        marks.append({"kind": "swing_high", "price": round(st.swing_high, 4), "t": at(st.swing_high_at)})
    if st.swing_low is not None:
        marks.append({"kind": "swing_low", "price": round(st.swing_low, 4), "t": at(st.swing_low_at)})
    if st.break_level is not None:
        marks.append({"kind": "break_now", "price": round(st.break_level, 4), "t": at(st.break_level_at)})
    marks.append({"kind": "level", "price": round(s.level, 4), "t": at(s.level_at)})
    marks.append({"kind": "breakout", "price": round(float(df["close"].iloc[s.breakout_at]), 4), "t": at(s.breakout_at)})
    if s.confirm_at is not None:
        marks.append({"kind": "confirm", "price": round(s.confirm_swing, 4), "t": at(s.confirm_at)})
    return {
        "candles": [[t, round(float(o), 4), round(float(h), 4), round(float(lo), 4), round(float(c), 4), int(v)]
                    for t, o, h, lo, c, v in zip(ts, part["open"], part["high"], part["low"], part["close"], part["volume"])],
        "marks": marks,
        "trend": st.trend,
    }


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
