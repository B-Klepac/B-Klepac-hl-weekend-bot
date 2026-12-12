"""Download/refresh candle (+ funding for crypto) history into ./data for every market in config.py.
Public data, no keys. The API only serves the latest ~5000 bars per market, so the local cache grows the
history each time you run this. For every HIP-3 market (the full stock study) use fetch_all_hip3.py."""
import argparse
from config import CONFIG
from hlwb.hl_data import HL, cached_candles, cached_funding

if __name__ == "__main__":
    coins = list(CONFIG["crypto_shock"]["coins"])
    for cfg in CONFIG["lag_sleeves"].values():
        coins += [c for c in cfg["coins"] if c not in coins]
    ap = argparse.ArgumentParser()
    ap.add_argument("--interval", default="1h")
    ap.add_argument("--coins", nargs="*", default=coins)
    a = ap.parse_args()
    hl = HL(min_gap=2.0)
    for c in a.coins:
        df = cached_candles(hl, c, a.interval, "data")
        msg = f"{c:16s} {len(df):5d} bars  {df.index[0]} -> {df.index[-1]}"
        if ":" not in c:
            fu = cached_funding(hl, c, df.index[0], "data")
            msg += f"  funding rows {len(fu)}"
        print(msg, flush=True)
