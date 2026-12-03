"""Stage 3: find FRESH and CONFIRMED trend-change setups across the whole list.

    python run_scan.py                    # full universe, daily + 4-hour
    python run_scan.py AAPL NVDA          # just these tickers
    python run_scan.py --no-4h            # daily only (faster)

Writes out/stage3/setups.csv, liquidity_dropped.csv and a chart per setup.
"""
import argparse
import json
from datetime import date, timedelta
from pathlib import Path

import pandas as pd

from scanner.charts import draw
from scanner.dashboard import write_stock_chart
from scanner.prices import get_4h_bars, get_bars
from scanner.structure import find_legs, to_weekly
from scanner.trend import analyse, find_setup
from scanner.volume import relative_volume, volume_label
from scanner.rank import clean_parts, pick, score

# Liquidity filter (spec section 1). No price floor, per the owner (2026-11-26).
MIN_AVG_VOLUME = 300_000     # 50-day average shares traded per day
MIN_PRICE = 0.0
H4_DAYS = 200           # calendar days of 4-hour history
H4_CHUNK = 200

ap = argparse.ArgumentParser()
ap.add_argument("tickers", nargs="*")
ap.add_argument("--data", default="data")
ap.add_argument("--out", default="out/stage3")
ap.add_argument("--no-4h", action="store_true")
ap.add_argument("--charts", type=int, default=40, help="draw at most this many charts")
ap.add_argument("--no-stock-charts", action="store_true", help="skip the per-stock chart files the dashboard opens on click")
a = ap.parse_args()
out = Path(a.out)
out.mkdir(parents=True, exist_ok=True)

master = pd.read_csv(Path(a.data) / "universe" / "master.csv", dtype=str)
tags = dict(zip(master.ticker, master.etfs))
tickers = a.tickers or master.ticker.tolist()

today = date.today()
cache = Path(a.data) / "bars"
cache.mkdir(parents=True, exist_ok=True)


def cached(name, fetch):
    """Keep today's downloads on disk so a re-run doesn't download everything again."""
    f = cache / f"{name}_{today}_{len(tickers)}.pkl"
    if f.exists():
        return pd.read_pickle(f)
    for old in cache.glob(f"{name}_*.pkl"):
        if old.stem.rsplit("_", 2)[0] == name:
            old.unlink()
    data = fetch()
    pd.to_pickle(data, f)
    return data


print(f"Downloading daily bars for {len(tickers)} tickers ...", flush=True)
daily = cached("daily", lambda: get_bars(tickers, "1Day", str(today - timedelta(days=730))))

# ---- liquidity filter
kept, dropped = [], []
for t in tickers:
    df = daily.get(t)
    if df is None or len(df) < 60:
        dropped.append((t, "no or too little price data", None, None))
        continue
    avgv = df["volume"].iloc[-50:].mean()
    px = df["close"].iloc[-1]
    if avgv < MIN_AVG_VOLUME:
        dropped.append((t, "low volume", round(avgv), px))
    elif px < MIN_PRICE:
        dropped.append((t, "low price", round(avgv), px))
    else:
        kept.append(t)
pd.DataFrame(dropped, columns=["ticker", "reason", "avg_volume_50d", "last_close"]).to_csv(out / "liquidity_dropped.csv", index=False)
print(f"Liquidity filter: kept {len(kept)}, dropped {len(dropped)}", flush=True)

h4 = {}
if not a.no_4h:
    print("Downloading 4-hour bars ...", flush=True)
    # 4-hour history needs to reach back far enough to see the swing that started
    # the current trend. Downloaded in chunks that are saved, so a stopped run resumes.
    for i in range(0, len(kept), H4_CHUNK):
        part = kept[i:i + H4_CHUNK]
        h4.update(cached(f"4h_{i // H4_CHUNK:02d}", lambda: get_4h_bars(part, str(today - timedelta(days=H4_DAYS)))))
        print(f"  4-hour bars: {min(i + H4_CHUNK, len(kept))}/{len(kept)}", flush=True)

names = dict(zip(master.ticker, master.name))


def lvl(x):
    return round(float(x), 2) if x is not None else None


def stock_row(t, d, bias_d, bias_w, st_d, st_h4=None, liquid=True):
    """One line of the all-stocks table, so the dashboard can look up any stock, not just picks."""
    c = d["close"]
    return {"ticker": t, "name": names.get(t, ""), "indexes": tags.get(t, ""), "liquid": liquid,
            "last_close": round(float(c.iloc[-1]), 4), "change_pct": round(float(c.iloc[-1] / c.iloc[-2] - 1) * 100, 2) if len(c) > 1 else None,
            "avg_volume_50d": int(d["volume"].iloc[-50:].mean()),
            "daily_bias": bias_d, "weekly_bias": bias_w, "daily_break": lvl(st_d.break_level),
            "h4_bias": st_h4.bias() if st_h4 is not None else None, "h4_break": lvl(st_h4.break_level) if st_h4 is not None else None}


# One small chart file per stock (candles + trend lines), opened by the dashboard on click.
stock_dir = out.parent / "charts"
if not a.no_stock_charts:
    for old in stock_dir.glob("*.json"):
        old.unlink()


