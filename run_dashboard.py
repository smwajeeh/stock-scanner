"""Stage 6: build the dashboard (out/dashboard.html) from the last scan's saved results.

    python run_dashboard.py

run_scan.py also does this at the end of each scan.
"""
import glob
import json
from pathlib import Path

import pandas as pd

from scanner.dashboard import chart_data, render
from scanner.trend import analyse, find_setup

BARS = {"1Day": 160, "4Hour": 200}


def build(out: Path = Path("out"), data: Path = Path("data"), daily: dict | None = None, h4: dict | None = None) -> Path:
    picks = pd.read_csv(out / "picks" / "picks.csv")
    fj = out / "picks" / "fundamentals.json"
    cards = json.loads(fj.read_text()) if fj.exists() else {}
    newest = lambda pat: sorted(glob.glob(str(data / "bars" / pat)), key=lambda f: Path(f).stat().st_mtime)
    if daily is None:
        daily = pd.read_pickle(newest("daily_*.pkl")[-1])
    if h4 is None and (picks["timeframe"] == "4Hour").any():
        h4 = {}
        for f in newest("4h_*.pkl"):
            h4.update(pd.read_pickle(f))
    charts = {}
    for _, p in picks.iterrows():
        df = daily[p["ticker"]] if p["timeframe"] == "1Day" else h4[p["ticker"]]
        st = analyse(df)
        s = find_setup(df, p["timeframe"], state=st)
        if s is not None:
            charts[(p["ticker"], p["timeframe"])] = chart_data(df, s, st, BARS[p["timeframe"]])
    cl = data / "universe" / "changelog.csv"
    changelog = pd.read_csv(cl, dtype=str) if cl.exists() else None
    sj = out / "stage3" / "summary.json"
    summary = json.loads(sj.read_text()) if sj.exists() else {}
    return render(picks, cards, charts, changelog, summary, out, stocks=all_stocks(out))


def all_stocks(out: Path) -> dict | None:
    """Every scanned stock with its trends and any setup, packed as columns + rows to keep the page small."""
    f = out / "stage3" / "all_stocks.csv"
    if not f.exists():
        return None
    df = pd.read_csv(f, dtype={"ticker": str})
    sf = out / "stage3" / "setups.csv"
    if sf.exists():
        su = pd.read_csv(sf)
        su = su.assign(setup=su["timeframe"].map({"1Day": "D", "4Hour": "4H"}) + ":" + su["side"] + ":" + su["status"] + ":" + su["score"].round().astype(int).astype(str))
        df = df.merge(su.groupby("ticker")["setup"].agg("|".join).reset_index(), on="ticker", how="left")
    cols = ["ticker", "name", "indexes", "liquid", "last_close", "change_pct", "avg_volume_50d", "daily_bias", "weekly_bias",
            "daily_break", "h4_bias", "h4_break", "setup"]
    df = df.reindex(columns=cols)
    df = df.astype(object).where(pd.notna(df), None)
    return {"cols": cols, "rows": df.values.tolist()}


if __name__ == "__main__":
    print(build())
