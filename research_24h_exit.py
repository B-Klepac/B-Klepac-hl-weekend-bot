"""us_weekend exit test (2026-12-15): close when the US 24-hour market opens instead of after Monday's cash open.

trade.xyz US stock perps price off Hyperliquid's own book from Fri 20:00 to Sun 20:00 NY, then get external prices
again from the overnight venue (Blue Ocean ATS), 24/5. Entries are unchanged from config.py: reference Fri 20:00 NY,
decide and enter Sun 18:00 NY, fade moves of 2% or more, 4% stop, costs 2 x (9 bps taker + 2 x slippage by volume).
Exits compared:
  Sun 20:00 NY  last price before the 24-hour market opens (nothing of the reopen)
  Sun 20:05 ... 21:00 NY  5 to 60 minutes after it opens
  Mon 10:00 NY  30 min after the cash open (the exit until now)
1h bars cover every weekend (Sun 21:00 is the first hourly close after the reopen). The API keeps finer bars for fewer
days (30m ~104 days, 15m ~52, 5m ~17), so exits 5-30 min after the reopen are tested on the recent weekends only.
Per-weekend returns use the paper sizing: min($1,000, $5,000 / trades that weekend) each, measured on the $5,000
sleeve, weekends with no trade = 0.
    python fetch_data.py                 # 1h bars into data/
    python research_24h_exit.py fetch    # 5m/15m/30m bars for these stocks into data/fine/ (about 20 min)
    python research_24h_exit.py          # -> results/us_24h_exit*.csv
"""
import os, sys
import numpy as np, pandas as pd
from zoneinfo import ZoneInfo
from hlwb.universe import slip_bps, US_CASH_ONLY, CORP_ACTIONS
from config import CONFIG

NY = ZoneInfo("America/New_York")
CFG = CONFIG["lag_sleeves"]["us_weekend"]
ARGS = [a for a in sys.argv[1:] if a != "fetch"]
H1_DIR = ARGS[0] if len(ARGS) > 0 else "data"
FINE_DIR = ARGS[1] if len(ARGS) > 1 else "data/fine"
BARS = {"1h": pd.Timedelta(hours=1), "30m": pd.Timedelta(minutes=30), "15m": pd.Timedelta(minutes=15), "5m": pd.Timedelta(minutes=5)}


def ny(fri, day_off, hh, mm=0):
    d = pd.Timestamp(fri) + pd.Timedelta(days=day_off)
    return pd.Timestamp(d.year, d.month, d.day, hh, mm, tz=NY).tz_convert("UTC")


def load(coin, iv):
    if iv == "1h":
        p = f"{H1_DIR}/{coin.replace(':', '_')}_1h.csv"
        return pd.read_csv(p, index_col=0, parse_dates=True) if os.path.exists(p) else None
    p = f"{FINE_DIR}/{coin.replace(':', '_')}_{iv}.pkl"
    return pd.read_pickle(p) if os.path.exists(p) else None


def adv_usd(df):
    d = (df["volume"] * df["close"]).resample("1D").sum()
    return float(d[d.index >= d.index[-1] - pd.Timedelta(days=30)].mean())


def px_at(df, ends, t):
    """Close of the last bar finished at or before t (what the backtest and paper trader both use)."""
    k = ends.searchsorted(t, side="right") - 1
    return df["close"].iloc[k] if k >= 0 and t - ends[k] < pd.Timedelta(hours=3) else np.nan


def trades(coin, iv, fridays, exits, cost):
    """One fade decision per weekend; every exit in `exits` (label -> (day_off, hh, mm)) priced on the same entry."""
    df = load(coin, iv)
    if df is None or not len(df):
        return []
    ends = df.index + BARS[iv]
    out = []
    for fri in fridays:
        f, e = ny(fri, 0, *CFG["ref_close"]), ny(fri, 2, 18)
        if f < df.index[0] or (coin.split(":")[1], str(fri)) in CORP_ACTIONS:
            continue
        pf, pe = px_at(df, ends, f), px_at(df, ends, e)
        if np.isnan(pf) or np.isnan(pe):
            continue
        move = (pe / pf - 1) * 1e4
        if abs(move) < CFG["min_move_bps"]:
            continue
        side = -int(np.sign(move))
        stop = pe * (1 - side * CFG["stop_bps"] / 1e4)
        for lab, spec in exits.items():
            x = ny(fri, *spec)
            if x > ends[-1]:
                continue
            xp, why = px_at(df, ends, x), "time"
            seg = df[(df.index >= e) & (ends <= x)]
            hit = seg[seg.low <= stop] if side > 0 else seg[seg.high >= stop]
            if len(hit):   # fill at the stop, or at the bar's open if it gapped through
                o = hit["open"].iloc[0]
                xp, why = (min(o, stop) if side > 0 else max(o, stop)), "stop"
            if np.isnan(xp):
                continue
            g = side * (xp / pe - 1) * 1e4
            out.append(dict(coin=coin, friday=fri, exit=lab, side=side, move_bps=move, gross_bps=g, net_bps=g - cost, why=why))
    return out


def weekly(tr, fridays):
    """$ P&L and % of the $5,000 sleeve per weekend, with the paper trader's sizing."""
    n = tr.groupby("friday")["coin"].transform("size")
    notional = np.minimum(CFG["max_per_trade_usd"], CFG["sleeve_gross_usd"] / n)
    usd = (notional * tr["net_bps"] / 1e4).groupby(tr["friday"]).sum().reindex(fridays).fillna(0.0)
    return usd, usd / CFG["sleeve_gross_usd"] * 100


