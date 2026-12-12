"""Paper trader: runs both strategies on live Hyperliquid prices and records simulated fills.
It reads public market data only. It has no private key, no signing code, and cannot place orders.

    python paper.py            # loop forever (checks every 60 s; idle outside its windows)
    python paper.py --once     # one pass (this is what the GitHub Actions schedule runs)
    python paper.py --status   # print open positions and P&L
"""
from __future__ import annotations
import argparse, csv, json, os, time
import numpy as np, pandas as pd
from config import CONFIG
from hlwb.hl_data import HL
from hlwb.strategy import ShockParams, shock_features, shock_signal
from collections import defaultdict
from hlwb.stock_lag import lag_signal, schedule, friday_close_utc, params_for, NY
from hlwb.universe import classify, slip_bps
from hlwb.windows import weekend_windows

P = CONFIG["paper"]
BAR = pd.Timedelta(hours=1)
STOP_BAR, STOP_TD = "1m", pd.Timedelta(minutes=1)   # stops are checked on 1-minute bars between runs
MAX_PRICE_JUMP = 0.5      # a >50% move inside one trade is treated as a split/corporate action and voided
MAX_WEEKEND_MOVE_BPS = 2500  # skip signals above 25%: almost always a corporate action or bad data


def now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def load_state() -> dict:
    if os.path.exists(P["state_file"]):
        return json.load(open(P["state_file"]))
    return {"positions": {}, "last_bar": {}, "lag_done": [], "realized_usd": 0.0, "weekend_pnl": {}, "sleeve_weekend_pnl": {},
            "started": str(now_utc())}


def save_state(s: dict):
    os.makedirs(os.path.dirname(P["state_file"]), exist_ok=True)
    tmp = P["state_file"] + ".tmp"
    json.dump(s, open(tmp, "w"), indent=2, default=str)
    os.replace(tmp, P["state_file"])


def log_trade(row: dict):
    os.makedirs(os.path.dirname(P["trade_log"]), exist_ok=True)
    new = not os.path.exists(P["trade_log"])
    with open(P["trade_log"], "a", newline="") as f:
        w = csv.DictWriter(f, fieldnames=list(row))
        if new:
            w.writeheader()
        w.writerow(row)


def log_line(msg: str):
    print(msg, flush=True)
    os.makedirs(os.path.dirname(P["event_log"]), exist_ok=True)
    with open(P["event_log"], "a") as f:
        f.write(msg + "\n")


def current_window(t: pd.Timestamp):
    for a, b in weekend_windows(t - pd.Timedelta(days=3), t + pd.Timedelta(days=3), CONFIG["window_mode"]):
        if a <= t < b:
            return a, b
    return None


def weekend_key(t: pd.Timestamp) -> str:
    return str(friday_close_utc(t).tz_convert(NY).date())


def sleeve_cfg(name: str) -> dict:
    return CONFIG["crypto_shock"] if name == "crypto_shock" else CONFIG["lag_sleeves"][name]


SLEEVES = ["crypto_shock"] + list(CONFIG["lag_sleeves"])


