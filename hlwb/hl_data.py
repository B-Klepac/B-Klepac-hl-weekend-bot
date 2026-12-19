"""Read-only Hyperliquid market data (public /info endpoint, no keys)."""
from __future__ import annotations
import json, os, time
import pandas as pd
import requests

MAINNET = "https://api.hyperliquid.xyz/info"
TESTNET = "https://api.hyperliquid-testnet.xyz/info"
INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "30m": 1_800_000, "1h": 3_600_000, "4h": 14_400_000, "1d": 86_400_000}


class HL:
    def __init__(self, url: str = MAINNET, min_gap: float = 0.25):
        self.url, self.min_gap, self._last = url, min_gap, 0.0
        self.s = requests.Session()

    def post(self, body: dict):
        wait = self.min_gap - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)  # stay far below the 1200 weight/min IP budget
        for attempt in range(8):  # shared IPs (e.g. GitHub runners) can hit the per-IP budget: back off up to ~2 min
            r = self.s.post(self.url, json=body, timeout=30)
            self._last = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(2 ** attempt, 30))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError("rate limited")

    def candles(self, coin: str, interval: str = "1h", start_ms: int = 0, end_ms: int | None = None) -> pd.DataFrame:
        """All candles in [start, end]. The API returns at most 5000 bars per call and only keeps the
        most recent ~5000 bars per interval, so we page forward until we reach end."""
        end_ms = end_ms or int(time.time() * 1000)
        rows, cur = [], start_ms
        while cur < end_ms:
            d = self.post({"type": "candleSnapshot", "req": {"coin": coin, "interval": interval, "startTime": cur, "endTime": end_ms}})
            if not d:
                break
            rows += d
            nxt = d[-1]["t"] + INTERVAL_MS[interval]
            if nxt <= cur or len(d) < 2:
                break
            cur = nxt
        if not rows:   # no trades in the range (thin markets): same shape as a normal result, so time filters still work
            return pd.DataFrame({c: pd.Series(dtype=float) for c in ["open", "high", "low", "close", "volume", "trades"]},
                                index=pd.DatetimeIndex([], tz="UTC", name="time"))
        df = pd.DataFrame(rows).drop_duplicates("t")
        df["time"] = pd.to_datetime(df["t"], unit="ms", utc=True)
        df = df.set_index("time").sort_index()
        out = df[["o", "h", "l", "c", "v"]].astype(float)
        out.columns = ["open", "high", "low", "close", "volume"]
        out["trades"] = df["n"].astype(int)
        return out

    def funding(self, coin: str, start_ms: int, end_ms: int | None = None) -> pd.Series:
        end_ms = end_ms or int(time.time() * 1000)
        rows, cur = [], start_ms
        while cur < end_ms:
            d = self.post({"type": "fundingHistory", "coin": coin, "startTime": cur, "endTime": end_ms})
            if not d:
                break
            rows += d
            nxt = d[-1]["time"] + 1
            if nxt <= cur or len(d) < 2:
                break
            cur = nxt
        if not rows:
            return pd.Series(dtype=float, name="funding")
        df = pd.DataFrame(rows).drop_duplicates("time")
        s = pd.Series(df["fundingRate"].astype(float).values, index=pd.to_datetime(df["time"], unit="ms", utc=True), name="funding")
        return s.sort_index()

    def mids(self, dex: str = "") -> dict[str, float]:
        body = {"type": "allMids"} | ({"dex": dex} if dex else {})
        return {k: float(v) for k, v in self.post(body).items()}

    def asset_ctxs(self, dex: str = "") -> pd.DataFrame:
        body = {"type": "metaAndAssetCtxs"} | ({"dex": dex} if dex else {})
        meta, ctx = self.post(body)
        rows = [{"coin": a["name"], "maxLeverage": a.get("maxLeverage"), **c} for a, c in zip(meta["universe"], ctx)]
        return pd.DataFrame(rows)


def cached_candles(hl: HL, coin: str, interval: str, cache_dir: str, refresh: bool = False) -> pd.DataFrame:
    """Candle history merged with a local parquet/csv cache so history grows past the API's 5000-bar window."""
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{coin.replace(':', '_')}_{interval}.csv")
    old = pd.read_csv(path, index_col=0, parse_dates=True) if os.path.exists(path) else None
    if old is not None and not refresh:
        start = int(old.index[-1].timestamp() * 1000)
    else:
        start = 0
    new = hl.candles(coin, interval, start)
    df = new if old is None else pd.concat([old, new])
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.to_csv(path)
    return df


def cached_funding(hl: HL, coin: str, start: pd.Timestamp, cache_dir: str) -> pd.Series:
    os.makedirs(cache_dir, exist_ok=True)
    path = os.path.join(cache_dir, f"{coin.replace(':', '_')}_funding.csv")
    old = None
    if os.path.exists(path):
        old = pd.read_csv(path, index_col=0)["funding"]
        old.index = pd.to_datetime(old.index, utc=True, format="mixed")
    s_ms = int(old.index[-1].timestamp() * 1000) + 1 if old is not None and len(old) else int(start.timestamp() * 1000)
    new = hl.funding(coin, s_ms)
    s = new if old is None else pd.concat([old, new])
    s = s[~s.index.duplicated(keep="last")].sort_index()
    s.to_frame().to_csv(path)
    return s
