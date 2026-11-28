"""Stage 7: index names, category and a fundamentals card for each pick (spec section 7).

Only the daily picks (at most 10) are looked up, to stay inside Finnhub's free limits
(60 calls a minute). Needs the env var FINNHUB_API_KEY; without it the card still
shows what we can work out ourselves (index names, 52-week range from the price bars,
sector for Russell 2000 names from the iShares file) and says the rest is waiting on the key.

Card sections:
  About        company name, industry, market cap, website          (Finnhub profile)
  Insiders     executive buys/sells in the last 90 days + net tag    (Finnhub insider transactions)
  Institutions 13F fund buying/selling - quarterly, so it lags        (Finnhub; may need a paid plan)
  Analysts     strong buy/buy/hold/sell/strong sell + price target   (Finnhub; target may need a paid plan)
  Earnings     last 4 quarters beat/miss + next date, warning if soon (Finnhub)
  52 weeks     high, low and where the price sits in that range      (our own daily bars)
"""
from __future__ import annotations

import io
import os
import time
from datetime import date, timedelta
from pathlib import Path

import pandas as pd
import requests

from .universe import INDEX_NAME

API = "https://finnhub.io/api/v1"
EARNINGS_SOON_DAYS = 14      # warn when the next earnings report is this close
INSIDER_DAYS = 90
PAUSE = 1.1                  # seconds between calls: stays under 60 calls a minute


def index_names(tags: str) -> str:
    return ", ".join(INDEX_NAME.get(t, t) for t in str(tags or "").split(",") if t)


def ishares_sectors(raw_csv: Path) -> dict:
    """Sector per ticker from the saved Russell 2000 (IWM) holdings file."""
    if not raw_csv.exists():
        return {}
    lines = raw_csv.read_text(encoding="utf-8-sig", errors="replace").splitlines()
    hdr = next((i for i, l in enumerate(lines) if l.startswith(("Ticker,", '"Ticker"'))), None)
    if hdr is None:
        return {}
    df = pd.read_csv(io.StringIO("\n".join(lines[hdr:])), dtype=str, on_bad_lines="skip")
    if "Sector" not in df.columns:
        return {}
    return {str(t).strip(): str(s).strip() for t, s in zip(df["Ticker"], df["Sector"]) if isinstance(s, str) and s.strip() not in ("", "-")}


def week52(daily: pd.DataFrame) -> dict:
    last = daily.iloc[-252:]
    hi, lo, px = float(last["high"].max()), float(last["low"].min()), float(daily["close"].iloc[-1])
    pos = (px - lo) / (hi - lo) * 100 if hi > lo else None
    return {"high": round(hi, 2), "high_date": str(last["high"].idxmax().date()),
            "low": round(lo, 2), "low_date": str(last["low"].idxmin().date()),
            "price": round(px, 2), "position_pct": round(pos) if pos is not None else None}


class Finnhub:
    def __init__(self, key: str):
        self.key = key
        self.s = requests.Session()
        self._last = 0.0

    def get(self, path: str, **params):
        """Returns the JSON, or the string 'paid plan' / 'error ...' when it is not available."""
        wait = PAUSE - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(3):
            self._last = time.time()
            r = self.s.get(f"{API}{path}", params={**params, "token": self.key}, timeout=30)
            if r.status_code == 429:
                time.sleep(5 * (attempt + 1))
                continue
            if r.status_code in (401, 403):
                return "paid plan" if "access" in r.text.lower() or r.status_code == 403 else "bad key"
            if not r.ok:
                return f"error {r.status_code}"
            try:
                return r.json()
            except ValueError:
                return "error bad reply"
        return "error rate limit"


def _ok(x):
    return not isinstance(x, str)


def insiders(fh: Finnhub, t: str, today: date) -> dict:
    d = fh.get("/stock/insider-transactions", symbol=t, **{"from": str(today - timedelta(days=INSIDER_DAYS)), "to": str(today)})
    if not _ok(d):
        return {"available": False, "note": d}
    rows = []
    for x in d.get("data") or []:
        code = x.get("transactionCode")
        if code not in ("P", "S"):      # P = open-market buy, S = open-market sale (grants/options ignored)
            continue
        sh = abs(x.get("change") or 0)
        px = x.get("transactionPrice") or 0
        rows.append({"date": x.get("transactionDate"), "who": x.get("name"), "action": "buy" if code == "P" else "sell",
                     "shares": sh, "value": round(sh * px)})
    buys = sum(r["value"] for r in rows if r["action"] == "buy")
    sells = sum(r["value"] for r in rows if r["action"] == "sell")
    tag = "net buying" if buys > sells else ("net selling" if sells > buys else "no open-market trades")
    rows.sort(key=lambda r: r["date"] or "", reverse=True)
    return {"available": True, "tag": tag, "bought_usd": buys, "sold_usd": sells, "recent": rows[:5]}


