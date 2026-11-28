"""Stage 1: the stock universe.

Downloads the official holdings of SPY, QQQ, IWM and DIA from the fund issuers,
merges them into one master list (one row per ticker, tagged with every index
it belongs to), applies the share-class rule (keep GOOGL, drop GOOG, and the
same for any other dual-class pair), and logs additions, removals and ticker
changes against the previous list.

If a download fails or looks broken, the last good copy of that fund's list is
used instead, and the change log says so.
"""
from __future__ import annotations

import datetime as dt
import io
import json
import re
from dataclasses import dataclass
from pathlib import Path

import pandas as pd
import requests

UA = "stock-scanner/1.0"

ETFS = ["SPY", "QQQ", "IWM", "DIA"]
INDEX_NAME = {"SPY": "S&P 500", "QQQ": "Nasdaq-100", "IWM": "Russell 2000", "DIA": "Dow 30"}

URLS = {
    "SPY": "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-spy.xlsx",
    "DIA": "https://www.ssga.com/us/en/intermediary/library-content/products/fund-data/etfs/us/holdings-daily-us-en-dia.xlsx",
    "IWM": "https://www.ishares.com/us/products/239710/ishares-russell-2000-etf/latest-holdings.csv",
    "QQQ": "https://dng-api.invesco.com/cache/v1/accounts/en_US/shareclasses/QQQ/holdings/fund?idType=ticker&productType=ETF",
    "QQQ_CSV": "https://www.invesco.com/us/financial-products/etfs/holdings/main/holdings/0?audienceType=Investor&action=download&ticker=QQQ",
}

# A fund list smaller than this is treated as a broken download.
MIN_ROWS = {"SPY": 480, "QQQ": 95, "IWM": 1500, "DIA": 29}

# Explicit dual-class choices (kept ticker -> dropped tickers). The general rule
# below (keep Class A) catches pairs not listed here.
SHARE_CLASS_OVERRIDES = {"GOOGL": ["GOOG"], "FOXA": ["FOX"], "NWSA": ["NWS"]}

CLASS_WORDS = re.compile(
    r"\b(CLASS|CL|SHS|SHARES|SERIES|SER)\s*[A-Z]\b|\bINC\b|\bCORP(ORATION)?\b|\bCO\b|\bLTD\b|\bPLC\b|[.,]",
    re.I,
)


# ---------------------------------------------------------------- download ---

def _get(url: str, timeout: int = 60) -> bytes:
    r = requests.get(url, headers={"User-Agent": UA, "Accept": "application/json, text/csv, */*"}, timeout=timeout)
    r.raise_for_status()
    return r.content


def parse_ssga_xlsx(raw: bytes) -> pd.DataFrame:
    """State Street (SPY, DIA) daily holdings .xlsx: a few title rows, then a
    header row containing 'Ticker'."""
    sheet = pd.read_excel(io.BytesIO(raw), header=None, dtype=str)
    hdr = next(i for i, row in sheet.iterrows() if "Ticker" in [str(v).strip() for v in row.values])
    df = sheet.iloc[hdr + 1:].copy()
    df.columns = [str(c).strip() for c in sheet.iloc[hdr].values]
    out = pd.DataFrame({
        "ticker": df["Ticker"],
        "name": df.get("Name"),
        "cusip": df.get("Identifier"),
        "weight": pd.to_numeric(df.get("Weight"), errors="coerce"),
    })
    return out


def parse_ishares_csv(raw: bytes) -> pd.DataFrame:
    """iShares (IWM) holdings CSV: about nine lines of fund info, then a header
    line starting with 'Ticker'. Only equity rows are kept."""
    text = raw.decode("utf-8-sig", errors="replace")
    lines = text.splitlines()
    hdr = next(i for i, l in enumerate(lines) if l.startswith("Ticker,") or l.startswith('"Ticker"'))
    df = pd.read_csv(io.StringIO("\n".join(lines[hdr:])), dtype=str, on_bad_lines="skip")
    if "Asset Class" in df.columns:
        df = df[df["Asset Class"].str.strip().str.lower() == "equity"]
    return pd.DataFrame({
        "ticker": df["Ticker"],
        "name": df.get("Name"),
        "cusip": df.get("CUSIP"),
        "weight": pd.to_numeric(df.get("Weight (%)"), errors="coerce"),
    })


