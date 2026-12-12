"""Weekend clock. Anchored to New York time so daylight saving is automatic; returns UTC datetimes."""
from __future__ import annotations
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

NY = ZoneInfo("America/New_York")
UTC = timezone.utc


def utcnow() -> datetime:
    return datetime.now(UTC)


def _days_after_friday(weekday: int) -> int:
    return (weekday - 4) % 7  # Fri 0, Sat 1, Sun 2, Mon 3


@dataclass(frozen=True)
class Weekend:
    key: str              # Friday's New York date, e.g. "2026-12-11"
    open: datetime        # Fri 16:00 NY
    entry_close: datetime # no new trades from here
    crypto_exit: datetime
    stock_exit: datetime  # last position must be gone by here

    def phase(self, t: datetime) -> str:
        if t < self.open:
            return "pre"
        if t < self.entry_close:
            return "entry"
        if t < self.stock_exit:
            return "hold"
        return "off"


def weekend_for(t: datetime, window: dict) -> Weekend:
    """The weekend that t belongs to: the one whose Friday is the latest Friday on or before t (New York date)."""
    ny = t.astimezone(NY)
    fri = ny.date() - timedelta(days=_days_after_friday(ny.weekday()))

    def at(spec):
        wd, hh, mm = spec
        d = fri + timedelta(days=_days_after_friday(wd))
        return datetime(d.year, d.month, d.day, hh, mm, tzinfo=NY).astimezone(UTC)

    return Weekend(str(fri), at(window["open"]), at(window["entry_close"]), at(window["crypto_exit"]), at(window["stock_exit"]))


def fmt(t: datetime) -> str:
    """'2026-12-12 07:30Z (Sat 02:30 NY)'"""
    return f"{t.astimezone(UTC):%Y-%m-%d %H:%M}Z ({t.astimezone(NY):%a %H:%M} NY)"
