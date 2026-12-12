"""Stock perp strategies that open AND close inside the weekend session, i.e. while the real exchange is shut
and trade.xyz prices the perps off Hyperliquid's own book.

US stock perps (24/5 external pricing): weekend session = Fri 20:00 -> Sun 20:05 New York. Every trade here is
flat by Sun 19:00 New York (= Mon 00:00 UTC / Mon 11:00 Sydney in Dec), before external prices return.

A) Weekend drift: move from the session start (Fri 20:00 NY) to T1 during the weekend; follow or fade it until
   Sun 19:00 NY.
B) Lead-lag: a liquid 24/7 market leads during the weekend (BTC for crypto-linked stocks; the XYZ100 index
   perp for the rest). If a stock has lagged beta x leader's move over the last N hours by >= thr, trade
   the catch-up (or the reverse) for H hours.
Costs: 9 bps taker + 2x the usual liquidity-tier slippage per side (weekend books are thinner)."""
import json, os
import numpy as np, pandas as pd
from zoneinfo import ZoneInfo
from hlwb.stock_lag import trade_events
from hlwb.universe import classify, slip_bps, DISCOVERY_SET
from research_all_stocks import stats, portfolio, load, adv_usd, md_table

NY = ZoneInfo("America/New_York")
TAKER = 9.0
CRYPTO_LINKED = {"xyz:MSTR": "BTC", "xyz:COIN": "BTC", "xyz:HOOD": "BTC", "xyz:CRCL": "BTC", "xyz:IREN": "BTC",
                 "xyz:BMNR": "ETH", "xyz:GME": "BTC", "xyz:WULF": "BTC"}


def ny(d, day_off, hh, mm=0):
    x = pd.Timestamp(d.year, d.month, d.day, tz=NY) + pd.Timedelta(days=day_off)
    return pd.Timestamp(x.year, x.month, x.day, hh, mm, tz=NY).tz_convert("UTC")


def fridays(index):
    return [d for d in pd.date_range(index[0].tz_convert(NY).date(), index[-1].tz_convert(NY).date()) if d.weekday() == 4]


def cost_rt(df):
    return 2 * (TAKER + 2 * slip_bps(adv_usd(df)))


# ---------------- A) weekend drift --------------------------------------------------------------
def drift(coins, t1, direction, thr, stop=400.0, start=(0, 20, 0), end=(2, 19, 0)):
    out = []
    for c in coins:
        df = load(c)
        ev = [(d.date(), ny(d, *start), ny(d, *t1), ny(d, *end)) for d in fridays(df.index)]
        tr = trade_events(df, ev, thr, stop, cost_rt(df), coin=c, direction=direction)
        if len(tr):
            out.append(tr)
    return pd.concat(out, ignore_index=True) if out else pd.DataFrame(columns=["friday", "net_bps", "coin"])


