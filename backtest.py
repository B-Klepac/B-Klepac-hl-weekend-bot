"""Backtest every sleeve in config.py on cached data and write results/ files.
    python fetch_data.py      # first, to download/refresh data/
    python backtest.py
"""
import json, os
import numpy as np, pandas as pd
from hlwb.backtest import run_shock, summarize, Costs
from hlwb.strategy import ShockParams
from hlwb.stock_lag import backtest_lag, params_for
from hlwb.universe import classify, slip_bps, CORP_ACTIONS
from config import CONFIG


def load(c):
    p = f"data/{c.replace(':', '_')}_1h.csv"
    return pd.read_csv(p, index_col=0, parse_dates=True) if os.path.exists(p) else None


def fund(c):
    p = f"data/{c}_funding.csv"
    if not os.path.exists(p):
        return None
    s = pd.read_csv(p, index_col=0)["funding"]; s.index = pd.to_datetime(s.index, utc=True, format="mixed"); return s


def adv_usd(df):
    d = (df["volume"] * df["close"]).resample("1D").sum()
    return float(d[d.index >= d.index[-1] - pd.Timedelta(days=30)].mean())


def per_weekend(tr, tcol):
    wk = pd.to_datetime(tr[tcol], utc=True).dt.tz_convert("America/New_York").dt.strftime("%G-W%V")
    return tr.groupby(wk)["net_bps"].sum()


if __name__ == "__main__":
    os.makedirs("results", exist_ok=True)
    cs = CONFIG["crypto_shock"]
    p = ShockParams(**cs["params"])
    tr1 = pd.concat([run_shock(load(c), p, Costs(**cs["costs"]), fund(c), CONFIG["window_mode"], coin=c) for c in cs["coins"]], ignore_index=True)
    ctrl = pd.concat([run_shock(load(c), p, Costs(**cs["costs"]), fund(c), CONFIG["window_mode"], invert_window=True, coin=c) for c in cs["coins"]], ignore_index=True)
    tr1.to_csv("results/trades_crypto_shock.csv", index=False)
    summary = {"crypto_shock_weekend": summarize(tr1), "crypto_shock_weekday_control": summarize(ctrl)}
    w = per_weekend(tr1, "entry_time")
    summary["crypto_shock_weekend"].update(weekends_traded=int(len(w)), weekends_positive=int((w > 0).sum()))

    for name, cfg in CONFIG["lag_sleeves"].items():
        trs, missing = [], []
        for c in cfg["coins"]:
            df, cl = load(c), classify(c)
            if df is None or cl is None:
                missing.append(c); continue
            lp = params_for(cl[1], cfg["lead_h"], cfg["lag_h"], cfg["min_move_bps"], cfg["stop_bps"], cfg["mode"], cfg.get("ref_close"))
            trs.append(backtest_lag(df, lp, 2 * (cfg["taker_bps"] + cfg.get("slip_mult", 1.0) * slip_bps(adv_usd(df))), coin=c))
        tr = pd.concat(trs, ignore_index=True)
        tr = tr[[(c.split(":")[-1], str(f)) not in CORP_ACTIONS for c, f in zip(tr.coin, tr.friday)]]  # known splits
        tr.to_csv(f"results/trades_{name}.csv", index=False)
        summary[name] = summarize(tr) | {"enabled": cfg["enabled"], "mode": cfg["mode"]}
        w = per_weekend(tr, "entry_time")
        summary[name].update(markets=len(cfg["coins"]) - len(missing), weekends_traded=int(len(w)), weekends_positive=int((w > 0).sum()))
        if missing:
            summary[name]["missing_data"] = missing
    print(json.dumps(summary, indent=2, default=float))
    json.dump(summary, open("results/summary.json", "w"), indent=2, default=float)
