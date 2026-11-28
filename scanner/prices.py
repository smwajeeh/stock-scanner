"""Price bars from Alpaca's free market data plan.

Keys come from the environment variables ALPACA_API_KEY_ID and
ALPACA_API_SECRET_KEY. Nothing is stored in the code.

The free plan allows about 200 requests a minute. Up to 100 symbols fit in one
request, so the whole universe (~2,500 symbols) needs a few dozen requests.
Prices are adjusted for splits and spin-offs (like TradingView) so neither looks like a crash.
"""
from __future__ import annotations

import os
import time

import numpy as np
import pandas as pd
import requests

BASE = "https://data.alpaca.markets/v2/stocks/bars"


def _headers() -> dict:
    kid, sec = os.environ.get("ALPACA_API_KEY_ID"), os.environ.get("ALPACA_API_SECRET_KEY")
    if not kid or not sec:
        raise RuntimeError("Alpaca keys missing: set ALPACA_API_KEY_ID and ALPACA_API_SECRET_KEY")
    return {"APCA-API-KEY-ID": kid, "APCA-API-SECRET-KEY": sec}


def get_bars(symbols: list[str], timeframe: str = "1Day", start: str = "2024-01-01",
             end: str | None = None, feed: str = "sip") -> dict[str, pd.DataFrame]:
    """Return {symbol: DataFrame(open, high, low, close, volume)} indexed by time (US/Eastern)."""
    out: dict[str, list] = {}
    for i in range(0, len(symbols), 100):
        chunk = symbols[i:i + 100]
        token = None
        while True:
            params = {"symbols": ",".join(chunk), "timeframe": timeframe, "start": start,
                      "adjustment": "split,spin-off", "feed": feed, "limit": 10000}
            if end:
                params["end"] = end
            if token:
                params["page_token"] = token
            r = requests.get(BASE, headers=_headers(), params=params, timeout=60)
            if r.status_code == 429:
                time.sleep(5)
                continue
            if r.status_code == 403 and feed == "sip":
                # Some free accounts cannot read recent SIP data: fall back to IEX.
                return get_bars(symbols, timeframe, start, end, feed="iex")
            r.raise_for_status()
            js = r.json()
            for sym, rows in (js.get("bars") or {}).items():
                out.setdefault(sym, []).extend(rows)
            token = js.get("next_page_token")
            if not token:
                break
            # no pause needed: ~0.4 s per request stays under the 200 a minute limit; 429s are retried
    frames = {}
    for sym, rows in out.items():
        df = pd.DataFrame(rows).rename(columns={"t": "time", "o": "open", "h": "high", "l": "low",
                                                "c": "close", "v": "volume"})
        df["time"] = pd.to_datetime(df["time"], utc=True).dt.tz_convert("America/New_York")
        if timeframe == "1Day":
            df["time"] = df["time"].dt.tz_localize(None).dt.normalize()
        frames[sym] = df.set_index("time")[["open", "high", "low", "close", "volume"]].sort_index()
    return frames


def get_4h_bars(symbols: list[str], start: str) -> dict[str, pd.DataFrame]:
    """4-hour candles for the regular session only, built from 30-minute bars:
    9:30-13:30 and 13:30-16:00 New York time (the usual way charting sites draw them)."""
    raw = get_bars(symbols, "30Min", start)
    out = {}
    for sym, df in raw.items():
        t = df.index
        mins = t.hour * 60 + t.minute
        df = df[(mins >= 9 * 60 + 30) & (mins < 16 * 60)]
        if df.empty:
            continue
        t = df.index
        mins = t.hour * 60 + t.minute
        slot_start = pd.to_datetime(t.date) + pd.to_timedelta(np.where(mins < 13 * 60 + 30, 9 * 60 + 30, 13 * 60 + 30), unit="m")
        g = df.groupby(slot_start)
        out[sym] = pd.DataFrame({"open": g["open"].first(), "high": g["high"].max(), "low": g["low"].min(),
                                 "close": g["close"].last(), "volume": g["volume"].sum()})
    return out
