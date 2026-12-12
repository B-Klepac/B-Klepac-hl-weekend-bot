"""Bar-by-bar backtester for the weekend shock strategy, with fees, slippage, funding and forced exit
before the weekend window closes."""
from __future__ import annotations
from dataclasses import dataclass
import numpy as np
import pandas as pd
from .strategy import ShockParams, shock_features, shock_signal
from .windows import window_id


@dataclass
class Costs:
    taker_bps: float = 4.5     # Hyperliquid base-tier perp taker fee (0.045%)
    slip_bps: float = 3.0      # assumed extra slippage per side on thin weekend books


def run_shock(df: pd.DataFrame, p: ShockParams, costs: Costs, funding: pd.Series | None = None,
              window_mode: str = "tradfi_closed", invert_window: bool = False, coin: str = "") -> pd.DataFrame:
    """Returns one row per trade. invert_window=True runs the same rules on weekday bars, as a control."""
    f = shock_features(df, p)
    bar = df.index[1] - df.index[0]
    wid = window_id(df.index, window_mode)
    if invert_window:
        # weekday control: each weekday stretch acts as its own window ending at the next weekend start
        ins = wid.notna()
        nxt_start = pd.Series(df.index, index=df.index).where(ins).bfill()
        wid = nxt_start.where(~ins)
    fund = funding.reindex(df.index, method="ffill").fillna(0.0) if funding is not None and len(funding) else pd.Series(0.0, index=df.index)

    o, h, l, c = (df[k].values for k in ("open", "high", "low", "close"))
    idx = df.index
    trades, i, n = [], 0, len(df)
    while i < n - 1:
        w_end = wid.iloc[i]
        # signal on bar i (closed at idx[i]+bar); the bar must be inside the window and close by its end
        if pd.isna(w_end) or idx[i] + bar > w_end:
            i += 1
            continue
        side = shock_signal(f.iloc[i], p)
        if side == 0:
            i += 1
            continue
        e = i + 1                                   # enter at next bar open
        if idx[e] + bar > w_end:                    # no room left in the window
            i += 1
            continue
        entry = o[e]
        sig = f["sigma"].iloc[i]
        stop_px = entry * (1 - side * p.stop_sigma * sig) if p.stop_sigma > 0 else None
        exit_px, reason, j = None, "time", e
        for j in range(e, min(e + p.hold_bars, n)):
            if stop_px is not None and ((side > 0 and l[j] <= stop_px) or (side < 0 and h[j] >= stop_px)):
                exit_px, reason = stop_px, "stop"
                break
            if j + 1 < n and idx[j + 1] + bar > w_end:  # next bar would cross the window end: flatten now
                exit_px, reason = c[j], "window_end"
                break
        if exit_px is None:
            exit_px = c[j]
        gross = side * (exit_px / entry - 1) * 1e4
        cost = 2 * (costs.taker_bps + costs.slip_bps)
        fund_bps = -side * fund.iloc[e:j + 1].sum() * 1e4  # longs pay positive funding
        trades.append(dict(coin=coin, entry_time=idx[e], exit_time=idx[j] + bar, side=side, z=f["z"].iloc[i],
                           vratio=f["vratio"].iloc[i], entry=entry, exit=exit_px, bars=j - e + 1, reason=reason,
                           gross_bps=gross, cost_bps=cost, funding_bps=fund_bps, net_bps=gross - cost + fund_bps))
        i = j + 1
    return pd.DataFrame(trades)


def summarize(tr: pd.DataFrame) -> dict:
    if tr is None or tr.empty:
        return dict(trades=0)
    x = tr["net_bps"]
    sd = x.std(ddof=1) if len(x) > 1 else np.nan
    return dict(trades=len(x), win_rate=round((x > 0).mean(), 3), avg_gross_bps=round(tr["gross_bps"].mean(), 1),
                avg_net_bps=round(x.mean(), 1), median_net_bps=round(x.median(), 1), total_net_bps=round(x.sum(), 0),
                t_stat=round(x.mean() / sd * np.sqrt(len(x)), 2) if sd and sd > 0 else np.nan,
                worst_bps=round(x.min(), 0), best_bps=round(x.max(), 0))