def parse_invesco_json(raw: bytes) -> pd.DataFrame:
    """Invesco (QQQ) holdings API. The field names have changed over time, so
    find the list of holdings and pick ticker/name/cusip columns flexibly."""
    data = json.loads(raw)

    def find_list(o):
        if isinstance(o, list) and o and isinstance(o[0], dict):
            keys = {k.lower() for k in o[0]}
            if any("ticker" in k for k in keys):
                return o
        if isinstance(o, dict):
            for v in o.values():
                got = find_list(v)
                if got:
                    return got
        if isinstance(o, list):
            for v in o:
                got = find_list(v)
                if got:
                    return got
        return None

    rows = find_list(data) or []
    df = pd.DataFrame(rows)
    cols = {c.lower(): c for c in df.columns}

    def pick(*cands):
        for c in cands:
            for lc, orig in cols.items():
                if lc == c.lower():
                    return df[orig]
        for c in cands:
            for lc, orig in cols.items():
                if c.lower() in lc:
                    return df[orig]
        return None

    return pd.DataFrame({
        "ticker": pick("ticker", "holdingTicker"),
        "name": pick("issuerName", "name", "securityName"),
        "cusip": pick("cusip"),
        "weight": pd.to_numeric(pick("percentageOfTotalNetAssets", "weight"), errors="coerce"),
    })


def parse_invesco_csv(raw: bytes) -> pd.DataFrame:
    df = pd.read_csv(io.BytesIO(raw), dtype=str)
    df.columns = [c.strip() for c in df.columns]
    return pd.DataFrame({
        "ticker": df.get("Holding Ticker"),
        "name": df.get("Name"),
        "cusip": df.get("Security Identifier"),
        "weight": pd.to_numeric(df.get("Weight"), errors="coerce"),
    })


PARSERS = {"SPY": parse_ssga_xlsx, "DIA": parse_ssga_xlsx, "IWM": parse_ishares_csv, "QQQ": parse_invesco_json}
RAW_EXT = {"SPY": "xlsx", "DIA": "xlsx", "IWM": "csv", "QQQ": "json"}


# ------------------------------------------------------------- normalising ---

NOT_A_STOCK = re.compile(r"^(-|CASH.*|USD|US DOLLAR|XTSLA|MSFUT|ESZ?\d.*|RTYZ?\d.*|NQZ?\d.*|.*FUT.*)$", re.I)


NOT_A_STOCK_NAME = re.compile(r"\bESCROW\b|PENDING DIVIDEND|\bCASH\b|\bFUTURES?\b", re.I)


def normalise_ticker(t) -> str | None:
    if t is None or (isinstance(t, float) and pd.isna(t)):
        return None
    t = str(t).strip().upper().replace("/", ".").replace(" ", ".")
    if not t or t in {"NAN", "N/A"} or NOT_A_STOCK.match(t):
        return None
    if not re.fullmatch(r"[A-Z][A-Z0-9]{0,5}(\.[A-Z])?", t):
        return None
    return t


def clean(df: pd.DataFrame) -> pd.DataFrame:
    df = df.copy()
    df["ticker"] = df["ticker"].map(normalise_ticker)
    df = df.dropna(subset=["ticker"])
    df["name"] = df["name"].fillna("").astype(str).str.strip()
    df["cusip"] = df["cusip"].fillna("").astype(str).str.strip().str.upper()
    # Placeholder lines such as escrow claims or pending dividends are not tradable stocks.
    df = df[~df["name"].str.contains(NOT_A_STOCK_NAME)]
    return df.drop_duplicates("ticker").reset_index(drop=True)


def company_key(name: str) -> str:
    return re.sub(r"\s+", " ", CLASS_WORDS.sub(" ", name.upper())).strip()


def class_letter(name: str) -> str | None:
    m = re.search(r"\b(?:CLASS|CL)\s*([A-Z])\b", name.upper())
    return m.group(1) if m else None


