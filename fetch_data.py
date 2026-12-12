"""Download/refresh candle + funding history into ./data (public data, no keys)."""
import argparse, pandas as pd
from hlwb.hl_data import HL, cached_candles, cached_funding

CRYPTO = ["BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE"]
HIP3 = ["xyz:SP500", "xyz:XYZ100", "xyz:NVDA", "xyz:TSLA", "xyz:GOOGL", "xyz:META", "xyz:AAPL", "xyz:MU",
        "xyz:GOLD", "xyz:SILVER", "xyz:CL", "xyz:BRENTOIL"]

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", default="1h")
    ap.add_argument("--coins", nargs="*", default=CRYPTO + HIP3)
    a = ap.parse_args()
    hl = HL()
    for c in a.coins:
        df = cached_candles(hl, c, a.interval, "data")
        msg = f"{c:14s} {len(df):5d} bars  {df.index[0]} -> {df.index[-1]}"
        if ":" not in c:
            fu = cached_funding(hl, c, df.index[0], "data")
            msg += f"  funding rows {len(fu)}"
        print(msg, flush=True)
