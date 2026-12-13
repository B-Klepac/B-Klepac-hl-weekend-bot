"""News check for the crypto shock fade: don't fade a weekend move that real news is behind.

Crypto weekend shocks usually snap back, which is what the fade bets on, but a move with real news behind it may not.
The headline bot (headline_bot/, a separate bot with its own state branch) reads weekend headlines and records every
reading in headline/decisions.jsonl: the headlines it read and its calls (market, long or short, confidence).
Before the paper trader fades a shock, it looks there for a call that

- points the same way as the shock (a long call behind a spike up, a short call behind a drop),
- is on the same coin or on BTC (news that moves the whole crypto market); calls on index perps (macro news) don't
  count, because in the backtest weekend crypto drops on war or tariff news mostly snapped back like any other,
- has at least `min_confidence` (0.60, the bar the headline bot itself trades at),
- is about a headline published no earlier than `lookback_h` hours before the shock bar opened, and
- had been read by the headline bot by the time of the decision, so a late paper run decides as an on-time run would.

If there is one, the fade is skipped. Nothing here changes what the headline bot trades.
"""
from __future__ import annotations
import json, os
from dataclasses import dataclass
import pandas as pd

ONE_DAY = pd.Timedelta(days=1)


@dataclass
class Readings:
    reads: list   # time of every reading, oldest first
    calls: list   # every call, by reading time: t, published, market, side (+1 long, -1 short), confidence, title, source, reason, model


def _utc(x) -> pd.Timestamp:
    t = pd.Timestamp(x)
    return t.tz_convert("UTC") if t.tzinfo else t.tz_localize("UTC")


def _norm(market: str) -> str:
    return str(market).strip().split(":")[-1].upper()   # "xyz:SP500" and "SP500" are the same market


def load(path: str | None, since: pd.Timestamp | None = None) -> Readings | None:
    """The headline bot's readings from `since` on. None when the file is missing: the check can't be made."""
    if not path or not os.path.exists(path):
        return None
    reads, calls = [], []
    cut = (since - ONE_DAY).strftime("%Y-%m-%dT%H:%M:%S") if since is not None else None
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            if cut and line.startswith('{"t": "') and line[7:26] < cut:
                continue                                  # each reading starts with its UTC time: skip old ones unparsed
            try:
                r = json.loads(line)
                t = _utc(r["t"])
            except (ValueError, KeyError, TypeError):
                continue                                  # a torn last line, or not a reading
            if since is not None and t < since:
                continue
            reads.append(t)
            heads = [h for h in (r.get("headlines") or []) if isinstance(h, dict)]
            by_uid = {h.get("uid"): h for h in heads}
            for a in r.get("assessments") or []:
                if not isinstance(a, dict):
                    continue
                i = a.get("id")                           # API and Gemini readings: 1-based position in the batch
                h = by_uid.get(a.get("uid")) if a.get("uid") else (heads[i - 1] if isinstance(i, int) and 0 < i <= len(heads) else None)
                h = h or {}
                try:
                    pub = min(_utc(h["published"]), _utc(h["seen"]))
                except (ValueError, KeyError, TypeError):
                    pub = t
                for c in a.get("calls") or []:
                    try:
                        calls.append({"t": t, "published": pub, "market": str(c["market"]).strip(),
                                      "side": 1 if c["direction"] == "long" else -1, "confidence": float(c["confidence"]),
                                      "title": str(h.get("title", ""))[:200], "source": str(h.get("source", ""))[:60],
                                      "reason": str(a.get("reason", ""))[:200], "model": str(r.get("model", ""))[:60]})
                    except (ValueError, KeyError, TypeError):
                        continue
    reads.sort()
    calls.sort(key=lambda c: c["t"])
    return Readings(reads, calls)


def news_behind(rd: Readings | None, coin: str, shock_side: int, bar_open: pd.Timestamp, decide_at: pd.Timestamp, cfg: dict) -> dict | None:
    """The most confident call that says real news is behind this shock, or None. shock_side: +1 spike up, -1 drop."""
    if rd is None:
        return None
    markets = {_norm(coin)} | {_norm(m) for m in cfg.get("also_markets", [])}
    start = bar_open - pd.Timedelta(hours=cfg["lookback_h"])
    best = None
    for c in rd.calls:
        if c["t"] > decide_at:
            break                                         # not read yet at decision time
        if (c["side"] == shock_side and c["confidence"] >= cfg["min_confidence"] and c["published"] >= start
                and _norm(c["market"]) in markets and (best is None or c["confidence"] > best["confidence"])):
            best = c
    return best


def last_read(rd: Readings | None, at: pd.Timestamp) -> pd.Timestamp | None:
    """When the headline bot last read headlines, as of `at`."""
    if rd is None:
        return None
    before = [t for t in rd.reads if t <= at]
    return before[-1] if before else None
