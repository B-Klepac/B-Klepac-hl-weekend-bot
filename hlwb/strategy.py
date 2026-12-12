"""Signal logic shared by the backtester and the paper trader, so both trade exactly the same rules.

WeekendShock (crypto perps): during the weekend window, a closed 1h bar whose return is a large multiple
of recent volatility (and on above-normal volume) is treated as an "event". mode="follow" bets the thin
weekend market under-reacts (trend continues); mode="fade" bets it over-reacts (snaps back).
"""
from __future__ import annotations
from dataclasses import dataclass, asdict
import numpy as np
import pandas as pd


@dataclass
class ShockParams:
    z_entry: float = 3.0        # |bar return| / rolling sigma needed to trigger
    vol_ratio: float = 1.5      # bar volume / rolling median volume needed to trigger
    hold_bars: int = 6          # max holding period in bars
    stop_sigma: float = 4.0     # stop loss distance in units of entry sigma (0 = no stop)
    mode: str = "follow"        # "follow" or "fade"
    lookback: int = 168         # bars for sigma / volume baseline (168 x 1h = 1 week, all hours)

    def dict(self):
        return asdict(self)


def shock_features(df: pd.DataFrame, p: ShockParams) -> pd.DataFrame:
    f = pd.DataFrame(index=df.index)
    f["ret"] = df["close"].pct_change()
    f["sigma"] = f["ret"].rolling(p.lookback, min_periods=p.lookback // 2).std().shift(1)
    f["z"] = f["ret"] / f["sigma"]
    f["vratio"] = df["volume"] / df["volume"].rolling(p.lookback, min_periods=p.lookback // 2).median().shift(1)
    return f


def shock_signal(row: pd.Series, p: ShockParams) -> int:
    """+1 long, -1 short, 0 nothing, for one closed bar's features."""
    if not np.isfinite(row["z"]) or not np.isfinite(row["vratio"]):
        return 0
    if abs(row["z"]) >= p.z_entry and row["vratio"] >= p.vol_ratio:
        d = int(np.sign(row["z"]))
        return d if p.mode == "follow" else -d
    return 0
