"""Stage 7: add index names, category and a fundamentals card to each pick.

    python run_fundamentals.py        # uses out/picks/picks.csv from the last scan

run_scan.py also calls this at the end. Writes out/picks/fundamentals.json,
adds index_names and category columns to out/picks/picks.csv, and writes
out/picks/cards.html (dark page, one card per pick).
"""
import glob
import json
import sys
from datetime import date
from pathlib import Path

import pandas as pd

from scanner.cards import render
from scanner.fundamentals import card, client, ishares_sectors


def build(picks_dir: Path = Path("out/picks"), data: Path = Path("data"), daily: dict | None = None) -> Path:
    picks = pd.read_csv(picks_dir / "picks.csv")
    if daily is None:
        files = sorted(glob.glob(str(data / "bars" / "daily_*.pkl")), key=lambda f: Path(f).stat().st_mtime)
        daily = pd.read_pickle(files[-1])
    master = pd.read_csv(data / "universe" / "master.csv", dtype=str)
    tags = dict(zip(master.ticker, master.etfs))
    sectors = ishares_sectors(data / "universe" / "raw" / "IWM_last_good.csv")
    fh = client()
    if fh is None:
        print("FINNHUB_API_KEY is not set: cards will only have index names, 52-week range and Russell 2000 sectors.")
    cards = {}
    for t in picks["ticker"]:
        print(f"  fundamentals: {t}", flush=True)
        cards[t] = card(t, tags.get(t, ""), daily[t], fh, sectors)
    picks["index_names"] = [cards[t]["indexes"] for t in picks["ticker"]]
    picks["category"] = [cards[t]["category"] for t in picks["ticker"]]
    picks.to_csv(picks_dir / "picks.csv", index=False)
    (picks_dir / "fundamentals.json").write_text(json.dumps(cards, indent=2, default=str))
    return render(picks, cards, picks_dir, str(date.today()))


if __name__ == "__main__":
    print(build(*(Path(x) for x in sys.argv[1:])))
