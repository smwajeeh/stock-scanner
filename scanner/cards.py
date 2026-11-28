"""Write the picks with their fundamentals cards as one dark HTML page (out/picks/cards.html)."""
from __future__ import annotations

import html
from pathlib import Path

import pandas as pd

CSS = """
:root{--bg:#0e1117;--card:#161b22;--line:#2a313c;--ink:#e6e6e6;--mut:#8a8f98;--up:#1f9d55;--dn:#d64545;--warn:#e3b341}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--ink);font:14px/1.45 system-ui,sans-serif;padding:16px}
h1{font-size:20px;margin:0 0 4px}.sub{color:var(--mut);margin-bottom:16px}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(min(100%,460px),1fr))}
.c{background:var(--card);border:1px solid var(--line);border-radius:10px;padding:14px}
.top{display:flex;justify-content:space-between;align-items:baseline;gap:8px;flex-wrap:wrap}
.t{font-size:20px;font-weight:700}.long{color:var(--up)}.short{color:var(--dn)}
.pill{display:inline-block;border:1px solid var(--line);border-radius:99px;padding:1px 8px;margin:2px 4px 2px 0;font-size:12px;color:var(--mut)}
.sec{border-top:1px solid var(--line);margin-top:10px;padding-top:8px}.sec b{display:block;font-size:12px;color:var(--mut);text-transform:uppercase;letter-spacing:.04em;margin-bottom:2px}
.warn{color:var(--warn)}.na{color:var(--mut);font-style:italic}img{width:100%;border-radius:6px;margin-top:10px;cursor:zoom-in}
.bar{height:6px;background:var(--line);border-radius:3px;position:relative;margin:6px 0}.bar i{position:absolute;top:-3px;width:4px;height:12px;background:var(--ink);border-radius:2px}
"""


def _money(v):
    if v is None:
        return "?"
    v = float(v)
    for unit, n in (("B", 1e9), ("M", 1e6), ("K", 1e3)):
        if abs(v) >= n:
            return f"${v / n:.1f}{unit}"
    return f"${v:,.0f}"


def _na(sec):
    return f'<span class="na">{html.escape(str(sec.get("note", "not available")))}</span>'


def render(picks: pd.DataFrame, cards: dict, out: Path, run_date: str) -> Path:
    e = html.escape
    items = []
    for k, p in picks.iterrows():
        c = cards[p["ticker"]]
        a, ins, inst, an, ea, w = c["about"], c["insiders"], c["institutions"], c["analysts"], c["earnings"], c["week52"]
        side = p["side"]
        tf = "Daily" if p["timeframe"] == "1Day" else "4-hour"
        img = f'{k + 1:02d}_{p["ticker"]}_{p["timeframe"]}.png'

        if a.get("available"):
            about = f'{e(a.get("name") or "")} &middot; {e(a.get("industry") or "")} &middot; market cap {_money((a.get("market_cap_musd") or 0) * 1e6)}'
            if a.get("website"):
                about += f' &middot; <a style="color:var(--mut)" href="{e(a["website"])}">website</a>'
        else:
            about = _na(a)

        if ins.get("available"):
            cls = "long" if ins["tag"] == "net buying" else ("short" if ins["tag"] == "net selling" else "")
            insider = f'<span class="{cls}">{e(ins["tag"])}</span> (90 days): bought {_money(ins["bought_usd"])}, sold {_money(ins["sold_usd"])}'
            for r in ins["recent"][:3]:
                insider += f'<br><span class="na">{e(r["date"] or "")} {e((r["who"] or "").title())} {r["action"]} {_money(r["value"])}</span>'
        else:
            insider = _na(ins)

        inst_h = (f'{e(inst["tag"])}: {inst["funds_adding"]} funds adding, {inst["funds_cutting"]} cutting '
                  f'(quarter {e(str(inst["quarter"]))}; lags)') if inst.get("available") else _na(inst)

        if an.get("available"):
            analyst = (f'Strong buy {an["strong_buy"]} &middot; Buy {an["buy"]} &middot; Hold {an["hold"]} &middot; '
                       f'Sell {an["sell"]} &middot; Strong sell {an["strong_sell"]}')
        else:
            analyst = _na(an)
        if an.get("target_mean"):
            analyst += f'<br>Average target ${an["target_mean"]:.2f} (range {an["target_low"]}-{an["target_high"]})'
        elif an.get("target_note") and an.get("available"):
            analyst += f'<br><span class="na">{e(an["target_note"])}</span>'

        if ea.get("available"):
            qs = " &middot; ".join(f'{e(q["period"][:7])} <span class="{"long" if q["result"] == "beat" else "short" if q["result"] == "miss" else ""}">{e(q["result"] or "?")}</span>'
                                   for q in ea["last_quarters"]) or "no history"
            earn = qs + f'<br>Next report: {e(ea.get("next_date") or "not announced")}'
            if ea.get("warning"):
                earn += f'<br><span class="warn">&#9888; {e(ea["warning"])}</span>'
        else:
            earn = _na(ea)

        pos = w["position_pct"]
        wk = (f'Low ${w["low"]} &middot; High ${w["high"]} &middot; now ${w["price"]} '
              f'({pos}% of the way up)<div class="bar"><i style="left:calc({pos or 0}% - 2px)"></i></div>')

        items.append(f"""
<div class="c"><div class="top"><span class="t">#{k + 1} {e(p["ticker"])}</span>
<span class="{side}"><b>{side.upper()}</b> &middot; {e(p["status"])} &middot; {tf}</span></div>
<div>{"".join(f'<span class="pill">{e(x.strip())}</span>' for x in c["indexes"].split(","))}<span class="pill">{e(c["category"])}</span></div>
<div style="margin-top:6px">Break {e(str(p["breakout_at"]))} at {p["level"]} &middot; volume {p["rel_volume"]}x ({e(str(p["volume"]))}) &middot;
daily {e(str(p["daily_bias"]))}, weekly {e(str(p["weekly_bias"]))} &middot; score {p["score"]:.0f}</div>
<a href="{img}"><img src="{img}" alt="{e(p['ticker'])} chart"></a>
<div class="sec"><b>About</b>{about}</div>
<div class="sec"><b>Insiders</b>{insider}</div>
<div class="sec"><b>Institutions (13F)</b>{inst_h}</div>
<div class="sec"><b>Analysts</b>{analyst}</div>
<div class="sec"><b>Earnings</b>{earn}</div>
<div class="sec"><b>52 weeks</b>{wk}</div></div>""")
    page = (f'<!doctype html><html><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f'<title>Scanner picks</title><style>{CSS}</style></head><body><h1>Scanner picks</h1>'
            f'<div class="sub">Run {e(run_date)} &middot; {len(picks)} picks</div><div class="grid">{"".join(items)}</div></body></html>')
    f = out / "cards.html"
    f.write_text(page)
    return f
