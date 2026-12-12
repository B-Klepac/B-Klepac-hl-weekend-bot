"""Paper trader: runs both strategies on live Hyperliquid prices and records simulated fills.
It reads public market data only. It has no private key, no signing code, and cannot place orders.

    python paper.py            # loop forever (checks every 60 s; idle outside its windows)
    python paper.py --once     # one pass, e.g. from cron every 5 minutes
    python paper.py --status   # print open positions and P&L
"""
from __future__ import annotations
import argparse, csv, json, os, time
import numpy as np, pandas as pd
from config import CONFIG
from hlwb.hl_data import HL
from hlwb.strategy import ShockParams, shock_features, shock_signal
from hlwb.stock_lag import LagParams, lag_signal, schedule, friday_close_utc, NY
from hlwb.windows import weekend_windows

P = CONFIG["paper"]
BAR = pd.Timedelta(hours=1)


def now_utc() -> pd.Timestamp:
    return pd.Timestamp.now(tz="UTC")


def load_state() -> dict:
    if os.path.exists(P["state_file"]):
        return json.load(open(P["state_file"]))
    return {"positions": {}, "last_bar": {}, "lag_done": [], "realized_usd": 0.0, "weekend_pnl": {}}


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


def current_window(t: pd.Timestamp):
    for a, b in weekend_windows(t - pd.Timedelta(days=3), t + pd.Timedelta(days=3), CONFIG["window_mode"]):
        if a <= t < b:
            return a, b
    return None


def weekend_key(t: pd.Timestamp) -> str:
    return str(friday_close_utc(t).tz_convert(NY).date())


