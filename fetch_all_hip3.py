"""Download 1h history for every live HIP-3 market on the given dexes (default: all live ones)."""
import json, sys, time, requests
from hlwb.hl_data import HL, cached_candles

def live_markets(hl, dexes=None):
    dexs = [d["name"] for d in hl.post({"type": "perpDexs"}) if d]
    out = []
    for d in dexs:
        if dexes and d not in dexes:
            continue
        meta, ctx = hl.post({"type": "metaAndAssetCtxs", "dex": d})
        for a, c in zip(meta["universe"], ctx):
            if a.get("isDelisted"):
                continue
            out.append(dict(dex=d, coin=a["name"], maxLeverage=a.get("maxLeverage"),
                            dayNtlVlm=float(c.get("dayNtlVlm") or 0), markPx=float(c.get("markPx") or 0),
                            oi_usd=float(c.get("openInterest") or 0) * float(c.get("markPx") or 0)))
    return out

if __name__ == "__main__":
    hl = HL(min_gap=3.0)
    mk = live_markets(hl, sys.argv[1:] or None)
    json.dump(mk, open("data/hip3_markets.json", "w"), indent=1)
    print(len(mk), "markets", flush=True)
    for i, m in enumerate(mk):
        for attempt in range(4):
            try:
                df = cached_candles(hl, m["coin"], "1h", "data")
                print(f"{i+1}/{len(mk)} {m['coin']:18s} {len(df):5d} bars from {df.index[0] if len(df) else '-'}", flush=True)
                break
            except Exception as e:
                print(f"{m['coin']} error {e}; retrying", flush=True)
                time.sleep(15 * (attempt + 1))
