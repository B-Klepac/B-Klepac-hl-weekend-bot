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
    entry_ny: tuple = (6, 22, 0)    # (weekday Mon=0..Sun=6, hour, minute) in `tz`: Sunday 22:00
    exit_ny: tuple = (0, 11, 0)     # Monday 11:00 in `tz` (90 min after the US cash open)
    stop_bps: float = 400.0         # hard stop vs entry (0 = none)
    mode: str = "follow"            # "follow" the weekend move, or "fade" it
    tz: str = "America/New_York"    # home-market time zone the times above are in
    fri_close: tuple = (16, 0)      # home-market Friday close (reference price for the weekend move)

    def dict(self):
        return asdict(self)


def friday_close_utc(t_utc: pd.Timestamp, p: "LagParams | None" = None) -> pd.Timestamp:
    """Most recent home-market Friday close at or before t (default: Friday 16:00 New York)."""
    tz = ZoneInfo(p.tz) if p else NY
    hh, mm = p.fri_close if p else (16, 0)
    loc = t_utc.tz_convert(tz)
    d = loc.normalize() - pd.Timedelta(days=(loc.weekday() - 4) % 7)
    f = pd.Timestamp(d.year, d.month, d.day, hh, mm, tz=tz)
    if f > loc:
        f -= pd.Timedelta(days=7)
    return f.tz_convert("UTC")


def schedule(friday_local_date, p: LagParams) -> tuple[pd.Timestamp, pd.Timestamp, pd.Timestamp]:
    """(friday_close, entry, exit) in UTC for the weekend starting on the given Friday (home-market date)."""
    fd = pd.Timestamp(friday_local_date)
    tz = ZoneInfo(p.tz)
    def at(spec):
        wd, hh, mm = spec
        d = fd + pd.Timedelta(days=(wd - 4) % 7)
        return pd.Timestamp(d.year, d.month, d.day, hh, mm, tz=tz).tz_convert("UTC")
    return at((4, *p.fri_close)), at(p.entry_ny), at(p.exit_ny)


def lag_signal(px_friday: float, px_now: float, p: LagParams) -> tuple[int, float]:
    move = (px_now / px_friday - 1) * 1e4
    if abs(move) < p.min_move_bps:
        return 0, move
    return int(np.sign(move)) * (-1 if p.mode == "fade" else 1), move


def trade_events(df: pd.DataFrame, events, min_move_bps: float, stop_bps: float, cost_bps_round_trip: float,
                 coin: str = "", direction: int = 1) -> pd.DataFrame:
    """Generic "follow the move" trades. events: iterable of (label, ref_time, entry_time, exit_time) in UTC.
    Signal = move from the reference close to the entry time; trade it from entry to exit (or stop).
    Prices are the close of the last 1h bar finished at each time (index = bar open, UTC)."""
    bar = pd.Timedelta(hours=1)
    closes = df["close"]
    ends = df.index + bar

    def px(t):
        k = ends.searchsorted(t, side="right") - 1
        return closes.iloc[k] if k >= 0 and t - ends[k] < pd.Timedelta(hours=3) else np.nan

    out = []
    for label, f, e, x in events:
        if x > ends[-1] or f < df.index[0]:
            continue
        pf, pe = px(f), px(e)
        if np.isnan(pf) or np.isnan(pe):
            continue
        move = (pe / pf - 1) * 1e4
        if abs(move) < min_move_bps:
            continue
        side = int(np.sign(move)) * direction
        seg = df[(df.index >= e) & (ends <= x)]
        exit_px, reason = px(x), "time"
        if np.isnan(exit_px):
            continue
        if stop_bps > 0 and len(seg):
            stop = pe * (1 - side * stop_bps / 1e4)
            hit = seg[(seg.low <= stop)] if side > 0 else seg[(seg.high >= stop)]
            if len(hit):
                exit_px, reason = stop, "stop"
        gross = side * (exit_px / pe - 1) * 1e4
        out.append(dict(coin=coin, friday=label, entry_time=e, exit_time=x, side=side, weekend_move_bps=move,
                        entry=pe, exit=exit_px, reason=reason, gross_bps=gross, net_bps=gross - cost_bps_round_trip))
    return pd.DataFrame(out)


def weekend_events(df: pd.DataFrame, p: LagParams):
    tz = ZoneInfo(p.tz)
    for d in pd.date_range(df.index[0].tz_convert(tz).date(), df.index[-1].tz_convert(tz).date()):
        if d.weekday() == 4:
            f, e, x = schedule(d, p)
            yield d.date(), f, e, x


def backtest_lag(df: pd.DataFrame, p: LagParams, cost_bps_round_trip: float, coin: str = "") -> pd.DataFrame:
    """df: 1h candles (index = bar open, UTC). One potential trade per weekend."""
    return trade_events(df, weekend_events(df, p), p.min_move_bps, p.stop_bps, cost_bps_round_trip, coin,
                        direction=-1 if p.mode == "fade" else 1)


def params_for(market: str, lead_h: float = 11.5, lag_h: float = 1.5, min_move_bps: float = 100.0,
               stop_bps: float = 400.0, mode: str = "follow", ref: tuple | None = None) -> LagParams:
    """LagParams for a home market (see hlwb.universe.MARKETS): reference = Friday close (or `ref`, a local
    Friday (hour, minute)), entry = Monday open minus lead_h hours, exit = Monday open plus lag_h hours, all in the
    market's local time."""
    from .universe import MARKETS
    m = MARKETS[market]
    oh, om = m["open"]

    def rel(hours):
        mins = oh * 60 + om + int(round(hours * 60))
        wd = 0
        while mins < 0:
            mins += 1440; wd = (wd - 1) % 7
        while mins >= 1440:
            mins -= 1440; wd = (wd + 1) % 7
        return (wd, mins // 60, mins % 60)
    return LagParams(min_move_bps=min_move_bps, entry_ny=rel(-lead_h), exit_ny=rel(lag_h), stop_bps=stop_bps, mode=mode,
                     tz=m["tz"], fri_close=tuple(ref) if ref else m["close"])
