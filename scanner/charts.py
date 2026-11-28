"""Draw candles with the legs and swing points marked, to check the rules by eye."""
from __future__ import annotations

from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402
import pandas as pd  # noqa: E402

from .structure import Leg, candle_signals, structure  # noqa: E402

UP, DOWN, INK, MUTED = "#1f9d55", "#d64545", "#e6e6e6", "#8a8f98"


def draw(df: pd.DataFrame, legs: list[Leg], title: str, path: Path, show_signals: bool = True,
         setup=None, start: int = 0, state=None) -> Path:
    """Draw bars from index `start` on (legs and setup use indexes of the full df)."""
    if start:
        df = df.iloc[start:]
        legs = [Leg(**{**x.__dict__, 'start': max(x.start - start, 0), 'confirm': x.confirm - start,
                       'end': x.end - start, 'extreme_at': x.extreme_at - start})
                for x in legs if x.end >= start]
        legs = [x for x in legs if x.extreme_at >= 0]
    n = len(df)
    fig, ax = plt.subplots(figsize=(min(max(8, n * 0.22), 22), 6.5 if state is not None else 5), dpi=130)
    fig.patch.set_facecolor("#14161a")
    ax.set_facecolor("#14161a")
    sig = candle_signals(df).to_numpy()
    for i, (o, h, l, c) in enumerate(df[["open", "high", "low", "close"]].to_numpy()):
        col = UP if c > o else DOWN if c < o else MUTED
        ax.vlines(i, l, h, color=col, linewidth=1)
        ax.add_patch(plt.Rectangle((i - 0.3, min(o, c)), 0.6, max(abs(c - o), (h - l) * 0.01),
                                   facecolor=col, edgecolor=col))
        if show_signals and sig[i]:
            y = l - (df["high"].max() - df["low"].min()) * 0.03
            ax.text(i, y, sig[i], ha="center", va="top", fontsize=6, color=UP if sig[i] == "G" else DOWN)
    for leg in legs:
        col = UP if leg.direction == "up" else DOWN
        ax.axvspan(leg.start - 0.5, (leg.end - 0.5) if leg.complete else (leg.end + 0.5), color=col, alpha=0.08)
        if state is not None:
            continue  # with the trend view, only the main swings are labelled
        ax.plot(leg.extreme_at, leg.extreme, marker="v" if leg.direction == "up" else "^",
                color=col, markersize=7, zorder=5)
        txt = (leg.label or ("SH" if leg.direction == "up" else "SL")) + ("" if leg.complete else "?")
        off = 1 if leg.direction == "up" else -1
        ax.annotate(f"{txt} {leg.extreme:.2f}", (leg.extreme_at, leg.extreme),
                    xytext=(0, 10 * off), textcoords="offset points", ha="center",
                    va="bottom" if off > 0 else "top", fontsize=7, color=INK)
    if state is not None:
        for val, at, name, col in ((state.swing_high, state.swing_high_at, "swing high", UP),
                                   (state.swing_low, state.swing_low_at, "swing low", DOWN),
                                   (state.break_level, state.break_level_at, "trend breaks on a close past", "#e0b341")):
            if val is None:
                continue
            x0 = max((at or 0) - start, 0)
            ax.hlines(val, x0, n - 1, color=col, linestyle="-", linewidth=0.8, alpha=0.7)
            ax.text(x0, val, f" {name} {val:.2f}", color=col, fontsize=7, va="bottom", ha="left")
    if setup is not None:
        col = UP if setup.side == "long" else DOWN
        lv0 = max(setup.level_at - start, 0)
        ax.hlines(setup.level, lv0, n - 1, color=col, linestyle="--", linewidth=1)
        ax.text(n - 1, setup.level, f" broke {setup.level:.2f}", color=col, fontsize=7, va="bottom", ha="right")
        ax.hlines(setup.stop_swing, max(setup.stop_at - start, 0), n - 1, color=MUTED, linestyle=":", linewidth=1)
        ax.text(n - 1, setup.stop_swing, f" must hold {setup.stop_swing:.2f}", color=MUTED, fontsize=7, va="top", ha="right")
        bi = setup.breakout_at - start
        if 0 <= bi < n:
            ax.annotate("BREAKOUT", (bi, df["high"].iloc[bi] if setup.side == "long" else df["low"].iloc[bi]),
                        xytext=(0, 22 if setup.side == "long" else -22), textcoords="offset points", ha="center",
                        fontsize=7, color=col, arrowprops=dict(arrowstyle="->", color=col))
    step = max(1, n // 12)
    ax.set_xticks(range(0, n, step))
    ax.set_xticklabels([str(d.date()) if hasattr(d, "date") else str(d) for d in df.index[::step]],
                       rotation=45, ha="right", fontsize=7, color=MUTED)
    ax.tick_params(colors=MUTED, labelsize=7)
    for s in ax.spines.values():
        s.set_color("#2a2d33")
    trend_txt = state.bias() if state is not None else structure(legs)
    ax.set_title(f"{title}  ·  trend: {trend_txt}" + (f"  ·  {setup.side.upper()} {setup.status}" if setup else ""), color=INK, fontsize=10, loc="left")
    ax.set_xlim(-1, n)
    fig.tight_layout()
    path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(path, facecolor=fig.get_facecolor())
    plt.close(fig)
    return path