# ---------------- B) lead-lag -------------------------------------------------------------------
def leadlag(coins, lookback_h, hold_h, thr, direction=1, stop=400.0, lead_default="xyz:XYZ100", weekday_control=False):
    out = []
    leads = {}
    for c in coins:
        df = load(c)
        lead = CRYPTO_LINKED.get(c, lead_default)
        if lead not in leads:
            leads[lead] = load(lead)
        L = leads[lead]
        px = pd.concat([df["close"].rename("s"), L["close"].rename("l")], axis=1).dropna()
        hi, lo = df["high"].reindex(px.index), df["low"].reindex(px.index)
        r = np.log(px).diff()
        nyi = px.index.tz_convert(NY)
        # weekend session bars (bar open between Fri 20:00 and Sun 19:00 NY); control = weekday overnight 20:00-08:00
        if not weekday_control:
            sess = ((nyi.weekday == 4) & (nyi.hour >= 20)) | (nyi.weekday == 5) | ((nyi.weekday == 6) & (nyi.hour < 19))
        else:
            sess = ((nyi.weekday <= 3) & (nyi.hour >= 20)) | ((nyi.weekday >= 1) & (nyi.weekday <= 4) & (nyi.hour < 8))
        sess = pd.Series(sess, index=px.index)
        # beta of stock on leader from the previous 30 days of weekday hourly returns
        wkday = pd.Series((nyi.weekday < 5), index=px.index)
        cost = cost_rt(df)
        i, n = lookback_h + 24 * 30, len(px)
        idx = px.index
        while i < n - 1:
            if not sess.iloc[i]:
                i += 1; continue
            hist = r.iloc[i - 24 * 30:i][wkday.iloc[i - 24 * 30:i]]
            v = hist["l"].var()
            beta = hist["s"].cov(hist["l"]) / v if v and v > 0 else np.nan
            if not np.isfinite(beta):
                i += 1; continue
            beta = float(np.clip(beta, 0.0, 3.0))
            ls = np.log(px["s"].iloc[i] / px["s"].iloc[i - lookback_h])
            ll = np.log(px["l"].iloc[i] / px["l"].iloc[i - lookback_h])
            gap = (beta * ll - ls) * 1e4
            if abs(gap) < thr:
                i += 1; continue
            side = int(np.sign(gap)) * direction
            e = i  # decide on the close of bar i; fill at that close
            entry = px["s"].iloc[e]
            # hold up to hold_h bars, but stay inside the session
            j_end = e
            for j in range(e + 1, min(e + hold_h, n - 1) + 1):
                if not sess.iloc[j - 1] or (idx[j] - idx[j - 1]) > pd.Timedelta(hours=1):
                    break
                j_end = j
                if not sess.iloc[j]:
                    break
            if j_end == e:
                i += 1; continue
            exit_px, reason = px["s"].iloc[j_end], "time"
            stop_px = entry * (1 - side * stop / 1e4)
            for j in range(e + 1, j_end + 1):
                if (side > 0 and lo.iloc[j] <= stop_px) or (side < 0 and hi.iloc[j] >= stop_px):
                    exit_px, reason = stop_px, "stop"; break
            gross = side * (exit_px / entry - 1) * 1e4
            fri = (nyi[e] - pd.Timedelta(days=(nyi[e].weekday() - 4) % 7)).date()
            out.append(dict(coin=c, friday=fri, entry_time=idx[e], exit_time=idx[j_end], side=side, gap_bps=gap, beta=beta,
                            gross_bps=gross, net_bps=gross - cost, reason=reason))
            i = j_end + 1
    return pd.DataFrame(out) if out else pd.DataFrame(columns=["friday", "net_bps", "coin"])


if __name__ == "__main__":
    cfg = __import__("config").CONFIG
    us = cfg["lag_sleeves"]["us_follow"]["coins"]
    crypto_linked = [c for c in CRYPTO_LINKED if os.path.exists(f"data/{c.replace(':', '_')}_1h.csv")]
    first = load("xyz:NVDA").index[0]; last = load("xyz:NVDA").index[-1]
    all_wk = [d.date() for d in pd.date_range(first.tz_convert(NY).date(), (last - pd.Timedelta(days=2)).tz_convert(NY).date()) if d.weekday() == 4]
    keep = ("weekends_traded", "weekends_positive", "t_weekly", "compounded_ret_pct", "sharpe_annual", "max_drawdown_pct")
    rows = []

    def add(name, tr):
        rows.append(dict(test=name, markets=tr.coin.nunique() if len(tr) else 0, **stats(tr.net_bps) if len(tr) else dict(trades=0),
                         **{"port_" + k: v for k, v in (portfolio(tr, all_wk).items() if len(tr) else []) if k in keep}))

    for t1lab, t1 in (("Sat 06:00", (1, 6)), ("Sat 12:00", (1, 12)), ("Sat 18:00", (1, 18)), ("Sun 00:00", (2, 0)),
                      ("Sun 06:00", (2, 6)), ("Sun 12:00", (2, 12))):
        for d, dl in ((1, "follow"), (-1, "fade")):
            add(f"A drift {dl}: signal Fri 20:00->{t1lab}, hold to Sun 19:00 NY, thr 100", drift(us, t1, d, 100))
    for lb, hold, thr in ((3, 3, 100), (6, 6, 100), (6, 12, 100), (6, 6, 200), (12, 12, 150), (12, 24, 150)):
        for d, dl in ((1, "catch-up"), (-1, "reverse")):
            add(f"B lead-lag {dl}, crypto-linked vs BTC/ETH: lookback {lb}h hold {hold}h thr {thr}", leadlag(crypto_linked, lb, hold, thr, d))
            add(f"B lead-lag {dl}, US names vs XYZ100: lookback {lb}h hold {hold}h thr {thr}", leadlag(us, lb, hold, thr, d))
    res = pd.DataFrame(rows)
    res.to_csv("results/weekend_stocks_grid.csv", index=False)
    pd.set_option("display.width", 260); pd.set_option("display.max_rows", 200); pd.set_option("display.max_colwidth", 95)
    print(res.to_string(index=False))
