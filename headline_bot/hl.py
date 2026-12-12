"""Read-only Hyperliquid client: public /info endpoint only. No keys, no signing, no orders."""
from __future__ import annotations
import time
import requests

MAINNET = "https://api.hyperliquid.xyz/info"
INTERVAL_MS = {"1m": 60_000, "5m": 300_000, "15m": 900_000, "1h": 3_600_000}


class HL:
    def __init__(self, url: str = MAINNET, min_gap: float = 0.3):
        self.url, self.min_gap, self._last = url, min_gap, 0.0
        self.s = requests.Session()

    def post(self, body: dict):
        wait = self.min_gap - (time.time() - self._last)
        if wait > 0:
            time.sleep(wait)
        for attempt in range(7):  # GitHub runners share IPs, so back off on the per-IP rate limit
            try:
                r = self.s.post(self.url, json=body, timeout=20)
            except requests.RequestException:
                time.sleep(min(2 ** attempt, 20))
                continue
            self._last = time.time()
            if r.status_code == 429 or r.status_code >= 500:
                time.sleep(min(2 ** attempt, 20))
                continue
            r.raise_for_status()
            return r.json()
        raise RuntimeError(f"Hyperliquid API unavailable for {body.get('type')}")

    def mids(self, dex: str = "") -> dict[str, float]:
        body = {"type": "allMids"} | ({"dex": dex} if dex else {})
        return {k: float(v) for k, v in self.post(body).items()}

    def asset_ctxs(self, dex: str = "") -> list[dict]:
        body = {"type": "metaAndAssetCtxs"} | ({"dex": dex} if dex else {})
        meta, ctx = self.post(body)
        out = []
        for a, c in zip(meta["universe"], ctx):
            if a.get("isDelisted"):
                continue
            out.append({"name": a["name"], "adv_usd": float(c.get("dayNtlVlm") or 0.0),
                        "mid": float(c.get("midPx") or c.get("markPx") or 0.0)})
        return out

    def book(self, coin: str) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
        """(bids, asks) as [(price, size), ...], best first."""
        lv = self.post({"type": "l2Book", "coin": coin})["levels"]
        side = lambda xs: [(float(x["px"]), float(x["sz"])) for x in xs]
        return side(lv[0]), side(lv[1])

    def candles(self, coin: str, interval: str, start_ms: int, end_ms: int | None = None) -> list[dict]:
        """[{t, o, h, l, c, v}] oldest first. The API only keeps the last 5000 bars of each interval."""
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
        seen, out = set(), []
        for r in rows:
            if r["t"] in seen:
                continue
            seen.add(r["t"])
            out.append({"t": int(r["t"]), "o": float(r["o"]), "h": float(r["h"]), "l": float(r["l"]),
                        "c": float(r["c"]), "v": float(r["v"])})
        return sorted(out, key=lambda r: r["t"])