def apply_share_class_rule(df: pd.DataFrame) -> tuple[pd.DataFrame, list[dict]]:
    """Keep one ticker per company. Explicit overrides first (keep GOOGL, drop
    GOOG), then for any other pair with the same company name, keep Class A
    (or the alphabetically first class if none is marked A)."""
    dropped: list[dict] = []
    tickers = set(df["ticker"])
    drop = set()
    for keep, losers in SHARE_CLASS_OVERRIDES.items():
        for lose in losers:
            if lose in tickers and keep in tickers:
                drop.add(lose)
                dropped.append({"dropped": lose, "kept": keep, "why": "share-class rule (listed pair)"})
    rest = df[~df["ticker"].isin(drop)].copy()
    rest["_key"] = rest["name"].map(company_key)
    for key, grp in rest.groupby("_key"):
        if len(grp) < 2 or not key:
            continue
        letters = {r.ticker: class_letter(r.name) for r in grp.itertuples()}
        if sum(v is not None for v in letters.values()) < 2:
            continue  # same name but not marked as share classes: leave alone
        ranked = sorted(grp["ticker"], key=lambda t: (letters[t] != "A", letters[t] or "Z", t))
        for lose in ranked[1:]:
            drop.add(lose)
            dropped.append({"dropped": lose, "kept": ranked[0], "why": "share-class rule (keep Class A)"})
    return df[~df["ticker"].isin(drop)].reset_index(drop=True), dropped


# ------------------------------------------------------------------- build ---

@dataclass
class FundResult:
    etf: str
    holdings: pd.DataFrame
    source: str  # "downloaded", "last good copy (download failed: ...)", "local file"


def fetch_fund(etf: str, raw_dir: Path, local_dir: Path | None = None) -> FundResult:
    """Get one fund's holdings. Saves every good download as the 'last good'
    copy; falls back to it when a download fails or looks too small."""
    raw_dir.mkdir(parents=True, exist_ok=True)
    last_good = raw_dir / f"{etf}_last_good.{RAW_EXT[etf]}"
    parser = PARSERS[etf]
    err = None
    try:
        if local_dir is not None:
            raw = (local_dir / f"{etf}.{RAW_EXT[etf]}").read_bytes()
            source = "local file"
        else:
            try:
                raw = _get(URLS[etf])
            except Exception:
                if etf != "QQQ":
                    raise
                raw = _get(URLS["QQQ_CSV"])  # Invesco's older CSV download
                parser = parse_invesco_csv
            source = "downloaded"
        df = clean(parser(raw))
        if len(df) < MIN_ROWS[etf]:
            raise ValueError(f"only {len(df)} holdings, expected at least {MIN_ROWS[etf]}")
        if parser is PARSERS[etf]:
            last_good.write_bytes(raw)
        return FundResult(etf, df, source)
    except Exception as e:  # noqa: BLE001
        err = f"{type(e).__name__}: {e}"
    if last_good.exists():
        df = clean(PARSERS[etf](last_good.read_bytes()))
        return FundResult(etf, df, f"last good copy (download failed: {err})")
    raise RuntimeError(f"{etf}: download failed and no last good copy exists ({err})")


def merge(funds: list[FundResult]) -> tuple[pd.DataFrame, list[dict]]:
    rows: dict[str, dict] = {}
    for f in funds:
        for r in f.holdings.itertuples():
            row = rows.setdefault(r.ticker, {"ticker": r.ticker, "name": r.name, "cusip": r.cusip, "etfs": []})
            if f.etf not in row["etfs"]:
                row["etfs"].append(f.etf)
            if not row["cusip"] and r.cusip:
                row["cusip"] = r.cusip
    master = pd.DataFrame(rows.values())
    master["etfs"] = master["etfs"].map(lambda l: ",".join(e for e in ETFS if e in l))
    master, dropped = apply_share_class_rule(master)
    return master.sort_values("ticker").reset_index(drop=True), dropped


