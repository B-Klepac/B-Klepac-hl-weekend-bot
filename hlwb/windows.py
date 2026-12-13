"""Weekend window definitions. Everything is computed in UTC; New York local time is used only to anchor
TradFi closes/opens so daylight saving is handled automatically.

Modes
- "tradfi_closed" (default for crypto): Fri 16:00 New York -> Sun 18:00 New York
    = Fri 21:00 UTC -> Sun 23:00 UTC in northern winter (EST), Fri 20:00 -> Sun 22:00 UTC in summer (EDT)
    = Sat 08:00 -> Mon 10:00 Sydney (AEDT) in December.
- "utc_calendar": Sat 00:00 UTC -> Mon 00:00 UTC (= Sat 11:00 -> Mon 11:00 Sydney AEDT).
- "equity_closed" (HIP-3 single stocks): Fri 16:00 New York -> Mon 09:30 New York.
"""
from __future__ import annotations
from zoneinfo import ZoneInfo
import pandas as pd

NY = ZoneInfo("America/New_York")
UTC = ZoneInfo("UTC")


def _ny(ts_day: pd.Timestamp, hh: int, mm: int) -> pd.Timestamp:
    return pd.Timestamp(year=ts_day.year, month=ts_day.month, day=ts_day.day, hour=hh, minute=mm, tz=NY).tz_convert(UTC)


def weekend_windows(start: pd.Timestamp, end: pd.Timestamp, mode: str = "tradfi_closed") -> list[tuple[pd.Timestamp, pd.Timestamp]]:
    """List of (open_utc, close_utc) weekend windows overlapping [start, end]."""
    out = []
    # plain calendar dates: stepping a local midnight back 7 x 24 h across the November clock change lands on an
    # ambiguous 01:00, which pandas refuses (it would crash runs near the first weekend of November)
    days = pd.date_range(start.tz_convert(NY).date() - pd.Timedelta(days=7), end.tz_convert(NY).date() + pd.Timedelta(days=7), freq="D")
    for d in days:
        if d.weekday() != 4:  # Friday (New York date)
            continue
        if mode == "tradfi_closed":
            a, b = _ny(d, 16, 0), _ny(d + pd.Timedelta(days=2), 18, 0)
        elif mode == "equity_closed":
            a, b = _ny(d, 16, 0), _ny(d + pd.Timedelta(days=3), 9, 30)
        elif mode == "utc_calendar":
            sat = pd.Timestamp(year=d.year, month=d.month, day=d.day, tz=UTC) + pd.Timedelta(days=1)
            a, b = sat, sat + pd.Timedelta(days=2)
        else:
            raise ValueError(mode)
        if b > start and a < end:
            out.append((a, b))
    return out


def in_weekend_mask(index: pd.DatetimeIndex, mode: str = "tradfi_closed") -> pd.Series:
    """True for bars whose open time lies inside a weekend window (bar must also close inside it to be tradable)."""
    mask = pd.Series(False, index=index)
    for a, b in weekend_windows(index[0], index[-1], mode):
        mask[(index >= a) & (index < b)] = True
    return mask


def window_id(index: pd.DatetimeIndex, mode: str = "tradfi_closed") -> pd.Series:
    """Window close time for bars inside a window (used to force-flat before the window ends), else NaT."""
    wid = pd.Series(pd.NaT, index=index, dtype="datetime64[ns, UTC]")
    for a, b in weekend_windows(index[0], index[-1], mode):
        wid[(index >= a) & (index < b)] = b
    return wid
