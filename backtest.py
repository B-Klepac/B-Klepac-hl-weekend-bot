"""Run both strategies on cached data (run fetch_data.py first) and write results/ files.
    python backtest.py
"""
import json, os
import numpy as np, pandas as pd
from hlwb.backtest import run_shock, summarize, Costs
from hlwb.strategy import ShockParams
from hlwb.stock_lag import LagParams, backtest_lag
from config import CONFIG

def load(c):
    return pd.read_csv(f"data/{c.replace(':', '_')}_1h.csv", index_col=0, parse_dates=True)

def fund(c):
    p = f"data/{c}_funding.csv"
    if not os.path.exists(p):
        return None
    s = pd.read_csv(p, index_col=0)["funding"]; s.index = pd.to_datetime(s.index, utc=True, format="mixed"); return s

def per_weekend(tr, tcol):
    wk = pd.to_datetime(tr[tcol], utc=True).dt.tz_convert("America/New_York").dt.strftime("%G-W%V")
    return tr.groupby(wk)["net_bps"].sum()

if __name__ == "__main__":
    os.makedirs("results", exist_ok=True)
    cfg = CONFIG
    # Crypto sleeve
    cs = cfg["crypto_shock"]
    p = ShockParams(**cs["params"])
    tr1 = pd.concat([run_shock(load(c), p, Costs(**cs["costs"]), fund(c), cfg["window_mode"], coin=c) for c in cs["coins"]], ignore_index=True)
    ctrl = pd.concat([run_shock(load(c), p, Costs(**cs["costs"]), fund(c), cfg["window_mode"], invert_window=True, coin=c) for c in cs["coins"]], ignore_index=True)
    # Stock sleeve
    sl = cfg["stock_lag"]
    lp = LagParams(**sl["params"])
    tr2 = pd.concat([backtest_lag(load(c), lp, 2 * (sl["taker_bps"] + sl["slip_bps"]), coin=c) for c in sl["coins"]], ignore_index=True)

    tr1.to_csv("results/trades_crypto_shock.csv", index=False)
    tr2.to_csv("results/trades_stock_lag.csv", index=False)
    summary = {"crypto_shock_weekend": summarize(tr1), "crypto_shock_weekday_control": summarize(ctrl),
               "stock_lag": summarize(tr2)}
    for k, tr, col in (("crypto_shock_weekend", tr1, "entry_time"), ("stock_lag", tr2, "entry_time")):
        w = per_weekend(tr, col)
        summary[k]["weekends_traded"] = int(len(w)); summary[k]["weekends_positive"] = int((w > 0).sum())
    print(json.dumps(summary, indent=2, default=float))
    json.dump(summary, open("results/summary.json", "w"), indent=2, default=float)
