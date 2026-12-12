"""The design as specified: open during the weekend (while the real exchange is shut and the perp prices off
Hyperliquid's own book), close as the US market opens, when it has fully reacted to the weekend.
Signal = move from the Friday reference to the weekend entry time. Follow = bet the weekend under-reacted.
US 24/5 stock perps get external (overnight-venue) prices back at Sun 20:05 NY, so exits are tested both at that
point (Sun 21:00) and at the cash open (Mon 10:00 = close of the 09:00-10:00 bar, 30 min after the open)."""
import numpy as np, pandas as pd
from zoneinfo import ZoneInfo
from hlwb.stock_lag import trade_events
from hlwb.universe import slip_bps
from research_all_stocks import stats, portfolio, load, adv_usd
NY = ZoneInfo("America/New_York")

def at(d, day_off, hh, mm=0):
    x = pd.Timestamp(d.year, d.month, d.day, tz=NY) + pd.Timedelta(days=day_off)
    return pd.Timestamp(x.year, x.month, x.day, hh, mm, tz=NY).tz_convert("UTC")

def run(coins, ref, entry, exit_, direction, thr, cost_mult=1.0):
    out = []
    for c in coins:
        df = load(c)
        cost = 2 * (9.0 + cost_mult * slip_bps(adv_usd(df)))
        ev = [(d.date(), at(d, *ref), at(d, *entry), at(d, *exit_)) for d in pd.date_range(df.index[0].tz_convert(NY).date(), df.index[-1].tz_convert(NY).date()) if d.weekday() == 4]
        tr = trade_events(df, ev, thr, 400.0, cost, coin=c, direction=direction)
        if len(tr): out.append(tr)
    return pd.concat(out, ignore_index=True)

if __name__ == "__main__":
    import config
    us = config.CONFIG["lag_sleeves"]["us_follow"]["coins"]
    df0 = load("xyz:NVDA")
    wk = [d.date() for d in pd.date_range(df0.index[0].tz_convert(NY).date(), (df0.index[-1] - pd.Timedelta(days=3)).tz_convert(NY).date()) if d.weekday() == 4]
    keep = ("weekends_traded", "weekends_positive", "t_weekly", "compounded_ret_pct", "sharpe_annual", "max_drawdown_pct")
    rows = []
    for ref_lab, ref in (("Fri 16:00 close", (0, 16)), ("Fri 20:00 (last external)", (0, 20))):
        for e_lab, e in (("Sat 12:00", (1, 12)), ("Sun 12:00", (2, 12)), ("Sun 18:00", (2, 18)), ("Sun 19:00", (2, 19))):
            for x_lab, x in (("Sun 21:00 (external back)", (2, 21)), ("Mon 10:00 (cash open)", (3, 10)), ("Mon 11:00", (3, 11))):
                for thr in (100, 200):
                    for d, dl in ((1, "follow"), (-1, "fade")):
                        tr = run(us, ref, e, x, d, thr, cost_mult=2.0 if True else 1.0)
                        rows.append(dict(ref=ref_lab, entry=e_lab, exit=x_lab, thr=thr, dir=dl, **stats(tr.net_bps),
                                         **{k: v for k, v in portfolio(tr, wk).items() if k in keep}))
    res = pd.DataFrame(rows)
    res.to_csv("results/weekend_entry_open_exit_grid.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 300)
    cols = ["ref", "entry", "exit", "thr", "dir", "trades", "win_rate", "avg_net_bps", "median_net_bps", "weekends_positive", "t_weekly", "compounded_ret_pct", "sharpe_annual", "max_drawdown_pct"]
    print(res[cols].to_string(index=False))
