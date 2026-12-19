"""Price context for one market at decision time: how far it moved since the headline, before it, over the weekend and over
the last days and weeks, in numbers the price check can compare with the news. Built from Hyperliquid candles; a backtest
passes candles cut off at the decision time, so nothing after it is seen."""
from __future__ import annotations
import bisect, math
from datetime import datetime, timedelta
from headline_bot.clock import NY

HOUR_MS, DAY_MS = 3_600_000, 86_400_000
MAX_STALE_MS = DAY_MS  # a price older than this (no trades since) counts as missing


class Series:
    """Candles of one market from fine to coarse, e.g. [(5m bars, 300_000), (1h bars, 3_600_000)]. Bars that start at or
    after `until_ms` are dropped."""

    def __init__(self, layers: list[tuple[list[dict], int]], until_ms: float | None = None):
        self.layers = []
        for bars, width in layers:
            if until_ms is not None:
                bars = [b for b in bars if b["t"] < until_ms]
                if bars and bars[-1]["t"] + width > until_ms:  # bar still open at until: only its open price is known yet
                    o = bars[-1]["o"]
                    bars = bars[:-1] + [bars[-1] | {"h": o, "l": o, "c": o, "v": 0.0}]
            if bars:
                self.layers.append((bars, [b["t"] for b in bars], width))
        self.until_ms = until_ms

    def px_at(self, t_ms: float) -> float | None:
        """Price just before t from the freshest bar: the open of a bar that contains t, or the close of the last bar that
        ended before t (thin markets skip bars with no trades). None if nothing traded in the day before t."""
        best = None  # (time the price is from, price), finest layer first on ties
        for bars, starts, width in self.layers:
            i = bisect.bisect_right(starts, t_ms) - 1
            if i < 0:
                continue
            b = bars[i]
            cand = (b["t"], b["o"]) if t_ms < b["t"] + width else (b["t"] + width, b["c"])
            if t_ms - cand[0] <= MAX_STALE_MS and (best is None or cand[0] > best[0]):
                best = cand
        return best[1] if best else None

    def traded_usd(self, a_ms: float, b_ms: float) -> float | None:
        """Notional traded in [a, b), from the finest layer that reaches back to a (None if none does)."""
        for bars, starts, width in self.layers:
            if starts[0] <= a_ms:
                i, j = bisect.bisect_left(starts, a_ms), bisect.bisect_left(starts, b_ms)
                return sum(b.get("v", 0.0) * b["c"] for b in bars[i:j])
        return None

    def hourly(self, a_ms: float, b_ms: float) -> list[dict]:
        """Bars of the coarsest layer that started in [a, b)."""
        if not self.layers:
            return []
        bars, starts, _ = self.layers[-1]
        return bars[bisect.bisect_left(starts, a_ms): bisect.bisect_left(starts, b_ms)]


def pct(a: float | None, b: float | None) -> float | None:
    return (b / a - 1) * 100 if a and b else None


def price_context(s: Series, t_ref: datetime, t_now: datetime, wk_open: datetime, px_now: float | None = None,
                  daily_points: int = 15) -> dict | None:
    """Raw price changes in percent (not turned to the call's direction). None if there is no price now or at the headline."""
    ms = lambda t: t.timestamp() * 1000
    now_ms, ref_ms = ms(t_now), ms(t_ref)
    px_now = px_now or s.px_at(now_ms)
    px_ref = s.px_at(ref_ms)
    if not px_now or not px_ref:
        return None
    at = lambda delta_ms: s.px_at(now_ms - delta_ms)
    c = {"now": px_now, "at_headline": px_ref,
         "since_headline": pct(px_ref, px_now), "minutes_since_headline": round((now_ms - ref_ms) / 60_000),
         "before_headline_6h": pct(s.px_at(ref_ms - 6 * HOUR_MS), px_ref),
         "weekend": pct(s.px_at(ms(wk_open)), px_now) if t_now > wk_open else None,
         "change_24h": pct(at(DAY_MS), px_now), "change_5d": pct(at(5 * DAY_MS), px_now), "change_20d": pct(at(20 * DAY_MS), px_now)}
    bars = s.hourly(now_ms - 20 * DAY_MS, now_ms)
    if len(bars) >= 24:
        lo, hi = min(min(b["l"] for b in bars), px_now), max(max(b["h"] for b in bars), px_now)
        c |= {"low_20d": lo, "high_20d": hi, "range_pos": (px_now - lo) / (hi - lo) if hi > lo else 0.5}
    if t_now > wk_open:
        wk_ms = ms(wk_open)
        c["weekend_usd"] = s.traded_usd(wk_ms, now_ms)
        before = s.traded_usd(wk_ms - 20 * DAY_MS, wk_ms)
        c["day_usd"] = before / 20 if before else None
    pts = [at(k * DAY_MS) for k in range(20, -1, -1)]
    rets = [math.log(b / a) for a, b in zip(pts, pts[1:]) if a and b]
    if len(rets) >= 8:
        mu = sum(rets) / len(rets)
        c["daily_move"] = 100 * math.sqrt(sum((r - mu) ** 2 for r in rets) / (len(rets) - 1))
    c["daily"] = [p for p in pts[-daily_points:]]
    return c