def diff(prev: pd.DataFrame | None, cur: pd.DataFrame, today: str) -> list[dict]:
    """Compare with yesterday's list. A removed ticker and an added ticker with
    the same CUSIP (or, failing that, the same company name) are reported as a
    ticker change, e.g. FB -> META, instead of a removal plus an addition."""
    log: list[dict] = []
    if prev is None or prev.empty:
        return [{"date": today, "type": "first run", "ticker": "", "old_ticker": "",
                 "etfs": "", "detail": f"{len(cur)} tickers in the starting list"}]
    p = prev.set_index("ticker")
    c = cur.set_index("ticker")
    added = [t for t in c.index if t not in p.index]
    removed = [t for t in p.index if t not in c.index]

    def match(old: str) -> str | None:
        o = p.loc[old]
        for new in added:
            n = c.loc[new]
            if o["cusip"] and o["cusip"] == n["cusip"]:
                return new
        for new in added:
            n = c.loc[new]
            if company_key(o["name"]) and company_key(o["name"]) == company_key(n["name"]):
                return new
        return None

    for old in list(removed):
        new = match(old)
        if new:
            log.append({"date": today, "type": "ticker change", "ticker": new, "old_ticker": old,
                        "etfs": c.loc[new, "etfs"], "detail": f"{old} is now {new} ({c.loc[new, 'name']})"})
            removed.remove(old)
            added.remove(new)
    for t in added:
        log.append({"date": today, "type": "added", "ticker": t, "old_ticker": "", "etfs": c.loc[t, "etfs"],
                    "detail": f"{c.loc[t, 'name']} joined {c.loc[t, 'etfs']}"})
    for t in removed:
        log.append({"date": today, "type": "removed", "ticker": t, "old_ticker": "", "etfs": p.loc[t, "etfs"],
                    "detail": f"{p.loc[t, 'name']} left {p.loc[t, 'etfs']}"})
    # Same ticker, index membership changed (e.g. moved from IWM into SPY).
    for t in c.index.intersection(p.index):
        if p.loc[t, "etfs"] != c.loc[t, "etfs"]:
            log.append({"date": today, "type": "index change", "ticker": t, "old_ticker": "",
                        "etfs": c.loc[t, "etfs"], "detail": f"was {p.loc[t, 'etfs']}, now {c.loc[t, 'etfs']}"})
    return log


def build_universe(data_dir: Path, local_dir: Path | None = None, today: str | None = None) -> dict:
    """Run stage 1 end to end. Writes:
      data/universe/master.csv      one row per ticker with its index tags
      data/universe/changelog.csv   every addition, removal and ticker change, newest last
      data/universe/run_report.json what happened on this run
    """
    today = today or dt.date.today().isoformat()
    udir = data_dir / "universe"
    udir.mkdir(parents=True, exist_ok=True)
    master_path, log_path = udir / "master.csv", udir / "changelog.csv"

    funds, notes = [], []
    for etf in ETFS:
        try:
            f = fetch_fund(etf, udir / "raw", local_dir)
            funds.append(f)
            notes.append({"etf": etf, "holdings": len(f.holdings), "source": f.source})
        except Exception as e:  # noqa: BLE001
            notes.append({"etf": etf, "holdings": 0, "source": f"FAILED: {e}"})

    report = {"date": today, "funds": notes}
    if len(funds) < len(ETFS):
        # Never publish a list with a whole index missing: keep yesterday's.
        report["result"] = "kept previous master list (a fund had no usable list)"
        (udir / "run_report.json").write_text(json.dumps(report, indent=2))
        return report

    master, dropped = merge(funds)
    prev = pd.read_csv(master_path, dtype=str, keep_default_na=False) if master_path.exists() else None
    log = diff(prev, master, today)
    for d in dropped:
        log.append({"date": today, "type": "share class dropped", "ticker": d["dropped"], "old_ticker": "",
                    "etfs": "", "detail": f"kept {d['kept']} ({d['why']})"})
    for n in notes:
        if n["source"].startswith("last good"):
            log.append({"date": today, "type": "download problem", "ticker": "", "old_ticker": "",
                        "etfs": n["etf"], "detail": n["source"]})

    master.to_csv(master_path, index=False)
    if log:
        new = pd.DataFrame(log)
        old = pd.read_csv(log_path, dtype=str, keep_default_na=False) if log_path.exists() else None
        # The share-class note repeats every day; only log it once per ticker.
        if old is not None:
            seen = set(old.loc[old["type"] == "share class dropped", "ticker"])
            new = new[~((new["type"] == "share class dropped") & new["ticker"].isin(seen))]
            new = pd.concat([old, new], ignore_index=True)
        new.to_csv(log_path, index=False)

    counts = {etf: int(master["etfs"].str.contains(etf).sum()) for etf in ETFS}
    report.update({"result": "ok", "unique_tickers": len(master), "per_index": counts,
                   "changes_today": [l for l in log if l["type"] not in ("share class dropped",)]})
    (udir / "run_report.json").write_text(json.dumps(report, indent=2))
    return report
