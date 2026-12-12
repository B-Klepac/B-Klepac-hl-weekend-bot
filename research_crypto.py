"""Crypto weekend research: (1) is the weekend thinner? (2) after a weekend shock, does price continue
(under-reaction) or snap back? Compared against the same rule on weekdays."""
import itertools, sys, pandas as pd, numpy as np
from hlwb.backtest import run_shock, summarize, Costs
from hlwb.strategy import ShockParams
from hlwb.windows import in_weekend_mask

COINS = sys.argv[1:] or ["BTC", "ETH", "SOL", "HYPE", "XRP", "DOGE"]
load = lambda c: pd.read_csv(f"data/{c}_1h.csv", index_col=0, parse_dates=True)
def fund(c):
    s = pd.read_csv(f"data/{c}_funding.csv", index_col=0)["funding"]
    s.index = pd.to_datetime(s.index, utc=True, format="mixed")
    return s

print("== Weekend vs weekday (tradfi_closed window) ==")
for c in COINS:
    df = load(c); m = in_weekend_mask(df.index)
    r = df["close"].pct_change().abs() * 1e4
    print(f"{c:5s} vol/hr weekend={df.volume[m].mean()*df.close[m].mean()/1e6:8.1f}M$ weekday={df.volume[~m].mean()*df.close[~m].mean()/1e6:8.1f}M$ "
          f"ratio={df.volume[m].mean()/df.volume[~m].mean():.2f} | mean |ret| bps weekend={r[m].mean():.1f} weekday={r[~m].mean():.1f}")

costs = Costs()
rows = []
for z, v, hold, mode in itertools.product([2.5, 3.0, 4.0], [1.0, 2.0], [2, 6, 12, 48], ["follow", "fade"]):
    p = ShockParams(z_entry=z, vol_ratio=v, hold_bars=hold, mode=mode)
    for label, inv in (("weekend", False), ("weekday", True)):
        tr = pd.concat([run_shock(load(c), p, costs, fund(c), invert_window=inv, coin=c) for c in COINS], ignore_index=True)
        rows.append(dict(window=label, mode=mode, z=z, vratio=v, hold=hold, **summarize(tr)))
res = pd.DataFrame(rows)
pd.set_option("display.width", 220); pd.set_option("display.max_rows", 200)
res.to_csv("results/crypto_grid.csv", index=False)
print(res[res.window == "weekend"].sort_values("avg_net_bps", ascending=False).to_string(index=False))
print("\n-- matching weekday controls for best 8 weekend configs --")
best = res[(res.window == "weekend") & (res.trades >= 15)].nlargest(8, "avg_net_bps")
for _, b in best.iterrows():
    w = res[(res.window == "weekday") & (res["mode"] == b["mode"]) & (res.z == b.z) & (res.vratio == b.vratio) & (res.hold == b.hold)].iloc[0]
    print(f"{b['mode']:6s} z={b.z} v={b.vratio} hold={b.hold}: weekend n={b.trades} net={b.avg_net_bps} t={b.t_stat} | weekday n={w.trades} net={w.avg_net_bps} t={w.t_stat}")