def oriented(c: dict, side: int) -> dict:
    """The same changes in the call's direction (positive = the market moved the way the call wants)."""
    keys = ("since_headline", "before_headline_6h", "weekend", "change_24h", "change_5d", "change_20d")
    return {k: (side * c[k] if c.get(k) is not None else None) for k in keys}


def _p(x: float | None, digits: int = 1) -> str:
    return "n/a" if x is None else f"{x:+.{digits}f}%"


def _px(x: float | None) -> str:
    if x is None:
        return "n/a"
    return f"{x:,.{max(0, 4 - len(str(int(abs(x)))))}f}" if abs(x) >= 1 else f"{x:.6g}"


def describe(sym: str, desc: str, c: dict) -> list[str]:
    """Lines for the price check's prompt."""
    name = f"{sym} ({desc})" if desc else sym
    out = [f"{name}: now {_px(c['now'])}. Since the headline ({c['minutes_since_headline']} min): {_p(c['since_headline'], 2)}. "
           f"6 hours before the headline: {_p(c['before_headline_6h'])}. This weekend so far (since Fri 16:00 NY): {_p(c['weekend'])}. "
           f"Last 24 hours: {_p(c['change_24h'])}; 5 days: {_p(c['change_5d'])}; 20 days: {_p(c['change_20d'])}."]
    extra = []
    if c.get("low_20d") is not None:
        extra.append(f"20-day range {_px(c['low_20d'])} to {_px(c['high_20d'])}, now {c['range_pos']:.0%} of the way up from the low")
    if c.get("daily_move") is not None:
        extra.append(f"typical daily move {c['daily_move']:.1f}%")
    if c.get("weekend_usd") is not None and c.get("day_usd"):
        extra.append(f"traded since Fri 16:00 NY ${c['weekend_usd'] / 1e6:,.1f}M, {c['weekend_usd'] / c['day_usd']:.0%} of an average day before the weekend")
    if extra:
        out.append("  " + "; ".join(extra) + ".")
    pts = [_px(p) for p in c.get("daily", []) if p]
    if pts:
        out.append(f"  Price every 24 hours, oldest first, ending now: {', '.join(pts)}.")
    return out


def brief(sym: str, c: dict) -> str:
    """One line for a related market."""
    return (f"{sym} now {_px(c['now'])}: since the headline {_p(c['since_headline'], 2)}, weekend {_p(c['weekend'])}, "
            f"5 days {_p(c['change_5d'])}, 20 days {_p(c['change_20d'])}")


def related(sym: str, cls: str, universe: dict) -> list[str]:
    """Markets that help judge a call on sym: the other oil benchmark, the index for stocks, BTC for other coins."""
    tick = sym.split(":")[-1]
    oil = {"BRENTOIL": ["xyz:CL", "xyz:WTIOIL"], "CL": ["xyz:BRENTOIL"], "WTIOIL": ["xyz:BRENTOIL"]}
    if tick in oil:
        cands = oil[tick]
    elif tick in ("GOLD", "SILVER", "PLATINUM", "PALLADIUM", "COPPER"):
        cands = ["xyz:GOLD" if tick != "GOLD" else "xyz:SILVER"]
    elif cls == "index":
        cands = ["xyz:SP500" if tick != "SP500" else "xyz:XYZ100"]
    elif cls in ("us_stock", "us_etf", "new_or_pre_ipo"):
        cands = ["xyz:XYZ100"]
    elif cls == "crypto" and sym != "BTC":
        cands = ["BTC"]
    else:
        cands = []
    return [c for c in cands if c in universe and c != sym][:1]


def ny(t: str | datetime) -> str:
    t = datetime.fromisoformat(t) if isinstance(t, str) else t
    return f"{t.astimezone(NY):%a %H:%M} NY"


def earlier_line(e: dict, px_now: float) -> str:
    move = pct(e["price"], px_now)
    return (f"{ny(e['t'])} {e['direction'].upper()} on \"{e['title'][:110]}\" at {_px(e['price'])} "
            f"(price since then {_p(move)}{'; ' + e['outcome'] if e.get('outcome') else ''})")
