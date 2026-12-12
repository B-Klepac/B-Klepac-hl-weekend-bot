"""HIP-3 (trade.xyz stock/index/commodity perps) weekend study.
While the real market is shut, these perps price off Hyperliquid's own order book. Question: when the
real market reopens, does price keep going in the direction of the weekend move (weekend under-reacted)
or give some back (weekend over-reacted)?

Times (New York, DST-aware; all stored/compared in UTC):
  F = Friday 16:00 close.   E = entry, `lead` hours before reopen.   X = exit, `lag` hours after reopen.
  Reopen: Sunday 18:00 for index/commodity futures; single stocks tested at Sun 18:00 and Mon 09:30.
"""
import sys, pandas as pd, numpy as np
from zoneinfo import ZoneInfo
NY = ZoneInfo("America/New_York")
FUT = ["xyz:SP500", "xyz:XYZ100", "xyz:GOLD", "xyz:SILVER", "xyz:CL", "xyz:BRENTOIL"]
STK = ["xyz:NVDA", "xyz:TSLA", "xyz:GOOGL", "xyz:META", "xyz:AAPL", "xyz:MU"]
COST_BPS = 2 * (9.0 + 5.0)   # ASSUMPTION: HIP-3 taker ~9 bps + 5 bps slippage, per side

def load(c):
    return pd.read_csv(f"data/{c.replace(':', '_')}_1h.csv", index_col=0, parse_dates=True)

def px_at(df, t):
    """Close of the last bar that closed at or before t."""
    s = df["close"][df.index + pd.Timedelta(hours=1) <= t]
    return s.iloc[-1] if len(s) and (t - (s.index[-1] + pd.Timedelta(hours=1))) < pd.Timedelta(hours=3) else np.nan

def events(c, reopen, lead=1.0, lag=1.0):
    df = load(c); out = []
    fridays = [d for d in pd.date_range(df.index[0].tz_convert(NY).date(), df.index[-1].tz_convert(NY).date()) if d.weekday() == 4]
    for d in fridays:
        f = pd.Timestamp(d.year, d.month, d.day, 16, tz=NY).tz_convert("UTC")
        day_off, hh, mm = reopen
        r = (pd.Timestamp(d.year, d.month, d.day, hh, mm, tz=NY) + pd.Timedelta(days=day_off)).tz_convert("UTC")
        e, x = r - pd.Timedelta(hours=lead), r + pd.Timedelta(hours=lag)
        if x > df.index[-1]:
            break
        pf, pe, px = px_at(df, f), px_at(df, e), px_at(df, x)
        if np.isnan([pf, pe, px]).any():
            continue
        out.append(dict(coin=c, friday=d.date(), wknd_bps=(pe / pf - 1) * 1e4, reopen_bps=(px / pe - 1) * 1e4))
    return pd.DataFrame(out)

def report(ev, label):
    m, y = ev.wknd_bps, ev.reopen_bps
    slope = np.polyfit(m, y, 1)[0]
    tot_slope = np.polyfit(m, m + y, 1)[0]
    print(f"\n== {label}: {len(ev)} market-weekends ==")
    print(f"regression reopen_move ~ weekend_move: slope={slope:+.3f}  (>0 = weekend under-reacted, <0 = over-reacted)")
    print(f"total gap Fri->exit ~ weekend move: slope={tot_slope:.3f}   corr={np.corrcoef(m, y)[0,1]:+.3f}")
    for thr in (0, 50, 100, 200):
        s = ev[m.abs() >= thr]
        if len(s) < 5: continue
        g = np.sign(s.wknd_bps) * s.reopen_bps           # "follow" P&L before costs
        t = g.mean() / g.std(ddof=1) * np.sqrt(len(g))
        print(f" |weekend move|>={thr:3d}bps n={len(s):3d}  follow gross={g.mean():+6.1f}bps  net={g.mean()-COST_BPS:+6.1f}  hit={(g>0).mean():.2f} t={t:+.2f}"
              f"   | fade net={-g.mean()-COST_BPS:+6.1f}")

if __name__ == "__main__":
    for lead, lag in ((1, 1), (1, 3), (6, 1)):
        report(pd.concat([events(c, (2, 18, 0), lead, lag) for c in FUT]), f"Index/commodity, reopen Sun 18:00 NY, enter {lead}h before, exit {lag}h after")
    for lead, lag in ((1, 1), (1, 3)):
        report(pd.concat([events(c, (2, 18, 0), lead, lag) for c in STK]), f"Single stocks, Sun 18:00 NY, enter {lead}h before, exit {lag}h after")
        report(pd.concat([events(c, (3, 9, 30), lead + 0.5, lag + 0.5) for c in STK]), f"Single stocks, Mon cash open, enter {lead+0.5}h before, exit {lag+0.5}h after")