class Paper:
    def __init__(self):
        self.hl = HL(min_gap=1.0)
        self.s = load_state()

    # ---- fills -------------------------------------------------------------------------------
    def open(self, coin, side, px, sleeve, notional, fee_bps, slip, meta):
        if coin in self.s["positions"]:
            return
        wk = weekend_key(now_utc())
        limit = sleeve_cfg(sleeve).get("weekend_loss_limit_usd", 0)
        if limit and self.s.setdefault("sleeve_weekend_pnl", {}).get(f"{sleeve}|{wk}", 0.0) <= -limit:
            log_line(f"skip {coin}: {sleeve} hit its ${limit} weekend loss limit"); return
        fill = px * (1 + side * slip / 1e4)
        self.s["positions"][coin] = dict(sleeve=sleeve, side=side, entry=fill, notional=round(notional, 2), opened=str(now_utc()),
                                         checked=str(now_utc().ceil(STOP_TD)), fee_bps=fee_bps, slip_bps=slip, weekend=wk, **meta)
        log_line(f"{now_utc():%Y-%m-%d %H:%M}Z OPEN  {sleeve:12s} {coin:12s} {'LONG' if side > 0 else 'SHORT'} ${notional:,.0f} @ {fill:.6g}  {meta}")

    def close(self, coin, px, reason, at=None):
        when = at if at is not None else now_utc()
        p = self.s["positions"].pop(coin)
        fill = px * (1 - p["side"] * p["slip_bps"] / 1e4)
        ret = p["side"] * (fill / p["entry"] - 1)
        pnl = p["notional"] * ret - p["notional"] * 2 * p["fee_bps"] / 1e4
        if abs(fill / p["entry"] - 1) > MAX_PRICE_JUMP:   # split / corporate action / bad print, not a real P&L
            log_line(f"  {coin}: price moved {fill / p['entry'] - 1:+.0%} during the trade; voiding it as a likely corporate action")
            ret, pnl, reason = 0.0, 0.0, "void_price_jump"
        self.s["realized_usd"] += pnl
        self.s["weekend_pnl"][p["weekend"]] = self.s["weekend_pnl"].get(p["weekend"], 0.0) + pnl
        k = f"{p['sleeve']}|{p['weekend']}"
        swp = self.s.setdefault("sleeve_weekend_pnl", {})
        swp[k] = swp.get(k, 0.0) + pnl
        log_trade(dict(weekend=p["weekend"], coin=coin, sleeve=p["sleeve"], side=p["side"], notional=p["notional"], opened=p["opened"], closed=str(when),
                       entry=p["entry"], exit=fill, reason=reason, pnl_usd=round(pnl, 2), net_bps=round(pnl / p["notional"] * 1e4, 1)))
        log_line(f"{when:%Y-%m-%d %H:%M}Z CLOSE {p['sleeve']:12s} {coin:12s} @ {fill:.6g} {reason}  pnl ${pnl:+.2f}")

    # ---- exits ---------------------------------------------------------------------------------------
    def stop_hit(self, coin, pos, t):
        """First 1-minute bar since the last check whose range crossed the stop, before the planned exit.
        Runs can be an hour apart, so this is what keeps stops honest. A live bot would rest a stop order on the
        exchange: it fills at the stop, or at the bar's open if price gapped through (close() adds slippage)."""
        since = pd.Timestamp(pos.get("checked") or pd.Timestamp(pos["opened"]).ceil(STOP_TD))
        until = min(t, pd.Timestamp(pos["exit_by"]))
        if until <= since:
            return None
        try:
            df = self.hl.candles(coin, STOP_BAR, int((since - STOP_TD).timestamp() * 1000))
        except Exception as e:
            log_line(f"  {coin}: {STOP_BAR} candle fetch failed ({e!r}); checking the stop on the current price only")
            return None
        df = df[(df.index + STOP_TD > since) & (df.index < until)]
        hit = df[df["low"] <= pos["stop"]] if pos["side"] > 0 else df[df["high"] >= pos["stop"]]
        if not len(hit):
            return None
        o = float(hit["open"].iloc[0])
        return (min(pos["stop"], o) if pos["side"] > 0 else max(pos["stop"], o)), hit.index[0]

    def stop_or_time(self, coin, pos, t, px) -> bool:
        """Close on a stop hit since the last check, or at the planned exit time. True if the position was closed."""
        hit = self.stop_hit(coin, pos, t)
        if hit:
            self.close(coin, hit[0], "stop", at=hit[1])
        elif pos["side"] * (px - pos["stop"]) <= 0:
            self.close(coin, px, "stop")
        elif t >= pd.Timestamp(pos["exit_by"]):
            self.close(coin, px, "time")
        else:
            pos["checked"] = str(t)
            return False
        return True

    # ---- crypto weekend shock fade -------------------------------------------------------------
    def crypto(self, t, mids):
        cs = CONFIG["crypto_shock"]
        p = ShockParams(**cs["params"])
        win = current_window(t)
        for coin, pos in list(self.s["positions"].items()):
            if pos["sleeve"] != "crypto_shock" or coin not in mids:
                continue
            if not self.stop_or_time(coin, pos, t, mids[coin]) and (win is None or t >= win[1] - pd.Timedelta(minutes=20)):
                self.close(coin, mids[coin], "window_end")
        if win is None:
            return
        for coin in cs["coins"]:
            try:
                df = self.hl.candles(coin, "1h", int((t - pd.Timedelta(hours=p.lookback + 30)).timestamp() * 1000))
            except Exception as e:
                log_line(f"{coin}: candle fetch failed: {e}"); continue
            df = df[df.index + BAR <= t]                     # closed bars only
            if len(df) < p.lookback // 2:
                continue
            last = str(df.index[-1])
            if self.s["last_bar"].get(coin) == last:
                continue
            self.s["last_bar"][coin] = last
            if df.index[-1] < win[0]:
                continue                                     # bar opened before the weekend started
            f = shock_features(df, p).iloc[-1]
            side = shock_signal(f, p)
            n_open = sum(1 for q in self.s["positions"].values() if q["sleeve"] == "crypto_shock")
            if side and t + BAR <= win[1] and n_open < cs["max_open"]:
                px = mids[coin]
                exit_by = min(t + p.hold_bars * BAR, win[1] - pd.Timedelta(minutes=20))
                self.open(coin, side, px, "crypto_shock", cs["notional_per_trade_usd"], cs["costs"]["taker_bps"], cs["costs"]["slip_bps"],
                          dict(z=round(float(f["z"]), 2), stop=px * (1 - side * p.stop_sigma * float(f["sigma"])), exit_by=str(exit_by)))

    # ---- HIP-3 stock weekend-lag sleeves (us_follow, asia_fade) -------------------------------------
    def lag_sleeve(self, name, cfg, t, mids):
        for coin, pos in list(self.s["positions"].items()):
            if pos["sleeve"] != name or coin not in mids:
                continue
            self.stop_or_time(coin, pos, t, mids[coin])
        # coins due for a decision now, grouped by entry time (each home market has its own clock).
        # GitHub's scheduler can run late, so accept the first tick within 2h of the entry time.
        due = defaultdict(list)
        for coin in cfg["coins"]:
            cl = classify(coin)
            if cl is None:
                continue
            p = params_for(cl[1], cfg["lead_h"], cfg["lag_h"], cfg["min_move_bps"], cfg["stop_bps"], cfg["mode"], cfg.get("ref_close"))
            fri = friday_close_utc(t, p).tz_convert(p.tz).date()
            f_utc, e_utc, x_utc = schedule(fri, p)
            key = f"{name}|{coin}|{fri}"
            if e_utc <= t < e_utc + pd.Timedelta(hours=2) and key not in self.s["lag_done"]:
                due[e_utc].append((coin, p, f_utc, x_utc, key))
        for e_utc, items in sorted(due.items()):
            log_line(f"{t:%Y-%m-%d %H:%M}Z {name}: deciding {len(items)} markets (scheduled {e_utc:%Y-%m-%d %H:%M}Z)")
            signals = []
            for coin, p, f_utc, x_utc, key in items:
                self.s["lag_done"].append(key)
                try:
                    df = self.hl.candles(coin, "1h", int((f_utc - pd.Timedelta(days=30)).timestamp() * 1000))
                except Exception as e:
                    log_line(f"  {coin}: candle fetch failed: {e}"); continue
                fc = df["close"][df.index + BAR <= f_utc]
                if not len(fc) or coin not in mids:
                    log_line(f"  {coin}: no Friday close or no live price, skipped"); continue
                adv = float((df["volume"] * df["close"]).resample("1D").sum().tail(30).mean())
                side, move = lag_signal(float(fc.iloc[-1]), mids[coin], p)
                if adv < cfg["min_adv_usd"] or abs(move) > MAX_WEEKEND_MOVE_BPS:
                    side = 0
                log_line(f"  {coin:14s} weekend move {move:+6.0f} bps  ADV ${adv / 1e6:7.1f}M -> {['SHORT', 'flat', 'LONG'][side + 1]}")
                if side:
                    signals.append((coin, side, move, slip_bps(adv) * cfg.get("slip_mult", 1.0), p, x_utc))
            if not signals:
                continue
            notional = min(cfg["max_per_trade_usd"], cfg["sleeve_gross_usd"] / len(signals))
            for coin, side, move, slip, p, x_utc in signals:
                px = mids[coin]
                self.open(coin, side, px, name, notional, cfg["taker_bps"], slip,
                          dict(weekend_move_bps=round(move), stop=px * (1 - side * p.stop_bps / 1e4), exit_by=str(x_utc)))
        self.s["lag_done"] = self.s["lag_done"][-3000:]

    def write_status(self, mids):
        now = now_utc()
        tr = pd.read_csv(P["trade_log"]) if os.path.exists(P["trade_log"]) else pd.DataFrame(columns=["sleeve", "weekend", "pnl_usd", "net_bps"])
        unreal = {}
        for c, p in self.s["positions"].items():
            unreal[p["sleeve"]] = unreal.get(p["sleeve"], 0.0) + p["notional"] * p["side"] * (mids.get(c, p["entry"]) / p["entry"] - 1)
        w = current_window(now)
        lines = ["# Paper trader status\n",
                 f"Updated {now:%Y-%m-%d %H:%M} UTC. Simulated only: no keys, no real orders. One ${P['equity_usd']:,} paper account "
                 f"shared by {sum(sleeve_cfg(x).get('enabled', True) for x in SLEEVES)} active strategies, each with its own budget and weekend loss limit. Running since {self.s.get('started', '?')[:16]} UTC.\n",
                 f"**Total realized P&L: ${self.s['realized_usd']:+,.2f}**, unrealized ${sum(unreal.values()):+,.2f}\n",
                 f"Crypto weekend window: {'OPEN until ' + str(w[1])[:16] + ' UTC' if w else 'closed'}\n",
                 "\n## By strategy\n",
                 "| strategy | trades | win rate | avg per trade | realized P&L | open | unrealized | weekend loss limit |",
                 "|---|---|---|---|---|---|---|---|"]
        for sl in SLEEVES:
            cfg = sleeve_cfg(sl)
            t = tr[tr.sleeve == sl]
            n_open = sum(1 for p in self.s["positions"].values() if p["sleeve"] == sl)
            on = "" if cfg.get("enabled", True) else " (off)"
            lines.append(f"| {sl}{on} | {len(t)} | {((t.pnl_usd > 0).mean() if len(t) else 0):.0%} | "
                         f"{(t.net_bps.mean() if len(t) else 0):+.0f} bps | ${t.pnl_usd.sum():+,.2f} | {n_open} | ${unreal.get(sl, 0.0):+,.2f} | "
                         f"${cfg.get('weekend_loss_limit_usd', 0):,} |")
        if len(tr):
            pv = tr.pivot_table(index="weekend", columns="sleeve", values="pnl_usd", aggfunc="sum").fillna(0.0)
            lines += ["\n## By weekend (Friday date, New York)\n", "| weekend | " + " | ".join(pv.columns) + " | total |",
                      "|---|" + "---|" * (len(pv.columns) + 1)]
            for wk, r in pv.iterrows():
                lines.append(f"| {wk} | " + " | ".join(f"${v:+,.2f}" for v in r.values) + f" | ${r.sum():+,.2f} |")
        lines.append("\n## Open positions\n")
        if not self.s["positions"]:
            lines.append("None.")
        else:
            lines.append("| market | strategy | side | notional | entry | now | unrealized | exit by (UTC) |\n|---|---|---|---|---|---|---|---|")
            for c, p in self.s["positions"].items():
                m = mids.get(c, p["entry"])
                u = p["notional"] * p["side"] * (m / p["entry"] - 1)
                lines.append(f"| {c} | {p['sleeve']} | {'LONG' if p['side'] > 0 else 'SHORT'} | ${p['notional']:,.0f} | {p['entry']:.6g} | {m:.6g} | ${u:+,.2f} | {p['exit_by'][:16]} |")
        lines.append("\nClosed trades: `trades.csv`. Decisions and fills: `events.log`.\n")
        with open(P["status_file"], "w") as f:
            f.write("\n".join(lines))

    def mids(self):
        m = self.hl.mids()
        for d in CONFIG.get("dexes", ["xyz"]):
            m.update(self.hl.mids(d))
        return m

    def tick(self):
        t = now_utc()
        mids = self.mids()
        jobs = [("crypto_shock", lambda: self.crypto(t, mids))] if CONFIG["crypto_shock"]["enabled"] else []
        jobs += [(n, (lambda n=n, c=c: self.lag_sleeve(n, c, t, mids))) for n, c in CONFIG["lag_sleeves"].items() if c["enabled"]]
        for name, fn in jobs:
            try:
                fn()
            except Exception as e:  # one sleeve failing must not stop the others or lose state
                log_line(f"{t:%Y-%m-%d %H:%M}Z {name} error: {e!r}")
        save_state(self.s)
        self.write_status(mids)

    def status(self):
        mids = self.mids()
        self.write_status(mids)
        print(open(P["status_file"]).read())


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--once", action="store_true")
    ap.add_argument("--status", action="store_true")
    ap.add_argument("--every", type=int, default=60)
    a = ap.parse_args()
    bot = Paper()
    if a.status:
        bot.status()
    elif a.once:
        bot.tick()
    else:
        while True:
            try:
                bot.tick()
            except Exception as e:  # keep running through transient API errors
                print(f"{now_utc():%H:%M}Z error: {e}")
            time.sleep(a.every)