def summary(tr, fridays):
    usd, pct = weekly(tr, fridays)
    traded = tr.groupby("friday").size().reindex(fridays).fillna(0) > 0
    eq = pd.concat([pd.Series([1.0]), (1 + pct / 100).cumprod()])
    sd = pct.std(ddof=1)
    return dict(weekends=len(fridays), trades=len(tr), win_rate=round((tr.net_bps > 0).mean(), 2),
                avg_net_bps=round(tr.net_bps.mean(), 1), median_net_bps=round(tr.net_bps.median(), 1),
                stops=int((tr.why == "stop").sum()), weekends_up=f"{int((pct[traded] > 0).sum())}/{int(traded.sum())}",
                mean_wk_pct=round(pct.mean(), 2), sd_wk_pct=round(sd, 2),
                sharpe=round(pct.mean() / sd * np.sqrt(52), 2) if sd > 0 else np.nan,
                t=round(pct.mean() / sd * np.sqrt(len(pct)), 2) if sd > 0 else np.nan,
                max_dd_pct=round(((eq / eq.cummax()) - 1).min() * 100, 1), total_usd=round(usd.sum(), 0))


def fridays_covered(iv, coins):
    """Fridays whose whole weekend (Fri 20:00 -> Mon 10:00 NY) is inside the bars kept for this interval."""
    lo, hi = [], []
    for c in coins:
        df = load(c, iv)
        if df is not None and len(df):
            lo.append(df.index[0]); hi.append(df.index[-1])
    if len(lo) < len(coins) // 2:
        return []
    lo, hi = pd.Series(lo).median(), pd.Series(hi).median()
    fr = [d.date() for d in pd.date_range(lo.tz_convert(NY).date(), hi.tz_convert(NY).date()) if d.weekday() == 4]
    return [f for f in fr if ny(f, 0, *CFG["ref_close"]) >= lo and ny(f, 3, 10) <= hi + BARS[iv]]


def fetch(coins):
    """Download the finer bars (the API keeps the last 5000 of each), paced under the 1200 weight/min limit."""
    import math, time
    from hlwb.hl_data import HL
    os.makedirs(FINE_DIR, exist_ok=True)
    hl = HL(min_gap=0.0)
    for iv in ("5m", "15m", "30m"):
        for c in coins:
            a = time.time()
            df = hl.candles(c, iv)
            df.to_pickle(f"{FINE_DIR}/{c.replace(':', '_')}_{iv}.pkl")
            time.sleep(max(0.0, (20 + math.ceil(len(df) / 60)) * 0.06 - (time.time() - a)))
        print(iv, "done", flush=True)


if __name__ == "__main__":
    # the list as it was before this test: the 53 names now in config.py plus BB and SHAZ, which only have real
    # prices 09:30-16:00 NY (no 24-hour market) and were dropped from us_weekend after it
    coins = CFG["coins"] + [c for c in ("xyz:BB", "xyz:SHAZ") if c not in CFG["coins"]]
    if "fetch" in sys.argv[1:]:
        fetch(coins)
        sys.exit()
    h1 = {c: load(c, "1h") for c in coins}
    cost = {c: 2 * (CFG["taker_bps"] + CFG["slip_mult"] * slip_bps(adv_usd(h1[c]))) for c in coins if h1[c] is not None}
    exits = {"1h": {"Sun 20:00": (2, 20, 0), "Sun 21:00": (2, 21, 0), "Mon 10:00": (3, 10, 0)},
             "30m": {"Sun 20:00": (2, 20, 0), "Sun 20:30": (2, 20, 30), "Sun 21:00": (2, 21, 0), "Mon 10:00": (3, 10, 0)},
             "15m": {"Sun 20:00": (2, 20, 0), "Sun 20:15": (2, 20, 15), "Sun 20:30": (2, 20, 30), "Sun 21:00": (2, 21, 0), "Mon 10:00": (3, 10, 0)},
             "5m": {"Sun 20:00": (2, 20, 0), "Sun 20:05": (2, 20, 5), "Sun 20:10": (2, 20, 10), "Sun 20:15": (2, 20, 15),
                    "Sun 20:30": (2, 20, 30), "Sun 21:00": (2, 21, 0), "Mon 10:00": (3, 10, 0)}}
    rows, by_week, all_tr = [], [], []
    for iv in ("1h", "30m", "15m", "5m"):
        fr = fridays_covered(iv, coins)
        if not fr:
            continue
        tr = pd.DataFrame([r for c in cost for r in trades(c, iv, fr, exits[iv], cost[c])])
        if not len(tr):
            continue
        tr["bars"] = iv
        all_tr.append(tr)
        for universe, keep in (("55 (old list)", tr.coin.notna()), ("53 (24/5 only)", ~tr.coin.str.split(":").str[1].isin(US_CASH_ONLY))):
            for lab in exits[iv]:
                t = tr[keep & (tr.exit == lab)]
                if len(t):
                    rows.append(dict(bars=iv, first_friday=str(fr[0]), universe=universe, exit=lab, **summary(t, fr)))
        t24 = tr[~tr.coin.str.split(":").str[1].isin(US_CASH_ONLY)]
        for lab in exits[iv]:
            usd, _ = weekly(t24[t24.exit == lab], fr)
            by_week.append(usd.rename(f"{iv} {lab}"))
    res = pd.DataFrame(rows)
    os.makedirs("results", exist_ok=True)
    res.to_csv("results/us_24h_exit.csv", index=False)
    pd.concat(all_tr).to_csv("results/us_24h_exit_trades.csv", index=False)
    wk = pd.concat(by_week, axis=1).round(0)
    wk.to_csv("results/us_24h_exit_by_weekend.csv")
    pd.set_option("display.width", 250); pd.set_option("display.max_rows", 200); pd.set_option("display.max_columns", 40)
    print(res.to_string(index=False))
    print("\n$ P&L per weekend (53 names, paper sizing on $5,000):")
    print(wk.to_string())