def save_stock_chart(t, frames):
    if not a.no_stock_charts:
        write_stock_chart(stock_dir, t, frames)


rows, charts, everyone = [], [], []
for t in kept:
    d = daily[t]
    wk = to_weekly(d)
    st_w = analyse(wk)
    bias_w = st_w.bias()
    chart_frames = {"1Week": (wk, find_setup(wk, "1Week", state=st_w), st_w)}
    legs_d = find_legs(d)
    st_d = analyse(d, legs_d)
    bias_d = st_d.bias()
    frames = [("1Day", d, legs_d)]
    if t in h4 and len(h4[t]) > 30:
        frames.append(("4Hour", h4[t], find_legs(h4[t])))
    st_h4 = None
    for tf, df, legs in frames:
        stt = st_d if tf == "1Day" else analyse(df, legs)
        if tf == "4Hour":
            st_h4 = stt
        s = find_setup(df, tf, legs, state=stt)
        chart_frames[tf] = (df, s, stt)
        if not s:
            continue
        r = {"ticker": t, "timeframe": tf, **s.dated(df.index), "last_close": round(float(d["close"].iloc[-1]), 2),
             "daily_bias": bias_d, "weekly_bias": bias_w, "indexes": tags.get(t, ""),
             "break_level_now": round(stt.break_level, 2)}
        rv = relative_volume(df, s.breakout_at, tf)
        r["rel_volume"] = round(rv, 2) if rv is not None else None
        r["volume"] = volume_label(rv)
        r.update(clean_parts(df, s))
        r["score"] = score(r)
        rows.append(r)
        charts.append((t, tf, df, legs, s, stt))
    everyone.append(stock_row(t, d, bias_d, bias_w, st_d, st_h4))
    save_stock_chart(t, {k: chart_frames[k] for k in ("1Day", "4Hour", "1Week") if k in chart_frames})

# Stocks the volume filter dropped still get a daily and weekly trend, so they can be searched.
for t, why_, _, _ in dropped:
    d = daily.get(t)
    if d is None or len(d) < 60:
        continue
    st_d = analyse(d)
    wk = to_weekly(d)
    st_w = analyse(wk)
    everyone.append(stock_row(t, d, st_d.bias(), st_w.bias(), st_d, liquid=False))
    save_stock_chart(t, {"1Day": (d, find_setup(d, "1Day", state=st_d), st_d), "1Week": (wk, find_setup(wk, "1Week", state=st_w), st_w)})
pd.DataFrame(everyone).sort_values("ticker").to_csv(out / "all_stocks.csv", index=False)

cols = ["ticker", "timeframe", "side", "status", "breakout_at", "level", "stop_swing", "confirm_at",
        "confirm_swing", "break_level_now", "rel_volume", "volume", "break_atr", "structure_atr", "score", "last_close", "daily_bias", "weekly_bias", "indexes"]
res = pd.DataFrame(rows, columns=cols + [c for c in (rows[0].keys() if rows else []) if c not in cols])[cols]
res = res.sort_values(["status", "timeframe", "ticker"]).reset_index(drop=True)
res.to_csv(out / "setups.csv", index=False)
picks = pick(res)
picks.to_csv(out / "picks.csv", index=False)
pick_dir = out.parent / "picks"
pick_dir.mkdir(parents=True, exist_ok=True)
for old in pick_dir.glob("*.png"):
    old.unlink()
by_key = {(t, tf): (df, legs, s, stt) for t, tf, df, legs, s, stt in charts}
for k, p in picks.iterrows():
    df, legs, s, stt = by_key[(p["ticker"], p["timeframe"])]
    start = max(0, len(df) - (160 if p["timeframe"] == "1Day" else 200))
    draw(df, legs, f"#{k + 1} {p['ticker']} {p['timeframe']} (score {p['score']:.0f})",
         pick_dir / f"{k + 1:02d}_{p['ticker']}_{p['timeframe']}.png", setup=s, start=start, state=stt, show_signals=False)
picks.to_csv(pick_dir / "picks.csv", index=False)
from run_fundamentals import build as build_cards
print("Fundamentals cards:", build_cards(pick_dir, Path(a.data), daily), flush=True)
print("\nTOP PICKS")
print(picks[["ticker", "timeframe", "side", "status", "breakout_at", "level", "rel_volume", "weekly_bias", "score"]].to_string())

for old in out.glob("*.png"):
    old.unlink()
for t, tf, df, legs, s, stt in charts[: a.charts]:
    start = max(0, len(df) - (160 if tf == "1Day" else 200))
    draw(df, legs, f"{t} {tf}", out / f"{t}_{tf}.png", setup=s, start=start, state=stt, show_signals=False)

summary = {
    "date": str(today), "universe": len(tickers), "after_liquidity_filter": len(kept),
    "setups": len(res),
    "by_kind": res.groupby(["timeframe", "side", "status"]).size().rename("n").reset_index().to_dict("records"),
}
(out / "summary.json").write_text(json.dumps(summary, indent=2))
from run_dashboard import build as build_dashboard
print("Dashboard:", build_dashboard(out.parent, Path(a.data), daily, h4), flush=True)
print(json.dumps(summary, indent=2))
