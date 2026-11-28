"""Stage 1 tests on small hand-made files in each issuer's format."""
import json

import pandas as pd
import pytest

from scanner import universe as U


def write_ssga(path, rows):
    title = [["SPDR fund", None, None, None, None], ["Ticker Symbol:", "X", None, None, None],
             ["Holdings:", "As of 24-Nov-2026", None, None, None], [None] * 5]
    hdr = [["Name", "Ticker", "Identifier", "SEDOL", "Weight"]]
    body = [[n, t, c, "", w] for t, n, c, w in rows]
    pd.DataFrame(title + hdr + body + [["Past performance...", None, None, None, None]]).to_excel(
        path, header=False, index=False)


def write_ishares(path, rows):
    pre = 'iShares Russell 2000 ETF\nFund Holdings as of,"Nov 24, 2026"\nInception Date,"May 22, 2000"\n\xa0\n'
    hdr = "Ticker,Name,Sector,Asset Class,Market Value,Weight (%),CUSIP\n"
    body = "".join(f'{t},"{n}",Tech,Equity,1,{w},{c}\n' for t, n, c, w in rows)
    body += '"USD","USD CASH",Cash and/or Derivatives,Cash,1,0.1,\n'
    path.write_text(pre + hdr + body)


def write_invesco(path, rows):
    data = {"holdings": [{"ticker": t, "issuerName": n, "cusip": c, "percentageOfTotalNetAssets": w}
                         for t, n, c, w in rows]}
    path.write_text(json.dumps(data))


SPY = [("AAPL", "APPLE INC", "037833100", 7), ("MSFT", "MICROSOFT CORP", "594918104", 6),
       ("GOOGL", "ALPHABET INC CL A", "02079K305", 2), ("GOOG", "ALPHABET INC CL C", "02079K107", 1.7),
       ("FB", "META PLATFORMS INC CLASS A", "30303M102", 2), ("BRK.B", "BERKSHIRE HATHAWAY INC CL B", "084670702", 1.6),
       ("FOXA", "FOX CORP CLASS A", "35137L105", 0.1), ("FOX", "FOX CORP CLASS B", "35137L204", 0.05),
       ("OLDCO", "OLD COMPANY INC", "999999999", 0.1)]
QQQ = [("AAPL", "Apple Inc", "037833100", 8), ("MSFT", "Microsoft Corp", "594918104", 8),
       ("GOOGL", "Alphabet Inc", "02079K305", 3), ("GOOG", "Alphabet Inc", "02079K107", 3),
       ("FB", "Meta Platforms Inc", "30303M102", 4)]
IWM = [("SMCO", "SMALL CO INC", "111111111", 0.3), ("TINY", "TINY CORP", "222222222", 0.2)]
DIA = [("AAPL", "APPLE INC", "037833100", 3), ("MSFT", "MICROSOFT CORP", "594918104", 7)]


@pytest.fixture
def setup(tmp_path, monkeypatch):
    monkeypatch.setattr(U, "MIN_ROWS", {"SPY": 3, "QQQ": 3, "IWM": 1, "DIA": 1})
    src = tmp_path / "src"
    src.mkdir()

    def write(spy=SPY, qqq=QQQ, iwm=IWM, dia=DIA):
        write_ssga(src / "SPY.xlsx", spy)
        write_ssga(src / "DIA.xlsx", dia)
        write_ishares(src / "IWM.csv", iwm)
        write_invesco(src / "QQQ.json", qqq)
    write()
    return tmp_path / "data", src, write


def test_merge_tags_and_share_classes(setup):
    data, src, _ = setup
    rep = U.build_universe(data, src, today="2026-11-24")
    m = pd.read_csv(data / "universe" / "master.csv", dtype=str, keep_default_na=False).set_index("ticker")
    assert "GOOG" not in m.index and "GOOGL" in m.index
    assert "FOX" not in m.index and "FOXA" in m.index
    assert m.loc["AAPL", "etfs"] == "SPY,QQQ,DIA"
    assert m.loc["GOOGL", "etfs"] == "SPY,QQQ"
    assert "BRK.B" in m.index
    assert "USD" not in m.index
    assert rep["unique_tickers"] == len(m)
    log = pd.read_csv(data / "universe" / "changelog.csv", dtype=str)
    assert set(log.loc[log.type == "share class dropped", "ticker"]) == {"GOOG", "FOX"}


def test_changelog_detects_ticker_change_add_and_remove(setup):
    data, src, write = setup
    U.build_universe(data, src, today="2026-11-24")
    # Next day: FB renamed to META (same CUSIP), OLDCO left, NEWCO joined, TINY moved from IWM to SPY.
    spy2 = [r for r in SPY if r[0] not in ("FB", "OLDCO")] + [
        ("META", "META PLATFORMS INC CLASS A", "30303M102", 2), ("NEWCO", "NEW COMPANY INC", "888888888", 0.1),
        ("TINY", "TINY CORP", "222222222", 0.05)]
    qqq2 = [r for r in QQQ if r[0] != "FB"] + [("META", "Meta Platforms Inc", "30303M102", 4)]
    iwm2 = [r for r in IWM if r[0] != "TINY"]
    write(spy=spy2, qqq=qqq2, iwm=iwm2)
    rep = U.build_universe(data, src, today="2026-11-25")
    today = {(c["type"], c["ticker"]) for c in rep["changes_today"]}
    assert ("ticker change", "META") in today
    assert ("added", "NEWCO") in today
    assert ("removed", "OLDCO") in today
    assert ("index change", "TINY") in today
    assert not any(t == "removed" and k == "FB" for t, k in today)
    log = pd.read_csv(data / "universe" / "changelog.csv", dtype=str, keep_default_na=False)
    assert (log.type == "share class dropped").sum() == 2  # not repeated on day 2


def test_failed_download_uses_last_good_list(setup):
    data, src, _ = setup
    U.build_universe(data, src, today="2026-11-24")
    (src / "IWM.csv").write_text("<html>Access denied</html>")
    rep = U.build_universe(data, src, today="2026-11-25")
    iwm = next(f for f in rep["funds"] if f["etf"] == "IWM")
    assert iwm["source"].startswith("last good copy")
    assert rep["per_index"]["IWM"] == 2
    log = pd.read_csv(data / "universe" / "changelog.csv", dtype=str, keep_default_na=False)
    assert ((log.type == "download problem") & (log.etfs == "IWM")).any()


def test_no_last_good_keeps_previous_master(setup):
    data, src, _ = setup
    (src / "DIA.xlsx").write_bytes(b"broken")
    rep = U.build_universe(data, src, today="2026-11-24")
    assert rep["result"].startswith("kept previous")
