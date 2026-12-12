"""WeekendLag (HIP-3 single-stock perps, e.g. xyz:NVDA).

Over the weekend these perps price off Hyperliquid's own book. Research (results/hip3_*.txt) found that
the move from Friday's 16:00 NY close to late Sunday NY keeps going in the same direction into Monday's
cash open, and that the same rule on weekdays shows nothing. So: late Sunday, if a stock perp has moved
at least `min_move_bps` since Friday close, go with the move and exit after Monday's open.
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
from zoneinfo import ZoneInfo
import numpy as np
import pandas as pd

NY = ZoneInfo("America/New_York")


@dataclass
class LagParams:
    min_move_bps: float = 100.0
    entry_ny: tuple = (6, 22, 0)    # (weekday Mon=0..Sun=6, hour, minute) New York: Sunday 22:00
    exit_ny: tuple = (0, 11, 0)     # Monday 11:00 New York (90 min after cash open)
    stop_bps: float = 400.0         # hard stop vs entry (0 = none)

    def dict(self):
        return asdict(self)


def friday_close_utc(t_utc: pd.Timestamp) -> pd.Timestamp:
    """Most recent Friday 16:00 New York at or before t."""
    ny = t_utc.tz_convert(NY)
    d = ny.normalize() - pd.Timedelta(days=(ny.weekday() - 4) % 7)
    f = pd.Timestamp(d.year, d.month, d.day, 16, tz=NY)
    if f > ny:
        f -= pd.Timedelta(days=7)
    return f.tz_convert("UTC")


def schedule(friday_ny_date, p: LagParams) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """(friday_close, entry, exit) in UTC for the weekend that starts on the given Friday (NY date)."""
    fd = pd.Timestamp(friday_ny_date)
    def at(spec):
        wd, hh, mm = spec
        d = fd + pd.Timedelta(days=(wd - 4) % 7)
        return pd.Timestamp(d.year, d.month, d.day, hh, mm, tz=NY).tz_convert("UTC")
    return at((4, 16, 0)), at(p.entry_ny), at(p.exit_ny)


def lag_signal(px_friday: float, px_now: float, p: LagParams) -> tuple[int, float]:
    move = (px_now / px_friday - 1) * 1e4
    if abs(move) < p.min_move_bps:
        return 0, move
    return int(np.sign(move)), move


def backtest_lag(df: pd.DataFrame, p: LagParams, cost_bps_round_trip: float, coin: str = "") -> pd.DataFrame:
    """df: 1h candles (index = bar open, UTC). Uses close of the last bar finished at each timestamp."""
    bar = pd.Timedelta(hours=1)
    closes = df["close"]
    ends = df.index + bar

    def px(t):
        k = ends.searchsorted(t, side="right") - 1
        return closes.iloc[k] if k >= 0 and t - ends[k] < pd.Timedelta(hours=3) else np.nan

    out = []
    for d in pd.date_range(df.index[0].tz_convert(NY).date(), df.index[-1].tz_convert(NY).date()):
        if d.weekday() != 4:
            continue
        f, e, x = schedule(d, p)
        if x > ends[-1] or f < df.index[0]:
            continue
        pf, pe = px(f), px(e)
        if np.isnan(pf) or np.isnan(pe):
            continue
        side, move = lag_signal(pf, pe, p)
        if side == 0:
            continue
        seg = df[(df.index >= e) & (ends <= x)]
        exit_px, reason = px(x), "time"
        if p.stop_bps > 0 and len(seg):
            stop = pe * (1 - side * p.stop_bps / 1e4)
            hit = seg[(seg.low <= stop)] if side > 0 else seg[(seg.high >= stop)]
            if len(hit):
                exit_px, reason = stop, "stop"
        gross = side * (exit_px / pe - 1) * 1e4
        out.append(dict(coin=coin, friday=d.date(), entry_time=e, exit_time=x, side=side, weekend_move_bps=move,
                        entry=pe, exit=exit_px, reason=reason, gross_bps=gross, net_bps=gross - cost_bps_round_trip))
    return pd.DataFrame(out)
