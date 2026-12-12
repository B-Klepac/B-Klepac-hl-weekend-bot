"""Weekend-lag rule on every listed stock/ETF perp on Hyperliquid (all live HIP-3 venues).
Rule (home-market time): reference = Friday close; at Monday open - 11.5h (US: Sunday 22:00 New York), if the
perp has moved >= threshold since Friday close, go with the move; exit Monday open + 1.5h (US: 11:00).
Writes results/all_stocks_*.csv and results/all_stocks_report.md."""
import json, os
import numpy as np, pandas as pd
from zoneinfo import ZoneInfo
from hlwb.stock_lag import LagParams, backtest_lag, trade_events, params_for as _params_for
from hlwb.universe import MARKETS, classify, slip_bps, DISCOVERY_SET, CORP_ACTIONS

TAKER_BPS = 9.0
THR, STOP = 100.0, 400.0
GLITCH_BPS = 4000  # drop trades whose weekend or Monday move exceeds 40% (data glitch / unlisted corporate action)


def params_for(mkt, lead_h=11.5, lag_h=1.5, thr=THR, stop=STOP, mode="follow"):
    return _params_for(mkt, lead_h, lag_h, thr, stop, mode)


def load(coin):
    p = f"data/{coin.replace(':', '_')}_1h.csv"
    return pd.read_csv(p, index_col=0, parse_dates=True) if os.path.exists(p) else None


def adv_usd(df):
    d = (df["volume"] * df["close"]).resample("1D").sum()
    d = d[d.index >= d.index[-1] - pd.Timedelta(days=30)]
    return float(d.mean())


def stats(x: pd.Series) -> dict:
    x = x.dropna()
    if len(x) == 0:
        return dict(trades=0)
    sd = x.std(ddof=1) if len(x) > 1 else np.nan
    return dict(trades=len(x), win_rate=round((x > 0).mean(), 2), avg_net_bps=round(x.mean(), 1),
                median_net_bps=round(x.median(), 1), t_stat=round(x.mean() / sd * np.sqrt(len(x)), 2) if sd and sd > 0 else np.nan,
                total_bps=round(x.sum()), worst_bps=round(x.min()), best_bps=round(x.max()))


def portfolio(tr: pd.DataFrame, all_weekends) -> dict:
    """Equal capital split across that weekend's trades, 1x gross exposure. Weekends with no trade = 0%."""
    w = tr.groupby("friday")["net_bps"].mean().reindex(all_weekends).fillna(0.0) / 1e4
    if len(w) == 0:
        return {}
    eq = (1 + w).cumprod()
    dd = (eq / eq.cummax() - 1).min()
    traded = w[tr.groupby("friday").size().reindex(all_weekends).fillna(0) > 0]
    sharpe = w.mean() / w.std(ddof=1) * np.sqrt(52) if w.std(ddof=1) > 0 else np.nan
    t_wk = w.mean() / w.std(ddof=1) * np.sqrt(len(w)) if w.std(ddof=1) > 0 else np.nan
    return dict(weekends=len(w), weekends_traded=len(traded), weekends_positive=int((traded > 0).sum()), t_weekly=round(t_wk, 2),
                avg_weekend_ret_pct=round(w.mean() * 100, 2), median_traded_weekend_pct=round(traded.median() * 100, 2),
                compounded_ret_pct=round((eq.iloc[-1] - 1) * 100, 1), sharpe_annual=round(sharpe, 2),
                max_drawdown_pct=round(dd * 100, 1), best_weekend_pct=round(w.max() * 100, 1), worst_weekend_pct=round(w.min() * 100, 1))


