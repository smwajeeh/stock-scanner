# Stock scanner (work in progress)

Built in stages from "Stock Scanner Build Spec". Each stage is shown working before the next starts.

| Stage | What | Status |
| --- | --- | --- |
| 1 | Universe: SPY, QQQ, IWM, DIA holdings merged, GOOGL kept / GOOG dropped, change log, last-good fallback | Working live: 2,465 tickers on 2026-11-25 |
| 2 | Wyckwolf market structure (legs, swing highs/lows, bullish/bearish) on daily and weekly | Live chart check done 2026-11-25 (AAPL, NVDA, TSLA, IWM); awaiting the owner review |
| 3 | Setups: FRESH / CONFIRMED / FAILED longs and shorts on daily and 4-hour, plus 300k-share volume filter | Rebuilt on the owner's major-swing trend rule (scanner/trend.py); full run 2026-11-26: 989 setups on 1,900 liquid stocks; awaiting the owner review of HD / MSFT |
| 4 | Relative volume on the breakout candle (scanner/volume.py) | Done 2026-11-27, in setups.csv |
| 5 | Ranking: score (volume 40, weekly agrees 30, clean break 30), max 10 picks, no weak volume (scanner/rank.py) | First run 2026-11-27, out/picks/ |
| 7 | Index names, category and fundamentals card per pick (scanner/fundamentals.py, run_fundamentals.py, out/picks/cards.html). Finnhub, picks only | Built 2026-11-27; index names, Russell 2000 sectors and 52-week range live; rest waits on FINNHUB_API_KEY |
| 6 | Dark dashboard: pick cards, interactive chart with swings and breakout on click, Fundamentals button, index change log (scanner/dashboard.py, run_dashboard.py, out/dashboard.html) | Built 2026-11-27 |
| 8 | Scheduled run after the close | Not started |

## Run
    pip install -r requirements.txt
    python -m pytest -q                     # all tests
    python run_dashboard.py                 # stage 6: out/dashboard.html from the last scan
    python run_fundamentals.py              # stage 7: cards for the last picks (run_scan.py also does this)
    python run_universe.py                  # stage 1, writes data/universe/
    export ALPACA_API_KEY_ID=... ALPACA_API_SECRET_KEY=...
    python run_structure.py AAPL NVDA IWM   # stage 2, writes charts to out/stage2/
    python run_structure.py --demo          # stage 2 on the hand-made example
    python run_scan.py                      # stage 3, full list, writes out/stage3/

## Files written by stage 1
- data/universe/master.csv: one row per ticker, `etfs` lists every fund holding it (e.g. SPY,QQQ,DIA)
- data/universe/changelog.csv: date, type (added, removed, ticker change, index change, share class dropped, download problem), detail
- data/universe/raw/*_last_good.*: last good download per fund, used if a download fails
