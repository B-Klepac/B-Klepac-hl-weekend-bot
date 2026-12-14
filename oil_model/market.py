"""Brent price context for the sheet and the judge, from Hyperliquid's hourly candles of xyz:BRENTOIL (the perp follows ICE
Brent futures and trades through the weekend). Point in time: only bars that closed before the moment asked about."""
from __future__ import annotations
import bisect, json, os, statistics
from datetime import datetime, timedelta, timezone

UTC = timezone.utc
HOUR_MS = 3_600_000
PRE_CRISIS = ("2026-02-27", 72.48)   # Brent's last close before the US-Israeli strikes on Iran began (Feb 28, 2026)


class Series:
    """Hourly closes by bar end time."""

    def __init__(self, candles: list[dict]):
        rows = sorted(candles, key=lambda r: r["t"])
        self.end = [int(r["t"]) + HOUR_MS for r in rows]   # bar close time (ms)
        self.close = [float(r["c"]) for r in rows]
        self.open_t = [int(r["t"]) for r in rows]
        self.open = [float(r["o"]) for r in rows]
        self.high = [float(r["h"]) for r in rows]
        self.low = [float(r["l"]) for r in rows]

    @staticmethod
    def ms(t: datetime) -> int:
        return int(t.timestamp() * 1000)

    def last_before(self, t: datetime) -> float | None:
        """Close of the last bar that ended at or before t."""
        i = bisect.bisect_right(self.end, self.ms(t)) - 1
        return self.close[i] if i >= 0 else None

    def entry_at(self, t: datetime) -> tuple[datetime, float] | None:
        """Open of the first bar that starts at or after t (how a bot acting at t gets filled, at hourly resolution)."""
        i = bisect.bisect_left(self.open_t, self.ms(t))
        return (datetime.fromtimestamp(self.open_t[i] / 1000, UTC), self.open[i]) if i < len(self.open_t) else None

    def range_between(self, a: datetime, b: datetime) -> tuple[float, float] | None:
        i, j = bisect.bisect_left(self.open_t, self.ms(a)), bisect.bisect_right(self.end, self.ms(b))
        if j <= i:
            return None
        return min(self.low[i:j]), max(self.high[i:j])

    @property
    def first(self) -> datetime:
        return datetime.fromtimestamp(self.open_t[0] / 1000, UTC)


def load_candles(path: str) -> dict[str, list[dict]]:
    return json.load(open(path)) if os.path.exists(path) else {}


def fetch_candles(path: str, coins=("xyz:BRENTOIL", "xyz:CL")) -> dict[str, list[dict]]:
    """Hourly candles (the API keeps the last 5000, about 208 days), merged into the cache at path."""
    from headline_bot.hl import HL
    import time
    hl, cache = HL(), load_candles(path)
    for c in coins:
        got = hl.candles(c, "1h", int((time.time() - 5000 * 3600) * 1000))
        merged = {r["t"]: r for r in cache.get(c, [])} | {r["t"]: r for r in got}
        cache[c] = [merged[k] for k in sorted(merged)]
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    json.dump(cache, open(path, "w"))
    return cache


def typical_move(s: Series, t: datetime) -> float | None:
    """Mean absolute day-on-day change over the 28 days before t (a fraction)."""
    daily = [s.last_before(t - timedelta(days=k)) for k in range(0, 29)]
    moves = [abs(daily[k] / daily[k + 1] - 1) for k in range(28) if daily[k] and daily[k + 1]]
    return statistics.mean(moves) if moves else None


def pct(a: float | None, b: float | None) -> str:
    return "n/a" if not a or not b else f"{(a / b - 1) * 100:+.1f}%"


def context(s: Series, t: datetime, days_shown: int = 15) -> str:
    """The price block shown to the model at time t."""
    p = s.last_before(t)
    if p is None:
        return "Brent price: no data yet."
    daily = [s.last_before(t - timedelta(days=k)) for k in range(0, 29)]
    moves = [abs(daily[k] / daily[k + 1] - 1) * 100 for k in range(28) if daily[k] and daily[k + 1]]
    rng = s.range_between(t - timedelta(days=28), t)
    lines = [f"Brent crude (Hyperliquid perp that follows ICE Brent futures), {t:%a %Y-%m-%d %H:%M} UTC: ${p:.2f}.",
             f"Change: 1 day {pct(p, daily[1])}, 7 days {pct(p, daily[7])}, 28 days {pct(p, daily[28])}."]
    if rng:
        lo, hi = rng
        lines.append(f"28-day range ${lo:.2f} to ${hi:.2f}; now {100 * (p - lo) / (hi - lo) if hi > lo else 50:.0f}% of the way up.")
    if moves:
        lines.append(f"Typical daily move over 28 days: {statistics.mean(moves):.1f}%.")
    lines.append(f"Before the crisis (close {PRE_CRISIS[0]}): ${PRE_CRISIS[1]:.2f}; now {pct(p, PRE_CRISIS[1])} from there.")
    closes = [(t - timedelta(days=k), daily[k]) for k in range(days_shown - 1, -1, -1) if daily[k]]
    lines.append("Daily prices (same time of day): " + ", ".join(f"{d:%b %d} {v:.2f}" for d, v in closes))
    return "\n".join(lines)