def run(coins, meta, lead_h=11.5, lag_h=1.5, thr=THR, weekday=False, mode="follow"):
    out = []
    for c in coins:
        df = meta[c]["df"]
        g, mkt = meta[c]["group"], meta[c]["market"]
        p = params_for(mkt, lead_h, lag_h, thr, mode=mode)
        cost = 2 * (TAKER_BPS + meta[c]["slip"])
        if not weekday:
            tr = backtest_lag(df, p, cost, coin=c)
        else:  # control: same timing around an ordinary weekday close -> next open (US only)
            tz = ZoneInfo(MARKETS[mkt]["tz"])
            ev = []
            for d in pd.date_range(df.index[0].tz_convert(tz).date(), df.index[-1].tz_convert(tz).date()):
                if d.weekday() > 3:
                    continue
                f = pd.Timestamp(d.year, d.month, d.day, *MARKETS[mkt]["close"], tz=tz)
                o = pd.Timestamp(d.year, d.month, d.day, *MARKETS[mkt]["open"], tz=tz) + pd.Timedelta(days=1)
                ev.append((d.date(), f.tz_convert("UTC"), (o - pd.Timedelta(hours=lead_h)).tz_convert("UTC"), (o + pd.Timedelta(hours=lag_h)).tz_convert("UTC")))
            tr = trade_events(df, ev, thr, STOP, cost, coin=c)
        if len(tr):
            tr["group"], tr["market"], tr["dex"] = g, mkt, c.split(":")[0]
            t = c.split(":")[-1]
            bad = tr.apply(lambda r: (t, str(r.friday)) in CORP_ACTIONS or abs(r.weekend_move_bps) > GLITCH_BPS or abs(r.gross_bps) > GLITCH_BPS, axis=1)
            tr = tr[~bad]
            out.append(tr)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame()


def md_table(df: pd.DataFrame) -> str:
    cols = list(df.columns)
    lines = ["| " + " | ".join(map(str, cols)) + " |", "|" + "---|" * len(cols)]
    for _, r in df.iterrows():
        lines.append("| " + " | ".join("" if (isinstance(v, float) and np.isnan(v)) else str(v) for v in r.values) + " |")
    return "\n".join(lines)