def institutions(fh: Finnhub, t: str) -> dict:
    d = fh.get("/institutional/ownership", symbol=t, cusip="", **{"from": str(date.today() - timedelta(days=200)), "to": str(date.today())})
    if not _ok(d):
        return {"available": False, "note": "13F fund data is not on Finnhub's free plan" if d == "paid plan" else d}
    q = d.get("data") or []
    if len(q) < 1:
        return {"available": False, "note": "no 13F data"}
    latest = q[0]
    holders = latest.get("ownership") or []
    adding = sum(1 for h in holders if (h.get("change") or 0) > 0)
    cutting = sum(1 for h in holders if (h.get("change") or 0) < 0)
    return {"available": True, "quarter": latest.get("reportDate"), "funds_adding": adding, "funds_cutting": cutting,
            "tag": "funds buying" if adding > cutting else ("funds selling" if cutting > adding else "flat"),
            "note": "13F filings are quarterly, so this lags by up to 3 months"}


def analysts(fh: Finnhub, t: str) -> dict:
    out = {"available": False}
    d = fh.get("/stock/recommendation", symbol=t)
    if _ok(d) and d:
        r = d[0]
        out = {"available": True, "period": r.get("period"), "strong_buy": r.get("strongBuy", 0), "buy": r.get("buy", 0),
               "hold": r.get("hold", 0), "sell": r.get("sell", 0), "strong_sell": r.get("strongSell", 0)}
    elif not _ok(d):
        out["note"] = d
    else:
        out["note"] = "no analyst coverage"
    p = fh.get("/stock/price-target", symbol=t)
    if _ok(p) and p.get("targetMean"):
        out.update(target_mean=p.get("targetMean"), target_high=p.get("targetHigh"), target_low=p.get("targetLow"))
    else:
        out["target_note"] = "price target is not on Finnhub's free plan" if p == "paid plan" else "no price target"
    return out


def earnings(fh: Finnhub, t: str, today: date) -> dict:
    out = {"available": False}
    d = fh.get("/stock/earnings", symbol=t)
    if _ok(d):
        qs = []
        for q in d[:4]:
            a, e = q.get("actual"), q.get("estimate")
            res = None if a is None or e is None else ("beat" if a > e else ("miss" if a < e else "in line"))
            qs.append({"period": q.get("period"), "eps": a, "estimate": e, "result": res,
                       "surprise_pct": round(q["surprisePercent"], 1) if q.get("surprisePercent") is not None else None})
        out = {"available": True, "last_quarters": qs}
    else:
        out["note"] = d
    c = fh.get("/calendar/earnings", symbol=t, **{"from": str(today), "to": str(today + timedelta(days=120))})
    nxt = None
    if _ok(c):
        dates = sorted(x.get("date") for x in c.get("earningsCalendar") or [] if x.get("date"))
        nxt = dates[0] if dates else None
    out["next_date"] = nxt
    if nxt:
        days = (date.fromisoformat(nxt) - today).days
        out["days_to_next"] = days
        out["warning"] = f"Earnings in {days} days - price can jump either way" if days <= EARNINGS_SOON_DAYS else None
    return out


def card(t: str, tags: str, daily: pd.DataFrame, fh: Finnhub | None, sectors: dict, today: date | None = None) -> dict:
    today = today or date.today()
    c = {"ticker": t, "indexes": index_names(tags), "week52": week52(daily)}
    about = {"available": False}
    if fh:
        p = fh.get("/stock/profile2", symbol=t)
        if _ok(p) and p:
            about = {"available": True, "name": p.get("name"), "industry": p.get("finnhubIndustry"),
                     "market_cap_musd": p.get("marketCapitalization"), "exchange": p.get("exchange"),
                     "website": p.get("weburl"), "ipo": p.get("ipo"), "country": p.get("country")}
        c.update(about=about, insiders=insiders(fh, t, today), institutions=institutions(fh, t),
                 analysts=analysts(fh, t), earnings=earnings(fh, t, today))
    else:
        missing = {"available": False, "note": "waiting on the Finnhub key"}
        c.update(about=about | {"note": "waiting on the Finnhub key"}, insiders=missing, institutions=missing,
                 analysts=missing, earnings=missing)
    c["category"] = about.get("industry") or sectors.get(t) or "unknown"
    return c


def client() -> Finnhub | None:
    k = os.environ.get("FINNHUB_API_KEY", "").strip()
    return Finnhub(k) if k else None