class Paper:
    def __init__(self):
        self.hl = HL()
        self.s = load_state()

    # ---- fills -------------------------------------------------------------------------------
    def open(self, coin, side, px, sleeve, fee_bps, slip_bps, meta):
        if coin in self.s["positions"]:
            return
        if len(self.s["positions"]) >= P["max_open_positions"]:
            print(f"skip {coin}: max positions"); return
        gross = sum(p["notional"] for p in self.s["positions"].values())
        if gross + P["notional_per_trade_usd"] > P["max_gross_exposure_usd"]:
            print(f"skip {coin}: exposure cap"); return
        wk = weekend_key(now_utc())
        if self.s["weekend_pnl"].get(wk, 0.0) <= -P["weekend_loss_limit_usd"]:
            print(f"skip {coin}: weekend loss limit hit"); return
        fill = px * (1 + side * slip_bps / 1e4)
        self.s["positions"][coin] = dict(sleeve=sleeve, side=side, entry=fill, notional=P["notional_per_trade_usd"],
                                         opened=str(now_utc()), fee_bps=fee_bps, slip_bps=slip_bps, weekend=wk, **meta)
        print(f"{now_utc():%Y-%m-%d %H:%M}Z OPEN  {sleeve:12s} {coin:10s} {'LONG' if side > 0 else 'SHORT'} @ {fill:.6g}  {meta}")

    def close(self, coin, px, reason):
        p = self.s["positions"].pop(coin)
        fill = px * (1 - p["side"] * p["slip_bps"] / 1e4)
        ret = p["side"] * (fill / p["entry"] - 1)
        pnl = p["notional"] * ret - p["notional"] * 2 * p["fee_bps"] / 1e4
        self.s["realized_usd"] += pnl
        self.s["weekend_pnl"][p["weekend"]] = self.s["weekend_pnl"].get(p["weekend"], 0.0) + pnl
        log_trade(dict(coin=coin, sleeve=p["sleeve"], side=p["side"], opened=p["opened"], closed=str(now_utc()),
                       entry=p["entry"], exit=fill, reason=reason, pnl_usd=round(pnl, 2), ret_bps=round(ret * 1e4, 1)))
        print(f"{now_utc():%Y-%m-%d %H:%M}Z CLOSE {p['sleeve']:12s} {coin:10s} @ {fill:.6g} {reason}  pnl ${pnl:+.2f}")

    # ---- crypto weekend shock fade -------------------------------------------------------------
    def crypto(self, t, mids):
        cs = CONFIG["crypto_shock"]
        p = ShockParams(**cs["params"])
        win = current_window(t)
        for coin, pos in list(self.s["positions"].items()):
            if pos["sleeve"] != "crypto_shock":
                continue
            px = mids[coin]
            if pos["side"] * (px - pos["stop"]) <= 0:
                self.close(coin, px, "stop")
            elif t >= pd.Timestamp(pos["exit_by"]):
                self.close(coin, px, "time")
            elif win is None or t >= win[1] - pd.Timedelta(minutes=5):
                self.close(coin, px, "window_end")
        if win is None:
            return
        for coin in cs["coins"]:
            df = self.hl.candles(coin, "1h", int((t - pd.Timedelta(hours=p.lookback + 30)).timestamp() * 1000))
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
            if side and t + BAR <= win[1]:
                px = mids[coin]
                exit_by = min(t + p.hold_bars * BAR, win[1] - pd.Timedelta(minutes=5))
                self.open(coin, side, px, "crypto_shock", cs["costs"]["taker_bps"], cs["costs"]["slip_bps"],
                          dict(z=round(float(f["z"]), 2), stop=px * (1 - side * p.stop_sigma * float(f["sigma"])), exit_by=str(exit_by)))

    # ---- HIP-3 stock weekend lag ---------------------------------------------------------------
    def stocks(self, t, mids):
        sl = CONFIG["stock_lag"]
        lp = LagParams(**sl["params"])
        for coin, pos in list(self.s["positions"].items()):
            if pos["sleeve"] != "stock_lag":
                continue
            px = mids[coin]
            if pos["side"] * (px - pos["stop"]) <= 0:
                self.close(coin, px, "stop")
            elif t >= pd.Timestamp(pos["exit_by"]):
                self.close(coin, px, "time")
        fri_ny = friday_close_utc(t).tz_convert(NY).date()
        f_utc, e_utc, x_utc = schedule(fri_ny, lp)
        key = str(fri_ny)
        if not (e_utc <= t < e_utc + pd.Timedelta(minutes=30)) or key in self.s["lag_done"]:
            return
        self.s["lag_done"].append(key)
        for coin in sl["coins"]:
            df = self.hl.candles(coin, "1h", int((f_utc - pd.Timedelta(hours=6)).timestamp() * 1000))
            fc = df["close"][df.index + BAR <= f_utc]
            if not len(fc) or coin not in mids:
                continue
            side, move = lag_signal(float(fc.iloc[-1]), mids[coin], lp)
            print(f"  {coin:10s} weekend move {move:+.0f} bps -> {['SHORT', 'flat', 'LONG'][side + 1]}")
            if side:
                px = mids[coin]
                self.open(coin, side, px, "stock_lag", sl["taker_bps"], sl["slip_bps"],
                          dict(weekend_move_bps=round(move), stop=px * (1 - side * lp.stop_bps / 1e4), exit_by=str(x_utc)))

    def tick(self):
        t = now_utc()
        mids = {**self.hl.mids(), **self.hl.mids("xyz")}
        if CONFIG["crypto_shock"]["enabled"]:
            self.crypto(t, mids)
        if CONFIG["stock_lag"]["enabled"]:
            self.stocks(t, mids)
        save_state(self.s)

    def status(self):
        mids = {**self.hl.mids(), **self.hl.mids("xyz")}
        print(f"realized ${self.s['realized_usd']:+.2f}  by weekend {self.s['weekend_pnl']}")
        for c, p in self.s["positions"].items():
            u = p["notional"] * p["side"] * (mids[c] / p["entry"] - 1)
            print(f"  {c:10s} {p['sleeve']:12s} {'LONG' if p['side'] > 0 else 'SHORT'} entry {p['entry']:.6g} now {mids[c]:.6g} uPnL ${u:+.2f} exit_by {p['exit_by']}")
        w = current_window(now_utc())
        print("crypto window:", f"OPEN until {w[1]}" if w else "closed")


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