if __name__ == "__main__":
    mk = json.load(open("data/hip3_markets.json"))
    meta = {}
    for m in mk:
        cl = classify(m["coin"])
        df = load(m["coin"])
        if cl is None or df is None or len(df) < 24 * 14:
            continue
        a = adv_usd(df)
        meta[m["coin"]] = dict(df=df, group=cl[0], market=cl[1], adv=a, slip=slip_bps(a))
    coins = sorted(meta)
    print(len(coins), "stock/ETF markets with >= 2 weeks of data")

    tr = run(coins, meta)
    tr.to_csv("results/all_stocks_trades.csv", index=False)
    fridays = sorted({d for c in coins for d in pd.date_range(meta[c]["df"].index[0].tz_convert("America/New_York").date(),
                      meta[c]["df"].index[-1].tz_convert("America/New_York").date()) if d.weekday() == 4})
    all_weekends = sorted(tr["friday"].unique()) if len(tr) else []
    # every Friday in the sample window that had a complete weekend (so no-trade weekends count as 0)
    first = min(meta[c]["df"].index[0] for c in coins); last = max(meta[c]["df"].index[-1] for c in coins)
    all_weekends = [d.date() for d in pd.date_range(first.tz_convert("America/New_York").date(), (last - pd.Timedelta(days=3)).tz_convert("America/New_York").date()) if d.weekday() == 4]

    # per-market table
    rows = []
    for c in coins:
        s = stats(tr.loc[tr.coin == c, "net_bps"]) if len(tr) else dict(trades=0)
        rows.append(dict(market=c, group=meta[c]["group"], adv_musd=round(meta[c]["adv"] / 1e6, 2), slip_bps=meta[c]["slip"],
                         first_bar=str(meta[c]["df"].index[0].date()), **s))
    per = pd.DataFrame(rows).sort_values(["trades", "avg_net_bps"], ascending=[False, False])
    per.to_csv("results/all_stocks_per_market.csv", index=False)

    # group / universe tables
    def U(name, mask):
        sub = tr[mask]
        return dict(universe=name, markets=sub.coin.nunique(), **stats(sub.net_bps), **{"port_" + k: v for k, v in portfolio(sub, all_weekends).items() if k in ("weekends_traded", "weekends_positive", "avg_weekend_ret_pct", "compounded_ret_pct", "sharpe_annual", "t_weekly", "max_drawdown_pct")})
    liquid = tr.coin.map(lambda c: meta[c]["adv"] >= 1e6)
    xyz = tr.dex == "xyz"
    us = tr.market == "US"
    best_wk = tr.groupby("friday").net_bps.sum().idxmax()
    univ = pd.DataFrame([
        U("Everything (all venues, all stocks/ETFs)", tr.net_bps.notna()),
        U("Original 6 (where the rule was found)", tr.coin.isin(DISCOVERY_SET)),
        U("New names only (out-of-sample)", ~tr.coin.isin(DISCOVERY_SET)),
        U("xyz US stocks + ETFs, ADV >= $1M", xyz & us & liquid),
        U("xyz US stocks + ETFs, ADV >= $1M, new names only", xyz & us & liquid & ~tr.coin.isin(DISCOVERY_SET)),
        U(f"xyz US liquid, excluding best weekend ({best_wk})", xyz & us & liquid & (tr.friday != best_wk)),
    ] + [U(f"group: {g}", tr.group == g) for g in sorted(tr.group.unique())] + [U(f"venue: {d}", tr.dex == d) for d in sorted(tr.dex.unique())])
    univ.to_csv("results/all_stocks_universes.csv", index=False)

    # sensitivity (main universe: xyz US liquid)
    main = [c for c in coins if c.startswith("xyz:") and meta[c]["market"] == "US" and meta[c]["adv"] >= 1e6]
    sens = []
    for thr in (50, 100, 150, 200, 300):
        t2 = run(main, meta, thr=thr)
        sens.append(dict(test=f"threshold {thr} bps", **stats(t2.net_bps), **{"port_" + k: v for k, v in portfolio(t2, all_weekends).items() if k in ("sharpe_annual", "t_weekly", "compounded_ret_pct", "max_drawdown_pct")}))
    for lab, lead in (("Sun 18:00", 15.5), ("Sun 20:00", 13.5), ("Sun 21:00", 12.5), ("Sun 22:00 (default)", 11.5), ("Sun 23:00", 10.5),
                      ("Mon 00:00", 9.5), ("Mon 01:00", 8.5), ("Mon 02:00", 7.5), ("Mon 04:00", 5.5), ("Mon 06:00", 3.5), ("Mon 08:30", 1.0)):
        t2 = run(main, meta, lead_h=lead)
        sens.append(dict(test=f"entry {lab} NY", **stats(t2.net_bps), **{"port_" + k: v for k, v in portfolio(t2, all_weekends).items() if k in ("sharpe_annual", "t_weekly", "compounded_ret_pct", "max_drawdown_pct")}))
    for lag in (0.5, 1.5, 3.5, 6.0):
        t2 = run(main, meta, lag_h=lag)
        sens.append(dict(test=f"exit open+{lag}h", **stats(t2.net_bps), **{"port_" + k: v for k, v in portfolio(t2, all_weekends).items() if k in ("sharpe_annual", "t_weekly", "compounded_ret_pct", "max_drawdown_pct")}))
    ctrl = run(main, meta, weekday=True)
    sens.append(dict(test="WEEKDAY CONTROL (Mon-Thu close -> next open, same timing)", **stats(ctrl.net_bps)))
    half = all_weekends[len(all_weekends) // 2]
    t_main = tr[tr.coin.isin(main)]
    sens.append(dict(test=f"first half of weekends (< {half})", **stats(t_main[t_main.friday < half].net_bps)))
    sens.append(dict(test=f"second half of weekends (>= {half})", **stats(t_main[t_main.friday >= half].net_bps)))
    sens = pd.DataFrame(sens)
    sens.to_csv("results/all_stocks_sensitivity.csv", index=False)

    # non-US stocks: weekend moves look over-done -> test fading them instead
    asia = [c for c in coins if meta[c]["market"] in ("KR", "JP", "HK", "CN") and c.startswith("xyz:")]
    fade_rows = []
    for lab, lead in (("open-11.5h (Sun ~21:30 local)", 11.5), ("open-6h", 6.0), ("open-2h", 2.0), ("open-1h", 1.0)):
        for thr in (100, 200):
            t3 = run(asia, meta, lead_h=lead, thr=thr, mode="fade")
            fade_rows.append(dict(test=f"FADE xyz Asia stocks, entry {lab}, thr {thr}", markets=t3.coin.nunique(), **stats(t3.net_bps),
                                  **{"port_" + k: v for k, v in portfolio(t3, all_weekends).items() if k in ("weekends_traded", "weekends_positive", "sharpe_annual", "t_weekly", "compounded_ret_pct", "max_drawdown_pct")}))
    t3 = run(asia, meta, mode="fade")
    h = all_weekends[len(all_weekends) // 2]
    fade_rows.append(dict(test=f"  fade, first half (< {h})", **stats(t3[t3.friday < h].net_bps)))
    fade_rows.append(dict(test=f"  fade, second half (>= {h})", **stats(t3[t3.friday >= h].net_bps)))
    for g in sorted(t3.group.unique()):
        fade_rows.append(dict(test=f"  fade, {g}", markets=t3[t3.group == g].coin.nunique(), **stats(t3[t3.group == g].net_bps)))
    fade = pd.DataFrame(fade_rows)
    fade.to_csv("results/all_stocks_asia_fade.csv", index=False)
    t3.to_csv("results/all_stocks_asia_fade_trades.csv", index=False)

    wk = t_main.groupby("friday").agg(trades=("net_bps", "size"), avg_net_bps=("net_bps", "mean"), long=("side", lambda s: int((s > 0).sum())), short=("side", lambda s: int((s < 0).sum()))).round(1).reset_index()
    wk.to_csv("results/all_stocks_by_weekend.csv", index=False)

    pd.set_option("display.width", 250); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 300)
    print(univ.to_string(index=False)); print(); print(sens.to_string(index=False)); print(); print(fade.to_string(index=False)); print(); print(wk.to_string(index=False))
    print(); print(per.head(40).to_string(index=False)); print(per.tail(25).to_string(index=False))

    with open("results/all_stocks_report.md", "w") as f:
        f.write(f"# Weekend-lag rule on every Hyperliquid stock perp\n\nGenerated {pd.Timestamp.now(tz='UTC'):%Y-%m-%d %H:%M} UTC. "
                f"{len(coins)} stock/ETF markets on venues {', '.join(sorted({c.split(':')[0] for c in coins}))}; 1h data from {first.date()} to {last.date()}.\n\n"
                f"Rule: threshold {THR:.0f} bps, stop {STOP:.0f} bps, entry home open - 11.5h (US: Sun 22:00 NY), exit open + 1.5h (US: Mon 11:00 NY). "
                f"Costs: {TAKER_BPS} bps taker + liquidity-tiered slippage (3 to 40 bps) per side. Portfolio = equal split across each weekend's trades, 1x.\n\n"
                "## By universe\n\n" + md_table(univ) + "\n\n## Sensitivity (xyz US stocks + ETFs with ADV >= $1M)\n\n" + md_table(sens) +
                "\n\n## Non-US stocks: fading the weekend move instead\n\n" + md_table(fade) +
                "\n\n## By weekend (xyz US liquid universe)\n\n" + md_table(wk) + "\n\n## Every market\n\n" + md_table(per) + "\n")
    print("wrote results/all_stocks_report.md")
